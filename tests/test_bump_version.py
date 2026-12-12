"""scripts/bump-version.sh: the version in pyproject.toml and the changelog heading, set in the pull request being released."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_bump_version_sets_both_files(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "bump-version.sh", tmp_path / "scripts")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.2.3"\n\n[tool.x]\nversion = "9"\n')
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n\n### Fixed\n- a\n\n## [1.2.3] - d\n")
    run = ["bash", str(tmp_path / "scripts" / "bump-version.sh")]
    subprocess.run([*run, "1.3.0"], check=True, capture_output=True)
    assert 'version = "1.3.0"' in (tmp_path / "pyproject.toml").read_text()
    assert 'version = "9"' in (tmp_path / "pyproject.toml").read_text()  # only the first
    log = (tmp_path / "CHANGELOG.md").read_text()
    assert log.index("## [Unreleased]") < log.index("## [1.3.0] - ") < log.index("### Fixed")
    assert subprocess.run([*run, "1.3.0"], capture_output=True, check=False).returncode == 1  # not twice
    assert subprocess.run([*run, "v1.4"], capture_output=True, check=False).returncode == 2
