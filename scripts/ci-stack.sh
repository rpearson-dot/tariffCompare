#!/usr/bin/env bash
# The image the way Unraid runs it. Usage: scripts/ci-stack.sh <image>
set -euo pipefail
IMG="${1:?image}"
DIR="$(mktemp -d)"
sudo chown 99:100 "$DIR"
cleanup() { docker rm -f tc-ci >/dev/null 2>&1 || true; sudo rm -rf "$DIR"; }
trap cleanup EXIT

start() {
  docker run -d --name tc-ci --user 99:100 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges -p 18000:8000 -v "$DIR:/data" -e TC_API_TOKEN=ci-token "$IMG" >/dev/null
  for _ in $(seq 1 30); do curl -fsS http://127.0.0.1:18000/health >/dev/null 2>&1 && return 0; sleep 1; done
  docker logs tc-ci; echo "did not become healthy"; exit 1
}
api() { curl -fsS -H "Authorization: Bearer ci-token" "$@"; }

start
test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18000/api/v1/tariffs)" = 401
curl -fsS http://127.0.0.1:18000/ | grep -q "Don't pay an Axolotl"
curl -fsS -D- -o /dev/null http://127.0.0.1:18000/ | grep -qi "content-security-policy: default-src 'none'"
api -X POST -H 'Content-Type: application/json' http://127.0.0.1:18000/api/v1/tariffs -d '{
  "supplier":"CI","name":"Fixed","fuel":"electricity","region":"C","rates":[{"pence_per_kwh":25}],
  "standing_charge_p_day":50,"includes_vat":true}' | grep -q '"new":true'
api -X POST -H 'Content-Type: application/json' http://127.0.0.1:18000/api/v1/compare \
  -d '{"region":"C","annual":{"electricity":{"kwh":2000}},"current":{}}' | grep -q '"quotes"'

# "Apply update": the old container goes, a new one starts on the same folder
docker rm -f tc-ci >/dev/null
start
api http://127.0.0.1:18000/api/v1/tariffs | grep -q '"supplier":"CI"'
sudo ls "$DIR" | grep -q tariffs.db

# Security scan of the running page and API (OWASP ZAP baseline: spider and passive rules, no attacks). A High alert, or a
# scan that saw almost nothing, fails; the rest are warnings and in the job summary (scripts/zap-verdict.py).
ZAP_OUT="${ZAP_OUT:-$DIR-zap}"; mkdir -p "$ZAP_OUT"; chmod 777 "$ZAP_OUT"
cp scripts/zap-hook.py "$ZAP_OUT/zap-hook.py"
docker run --rm --network host -v "$ZAP_OUT:/zap/wrk:rw" -e ZAP_SEED_TOKEN=ci-token -e ZAP_SEED_PATHS="/health,/api/v1/tariffs" \
  ghcr.io/zaproxy/zaproxy:2.17.1 zap-baseline.py -t http://127.0.0.1:18000/ -m 2 -T 8 -I -r zap.html -J zap.json \
  --hook=/zap/wrk/zap-hook.py \
  -z "-config replacer.full_list(0).description=token -config replacer.full_list(0).enabled=true \
-config replacer.full_list(0).matchtype=REQ_HEADER -config replacer.full_list(0).matchstring=Authorization \
-config replacer.full_list(0).replacement=Bearer\ ci-token" >"$ZAP_OUT/zap.log" 2>&1 || { tail -40 "$ZAP_OUT/zap.log"; exit 1; }
python3 scripts/zap-verdict.py "$ZAP_OUT" 3
echo "stack ok"
