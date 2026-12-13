<p align="left">
  <img src="static/img/gbug-logo.png" alt="gbug logo" width="48" height="48">
</p>

# gbug

**gbug** is a lightweight, self-hosted bug reporting and session recording server built with Python, Django, and SQLite. It captures screen recordings, console logs, and network telemetry from the official Chrome Extension straight into a private server you own and control.

The Django backend in this repository is open-source and self-hosted, while the **gbug** Chrome Extension is installed separately from the Chrome Web Store and connects to your server using a personal API key.

## Key Features

- **Session Recording:** Records `.webm` (or uploaded `.mp4`) screen video paired with a split-screen playback viewer.
- **Console & Network Capture:** Captures console logs (`log`, `warn`, `error`) and `fetch`/`XHR` requests, automatically replacing secrets (passwords, cookies, API keys, Bearer tokens) with `[REDACTED]`.
- **All Bugs & Analytics Views:** Separates searchable triage (`/` **All Bugs**) from KPI cards and self-hosted SVG charts (`/analytics/` **Analytics**), with `Superuser` and `Member` access control.
- **Team Assignment:** Assign reports to teammates directly from the Chrome Extension (`Assign To`) or during triage, with comments and a chronological audit trail.
- **Personal API Keys:** Generates write-only per-user upload keys (`bv_...`) shown once and stored strictly as SHA-256 hashes with expiry and hourly rate limits.
- **Self-Hosted Privacy:** No Docker, no build step, and no external UI/chart CDNs—everything lives on your disk (`media/` and `db.sqlite3`).

---

## How gbug Works

```mermaid
flowchart LR
    A["Install gbug Chrome Extension"] --> B["Connect to Self-Hosted gbug Server (URL + API Key)"]
    B --> C["Record Screen, Console & Network Logs"]
    C --> D["Fill Bug Details & Assign User"]
    D --> E["View & Track in All Bugs / Analytics Dashboard"]
```

## Quick Setup Roadmap

```mermaid
flowchart LR
    S1["1. Clone Repo"] --> S2["2. Run setup.sh"]
    S2 --> S3["3. Run start.sh"]
    S3 --> S4["4. Create Account & API Key"]
    S4 --> S5["5. Connect Chrome Extension"]
```

---

## Quick Start (3 Steps)

**Prerequisites:** Python 3.10+, Git (includes **Git Bash** on Windows for running `.sh` scripts), and Google Chrome.

### Step 1 — Clone the repository

```bash
git clone <your-repo-url> gbug
cd gbug
```

**Why this step matters:** It downloads the `gbug` source code and moves your terminal into the project root so the setup and start scripts find `manage.py` and `requirements.txt`.

### Step 2 — Run `./setup.sh`

*Windows users: run this in **Git Bash** (installed alongside Git).*

```bash
chmod +x setup.sh start.sh && ./setup.sh
```

`setup.sh` automatically checks `python3`/`pip`, creates `venv/`, installs packages from `requirements.txt`, copies `.env.example` to `.env` with generated random `SECRET_KEY` and `UPLOAD_API_KEY` values (if `.env` does not exist yet), creates `media/`, runs database migrations and `collectstatic`, and prompts to create an initial superuser.

**Why this step matters:** Running `./setup.sh` sets up your isolated Python environment, secrets, database tables, and admin account in one command so you do not have to configure each piece by hand.

### Step 3 — Run `./start.sh`

For local testing—and **required on Windows**, since Gunicorn only runs on Linux/macOS—open `.env` and set `DEBUG=True` before starting.

```bash
./start.sh
```

`start.sh` loads `.env`, activates `venv/`, verifies database migrations (`python manage.py migrate --noinput`), and starts Django's development server on `0.0.0.0:8000` when `DEBUG=True`, or **Gunicorn** (`3` workers on `0.0.0.0:8000`) when `DEBUG=False` on Linux/macOS. Once running, open [http://127.0.0.1:8000](http://127.0.0.1:8000) in Chrome.

**Why this step matters:** `./start.sh` boots the live web server and API on port `8000` so both your browser dashboard and the Chrome Extension can reach it.

<details>
<summary>Manual Setup (Windows PowerShell / Without Shell Scripts)</summary>

If you prefer not to run `.sh` scripts in Git Bash, run these steps manually:

```powershell
# 1. Create and activate virtual environment (Windows PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1

# macOS / Linux equivalent:
# python3 -m venv venv && source venv/bin/activate

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Create .env from .env.example (macOS/Linux: cp .env.example .env)
Copy-Item .env.example .env
```

Generate a `SECRET_KEY`, open `.env`, set `SECRET_KEY=<generated-key>` and `DEBUG=True`, and confirm `CORS_ALLOWED_ORIGINS=chrome-extension://enhbmapedofhcikfblfofbeglicmiahe`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```powershell
# 4. Initialize SQLite database and static files
python manage.py makemigrations
python manage.py migrate
python manage.py collectstatic --noinput

# 5. Start the local server
python manage.py runserver
```

