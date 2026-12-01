"""The tariff list, in one SQLite file in the data folder.

An upgrade replaces the container but not the folder, so the file must survive every version: its layout is versioned with
PRAGMA user_version, each step is a function below, and before any step runs the file is copied to backups/ (the last few
copies are kept). A file written by a newer version than this one is refused, not changed."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app import clock
from app.config import get_settings
from app.model import SCHEMA_VERSION, Tariff, TariffIn, identity

KEEP_BACKUPS = 5
_lock = threading.Lock()


class StoreError(Exception):
    pass


def _v1(c: sqlite3.Connection) -> None:
    c.execute(
        """CREATE TABLE tariff (
             id INTEGER PRIMARY KEY AUTOINCREMENT,
             supplier TEXT NOT NULL, name TEXT NOT NULL, fuel TEXT NOT NULL, region TEXT NOT NULL,
             payment TEXT NOT NULL, meter TEXT NOT NULL,
             body TEXT NOT NULL,
             created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
             UNIQUE (supplier, name, fuel, region, payment, meter))"""
    )
    c.execute("CREATE INDEX tariff_fuel_region ON tariff (fuel, region)")


# Step n takes a file at version n-1 to n. Add a step to the end; never change one that has shipped.
STEPS = [_v1]


def _open(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def _backup(path: Path, from_version: int) -> Path | None:
    if not path.exists() or path.stat().st_size == 0:
        return None
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = clock.now().strftime("%Y%m%dT%H%M%SZ")
    dest = folder / f"tariffs-v{from_version}-{stamp}.db"
    shutil.copy2(path, dest)
    for old in sorted(folder.glob("tariffs-v*.db"))[:-KEEP_BACKUPS]:
        old.unlink()
    return dest


def migrate(path: Path | None = None) -> int:
    """Bring the file up to date, keeping a copy first. Returns the version it is now at."""
    path = path or get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        c = _open(path)
        try:
            have = c.execute("PRAGMA user_version").fetchone()[0]
            if have > len(STEPS):
                raise StoreError(
                    f"the data folder was written by a newer version (layout {have}, this one knows {len(STEPS)}): "
                    "run the newer image, or restore a backup"
                )
            if have < len(STEPS):
                c.close()
                if have > 0:
                    _backup(path, have)
                c = _open(path)
                for n in range(have, len(STEPS)):
                    with c:  # one transaction per step: a failure leaves the file at the last good step
                        STEPS[n](c)
                        c.execute(f"PRAGMA user_version = {n + 1}")
            return len(STEPS)
        finally:
            c.close()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    c = _open(get_settings().db_path)
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _row(r: sqlite3.Row) -> Tariff:
    body = json.loads(r["body"])
    return Tariff(
        id=r["id"],
        created_at=datetime.fromisoformat(r["created_at"]),
        updated_at=datetime.fromisoformat(r["updated_at"]),
        **body,
    )


def _body(t: TariffIn) -> str:
    return t.model_dump_json(exclude_none=False)


def list_tariffs(
    *, supplier: str | None = None, fuel: str | None = None, region: str | None = None, payment: str | None = None
) -> list[Tariff]:
    sql, args = "SELECT * FROM tariff WHERE 1=1", []
    if supplier:
        sql += " AND lower(supplier) = ?"
        args.append(supplier.lower())
    if fuel:
        sql += " AND fuel = ?"
        args.append(fuel)
    if region:  # a tariff for every region (region "") is part of any region's list
        sql += " AND (region = ? OR region = '')"
        args.append(region.upper())
    if payment:
        sql += " AND payment = ?"
        args.append(payment)
    sql += " ORDER BY supplier COLLATE NOCASE, name COLLATE NOCASE, fuel, region"
    with connect() as c:
        return [_row(r) for r in c.execute(sql, args)]


def get(tariff_id: int) -> Tariff | None:
    with connect() as c:
        r = c.execute("SELECT * FROM tariff WHERE id = ?", (tariff_id,)).fetchone()
    return _row(r) if r else None


def _stamped(t: TariffIn) -> TariffIn:
    """Every tariff carries the date its figures were gathered: when the source did not say, it is when it was saved."""
    if t.source.read_at is not None:
        return t
    return t.model_copy(update={"source": t.source.model_copy(update={"read_at": clock.now()})})


def save(t: TariffIn) -> tuple[Tariff, bool]:
    """Add the tariff, or replace the one that is the same offer. Returns it and whether it was new."""
    t = _stamped(t)
    now = clock.now().isoformat()
    key = identity(t)
    with _lock, connect() as c:
        r = c.execute(
            "SELECT id FROM tariff WHERE lower(supplier)=? AND lower(name)=? AND fuel=? AND payment=? AND region=? AND meter=?",
            key,
        ).fetchone()
        if r:
            c.execute(
                "UPDATE tariff SET supplier=?, name=?, body=?, updated_at=? WHERE id=?",
                (t.supplier, t.name, _body(t), now, r["id"]),
            )
            new, tid = False, r["id"]
        else:
            cur = c.execute(
                "INSERT INTO tariff (supplier, name, fuel, region, payment, meter, body, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (t.supplier, t.name, t.fuel, t.region, t.payment, t.meter, _body(t), now, now),
            )
            new, tid = True, int(cur.lastrowid or 0)
    saved = get(tid)
    assert saved is not None  # noqa: S101 - it was just written
    return saved, new


def replace(tariff_id: int, t: TariffIn) -> Tariff | None:
    """Change one tariff by its id (a name or region may change, which `save` would treat as a new offer)."""
    t = _stamped(t)
    now = clock.now().isoformat()
    with _lock, connect() as c:
        if not c.execute("SELECT 1 FROM tariff WHERE id = ?", (tariff_id,)).fetchone():
            return None
        try:
            c.execute(
                "UPDATE tariff SET supplier=?, name=?, fuel=?, region=?, payment=?, meter=?, body=?, updated_at=? WHERE id=?",
                (t.supplier, t.name, t.fuel, t.region, t.payment, t.meter, _body(t), now, tariff_id),
            )
        except sqlite3.IntegrityError as exc:
            raise StoreError("another tariff is already the same offer") from exc
    return get(tariff_id)


def delete(tariff_id: int) -> bool:
    with _lock, connect() as c:
        return c.execute("DELETE FROM tariff WHERE id = ?", (tariff_id,)).rowcount > 0


def suppliers() -> list[str]:
    with connect() as c:
        return [r[0] for r in c.execute("SELECT DISTINCT supplier FROM tariff ORDER BY supplier COLLATE NOCASE")]


def export_all() -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "exported_at": clock.now().isoformat(),
        "tariffs": [json.loads(t.model_dump_json()) for t in list_tariffs()],
    }
