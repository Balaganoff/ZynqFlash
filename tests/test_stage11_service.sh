#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
SERVICE=$ROOT/buildroot/external/package/websdr/S98websdr
TMP=$(mktemp -d)
trap 'WEBSDR_RUN_DIR="$TMP/run" WEBSDR_LOG_FILE="$TMP/websdr.log" WEBSDR_APP="$TMP/mock-app" WEBSDR_NETWORK_WAIT_SECONDS=0 sh "$SERVICE" stop >/dev/null 2>&1 || true; rm -rf "$TMP"' EXIT INT TERM
mkdir -p "$TMP/run"
cat >"$TMP/mock-app" <<'MOCK'
#!/bin/sh
echo "mock running with WEBSDR_TEST_SOURCE=$WEBSDR_TEST_SOURCE"
i=0
while [ "$i" -lt 30000 ]; do
	printf 'synthetic-test-line-%06d-abcdefghijklmnopqrstuvwxyz-ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789\n' "$i"
	i=$((i + 1))
done
while :; do sleep 1; done
MOCK
chmod +x "$TMP/mock-app"

sh -n "$SERVICE"
WEBSDR_RUN_DIR="$TMP/run" WEBSDR_LOG_FILE="$TMP/websdr.log" WEBSDR_APP="$TMP/mock-app" WEBSDR_NETWORK_WAIT_SECONDS=0 sh "$SERVICE" start
sleep 4
test -s "$TMP/run/websdr-supervisor.pid"
test -s "$TMP/websdr.log"
size=$(wc -c <"$TMP/websdr.log")
test "$size" -le 1200000
grep -q 'WEBSDR_TEST_SOURCE=1' "$TMP/websdr.log"
WEBSDR_RUN_DIR="$TMP/run" WEBSDR_LOG_FILE="$TMP/websdr.log" WEBSDR_APP="$TMP/mock-app" WEBSDR_NETWORK_WAIT_SECONDS=0 sh "$SERVICE" stop
sleep 1
if [ -s "$TMP/run/websdr-supervisor.pid" ] && kill -0 "$(cat "$TMP/run/websdr-supervisor.pid")" 2>/dev/null; then
	echo "Stage 11 service supervisor did not stop" >&2
	exit 1
fi
echo "Stage 11 service mock: startup, test-source env, bounded log (${size} bytes), stop: PASS"
