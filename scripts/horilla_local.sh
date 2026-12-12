#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"
prism_horilla_home="$PRISM_ROOT/.local/integrations/horilla"
prism_horilla_archive="$PRISM_ROOT/downloads/integrations/horilla/2.5.0/source.tar.gz"
prism_horilla_source="$prism_horilla_home/horilla-hr-2.5.0"
prism_horilla_python="$prism_horilla_home/venv/bin/python"
prism_horilla_port=18580

if [[ "${1:-}" == prepare ]]; then
    mkdir -p "$prism_horilla_home" "$(dirname "$prism_horilla_archive")"
    if [[ ! -f "$prism_horilla_archive" ]]; then
        curl --noproxy '*' --fail --silent --show-error --location --connect-timeout 10 \
            --max-time 120 --output "$prism_horilla_archive.partial" \
            https://codeload.github.com/horilla/horilla-hr/tar.gz/refs/tags/2.5.0
        mv "$prism_horilla_archive.partial" "$prism_horilla_archive"
    fi
    .venv/bin/python - "$prism_horilla_archive" "$prism_horilla_home" <<'PY'
import os
import sys
import tarfile
from hashlib import file_digest
from pathlib import Path
from secrets import token_urlsafe

archive, home = map(Path, sys.argv[1:])
expected = "ef3438dff85158b69d8d7a60ce4058ea2bc4318794a2c596b03ec71a5855d10f"  # pragma: allowlist secret
with archive.open("rb") as stream:
    if file_digest(stream, "sha256").hexdigest() != expected:
        raise SystemExit("Horilla release archive differs from its pinned SHA-256.")
if not (home / "horilla-hr-2.5.0" / "manage.py").is_file():
    with tarfile.open(archive, "r:gz") as source:
        source.extractall(home, filter="data")
for name in ("session-key", "init-phrase"):
    file = home / name
    if not file.exists():
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(token_urlsafe(48))
PY
    if [[ ! -x "$prism_horilla_python" ]]; then
        uv venv --python "$PRISM_ROOT/.venv/bin/python" "$prism_horilla_home/venv"
    fi
    uv pip install --python "$prism_horilla_python" -r "$prism_horilla_source/requirements.txt"
fi

if [[ ! -x "$prism_horilla_python" || ! -f "$prism_horilla_home/session-key" || ! -f "$prism_horilla_home/init-phrase" ]]; then
    echo "Run bash scripts/horilla_local.sh prepare." >&2
    exit 1
fi

unset DATABASE_URL REDIS_URL SENTRY_DSN
export SECRET_KEY="$(cat "$prism_horilla_home/session-key")"
export DB_INIT_PASSWORD="$(cat "$prism_horilla_home/init-phrase")"
export DB_ENGINE=django.db.backends.sqlite3 DB_NAME="$prism_horilla_home/synthetic.sqlite3"
export DEBUG=0 ALLOWED_HOSTS=127.0.0.1,localhost HORILLA_ENV=development
export HORILLA_TELEMETRY=0 HORILLA_VERSION_CHECK=0 HORILLA_TELEMETRY_SCHEDULER=0
export PYTHONUNBUFFERED=1
cd "$prism_horilla_source"

case "${1:-}" in
    prepare)
        "$prism_horilla_python" manage.py migrate --noinput
        exec "$prism_horilla_python" manage.py collectstatic --noinput
        ;;
    serve) exec "$prism_horilla_python" manage.py runserver "127.0.0.1:$prism_horilla_port" --noreload ;;
    fixture) exec "$prism_horilla_python" manage.py shell < "$PRISM_ROOT/scripts/horilla_fixture.py" ;;
    manage) shift; exec "$prism_horilla_python" manage.py "$@" ;;
    *) echo "Usage: bash scripts/horilla_local.sh prepare|fixture|serve|manage" >&2; exit 2 ;;
esac
