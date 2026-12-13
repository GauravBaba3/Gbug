#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "==> gbug: Automated Setup"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is not installed or not found in PATH." >&2
    exit 1
fi

if ! python3 -m pip --version >/dev/null 2>&1 && ! command -v pip3 >/dev/null 2>&1 && ! command -v pip >/dev/null 2>&1; then
    echo "Error: pip is not installed. Install python3-pip and retry." >&2
    exit 1
fi

if [ ! -d "venv" ]; then
    echo "==> Creating virtual environment in venv/..."
    python3 -m venv venv
else
    echo "==> Virtual environment venv/ already exists; reusing it."
fi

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

echo "==> Installing Python dependencies from requirements.txt..."
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

mkdir -p media

if [ ! -f ".env" ]; then
    if [ ! -f ".env.example" ]; then
        echo "Error: .env.example not found." >&2
        exit 1
    fi

    echo "==> Creating .env from .env.example with generated secrets..."
    cp .env.example .env

    GENERATED_API_KEY="$(python - <<'PY'
import secrets
from pathlib import Path

env_path = Path(".env")
secret_key = secrets.token_urlsafe(50)
upload_api_key = secrets.token_urlsafe(36)

lines = env_path.read_text(encoding="utf-8").splitlines()
updated = []
for line in lines:
    if line.startswith("SECRET_KEY="):
        updated.append(f"SECRET_KEY={secret_key}")
    elif line.startswith("UPLOAD_API_KEY="):
        updated.append(f"UPLOAD_API_KEY={upload_api_key}")
    else:
        updated.append(line)

env_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
print(upload_api_key)
PY
)"
    chmod 600 .env || true
    echo ""
    echo "================================================================="
    echo "Generated UPLOAD_API_KEY (save this for your upload clients):"
    echo "  $GENERATED_API_KEY"
    echo "================================================================="
    echo ""
else
    echo "==> .env already exists; keeping existing configuration."
fi

echo "==> Applying database migrations..."
python manage.py makemigrations --noinput
python manage.py migrate --noinput

echo "==> Collecting static files..."
python manage.py collectstatic --noinput

if ! python manage.py shell -c "from django.contrib.auth import get_user_model; import sys; sys.exit(0 if get_user_model().objects.filter(is_superuser=True).exists() else 1)"; then
    if [ -t 0 ]; then
        echo ""
        read -r -p "No Django superuser found. Create one now so you can sign in? [Y/n] " CREATE_SU
        case "${CREATE_SU:-Y}" in
            [yY]|[yY][eE][sS]|"")
                python manage.py createsuperuser
                ;;
            *)
                echo "Skipped superuser creation. Create one later with:"
                echo "  source venv/bin/activate && python manage.py createsuperuser"
                ;;
        esac
    else
        echo "Non-interactive terminal: skipping superuser creation."
        echo "Run 'source venv/bin/activate && python manage.py createsuperuser' to create an account."
    fi
else
    echo "==> Django superuser already exists; skipping creation."
fi

echo ""
echo "Setup complete!"
echo "Start the server with:"
echo "  ./start.sh"
echo ""
echo "Note: Review .env (ALLOWED_HOSTS, CORS_ALLOWED_ORIGINS, DEBUG) before exposing publicly."