</details>

---

## Connect the Chrome Extension

### Step 4 — Sign in or create an account

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in Google Chrome. Sign in with the superuser you created during `./setup.sh`, or click **Create an account** (`/signup/`) to register a member account.

**Why this step matters:** Your account unlocks the web dashboard and ensures every bug you report or receive is tied to your user profile with proper permissions.

### Step 5 — Generate your Personal API Key

1. Click your circular profile avatar in the top-right corner and choose **Settings** (`/settings/api-key/`).
2. On the **API Key** tab, enter an optional device name and click **Generate API Key**.
3. Click **Copy Key** immediately—your raw key (`bv_...`) is displayed once and stored strictly as a SHA-256 hash.

**Why this step matters:** Your Personal API Key authenticates uploads from the Chrome Extension to your server safely without exposing your password.

### Step 6 — Install the official gbug Chrome Extension

Add **gbug** directly from the [Chrome Web Store](https://chromewebstore.google.com/detail/gbug/enhbmapedofhcikfblfofbeglicmiahe) (`https://chromewebstore.google.com/detail/gbug/enhbmapedofhcikfblfofbeglicmiahe`). You do not need to unpack or build any extension source code.

**Why this step matters:** Installing the published Web Store extension ensures you run the verified client matching extension ID `enhbmapedofhcikfblfofbeglicmiahe`, which `.env.example` already authorizes via `CORS_ALLOWED_ORIGINS`.

### Step 7 — Enter Server URL & API Key

1. Click the **gbug** icon in Chrome's toolbar and open **Settings**.
2. Enter your **Server URL** (`http://127.0.0.1:8000` locally, or `https://bugs.yourdomain.com` in production) and paste your **Personal API Key**.
3. Click **Save Settings**.

**Why this step matters:** Because your server is self-hosted, the extension needs your server address and personal key so bug reports go straight to your own server and nobody else's.

### Step 8 — Record & Submit a Bug

1. Open the tab you want to test, click **Start Recording** in the **gbug** extension window, and reproduce the bug.
2. Click **Stop Recording**.
3. Fill in **Title**, **Priority**, **Category**, **Assign To** (optional teammate), and **Why Added / Steps to Reproduce**, then click **Upload Bug Report**.
4. View the saved session video and telemetry in **All Bugs** (`/`) and updated charts in **Analytics** (`/analytics/`).

**Why this step matters:** Uploading packages the screen video, scrubbed console/network logs, and assignee into one bug report, removing guesswork when debugging.

---

## Troubleshooting & Production Notes

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Gunicorn error on Windows (`No module named 'fcntl'`) when running `./start.sh` | `DEBUG=False` starts Gunicorn, which only runs on Linux/macOS | Open `.env`, set `DEBUG=True`, and re-run `./start.sh` in Git Bash (or use `python manage.py runserver`). |
| CORS or network error on upload / loading **Assign To** | Extension origin missing in `.env` or server not restarted after editing `.env` | Confirm `CORS_ALLOWED_ORIGINS=chrome-extension://enhbmapedofhcikfblfofbeglicmiahe` in `.env` and restart `./start.sh`. |
| `401 Unauthorized` response | Invalid, revoked, or expired key (`API_KEY_EXPIRY_DAYS`) | Open **Settings -> API Key** (`/settings/api-key/`), click **Regenerate**, and update the key in the extension. |
| Server not reachable | `./start.sh` is stopped or **Server URL** has a wrong port/scheme | Ensure the server is running and **Server URL** matches (e.g., `http://127.0.0.1:8000`). |
| `429 Too Many Requests` / `413 Payload Too Large` | Hourly rate limit (`UPLOAD_RATE_LIMIT_PER_HOUR`, default `20`) or size cap (`MAX_UPLOAD_SIZE_MB`, default `50`) reached | Increase the limit in `.env` (and reverse proxy upload limit if applicable) and restart `./start.sh`. |

### Production Notes

- **Server Deployment (Linux/macOS):** Keep `DEBUG=False` so `./start.sh` runs Gunicorn (`3` workers), set `ALLOWED_HOSTS=bugs.yourdomain.com`, and serve HTTPS through **Caddy** or **Nginx** with `USE_HTTPS=True` in `.env`.
- **Optional Controls in `.env`:** Set `ALLOW_SIGNUP=False` to disable public `/signup/` registration for private teams; configure `RETENTION_DAYS` (`30` default) and run `python manage.py cleanup_old_reports` on a cron schedule to prune old reports and disk videos.
- **Run Tests:** Run `python manage.py test -v 2` inside `venv/` to verify the application test suite.

---

## License

MIT — see [LICENSE](LICENSE).
