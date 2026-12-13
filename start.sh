#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -d "venv" ] || [ ! -f ".env" ]; then
    echo "Error: Missing venv/ or .env. Please run ./setup.sh first." >&2
    exit 1
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

if [ -f "venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source venv/bin/activate
elif [ -f "venv/Scripts/activate" ]; then
    # shellcheck disable=SC1091
    source venv/Scripts/activate
else
    echo "Error: Could not locate venv activation script." >&2
    exit 1
fi

echo "==> Checking database migrations..."
python manage.py migrate --noinput

DEBUG_LOWER="$(printf '%s' "${DEBUG:-False}" | tr '[:upper:]' '[:lower:]')"
case "$DEBUG_LOWER" in
    true|1|yes|on)
        echo "==> Starting Django development server on 0.0.0.0:8000 (DEBUG=True)..."
        exec python manage.py runserver 0.0.0.0:8000
        ;;
    *)
        echo "==> Starting Gunicorn production server on 0.0.0.0:8000 (DEBUG=False)..."
        exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
        ;;
esac
