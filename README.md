<p align="left">
  <img src="static/img/gbug-logo.png" alt="gbug logo" width="48" height="48">
</p>

# gbug

**gbug** is a lightweight, self-hosted bug reporting and session recording server built with Python, Django, and SQLite. It lets developers and QA teams capture screen recordings, browser console logs, and network telemetry directly from the official Chrome Extension into a private server they own and control.

The Django web server in this repository is open-source and runs on your own machine or cloud server, while the **gbug** Chrome Extension is installed separately from the Chrome Web Store and connects to your server with a personal API key.

## Key Features

- **Session Recording:** Records `.webm` (or uploaded `.mp4`) screen captures alongside a split-screen video player and timeline metadata.
- **Console & Network Capture:** Automatically captures browser console logs (`log`, `warn`, `error`) and `fetch`/`XHR` network requests, while scrubbing sensitive keys (passwords, cookies, API keys, Bearer tokens) into `[REDACTED]` on the server.
- **All Bugs & Analytics Views:** Separates searchable bug triage (`/` **All Bugs**) from project health KPIs and SVG charts (`/analytics/` **Analytics**), plus role-based visibility (`Superuser` vs `Member`).
- **Team Assignment:** Assign bugs directly from the Chrome Extension (`Assign To`) or during web triage, complete with comments and an audit trail (`BugActivity`).
- **Personal API Keys:** Generates per-user upload keys (`bv_...`) that are displayed once and stored strictly as SHA-256 hashes with configurable expiration and hourly rate limits.
- **Self-Hosted Privacy:** Zero Docker required, zero external chart/UI CDNs, and all recordings stay on your own disk (`media/`) and SQLite database (`db.sqlite3`).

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
    S1["1. Clone Code"] --> S2["2. Run Migrations & Server"]
    S2 --> S3["3. Create Account & API Key"]
    S3 --> S4["4. Install Chrome Extension"]
    S4 --> S5["5. Start Reporting Bugs"]
```

| Stage | Goal | Where |
|---|---|---|
| 1. Clone Code | Download `gbug`, create virtual env, install packages, set `.env` | Terminal |
| 2. Run Migrations & Server | Initialize SQLite tables and start Django on port `8000` | Terminal |
| 3. Create Account & API Key | Register at `/signup/` and generate a key in **Settings -> API Key** | `http://127.0.0.1:8000` |
| 4. Install Chrome Extension | Add **gbug** from the Chrome Web Store and paste Server URL + Key | Google Chrome |
| 5. Start Reporting Bugs | Record any browser tab and review reports in **All Bugs** & **Analytics** | Extension + Web App |

---

## Step-by-Step Local Setup Guide

### Prerequisites

- **Python 3.10+:** Runs the Django backend and local management commands.
- **Git:** Downloads the `gbug` source code cleanly and keeps updates simple.
- **Google Chrome:** Runs the official **gbug** browser extension used to record tabs and send bug reports.

### Step 1 — Clone the repository

```bash
git clone <your-repo-url> gbug
cd gbug
```

**Why this step matters:** It downloads the `gbug` server files onto your computer and moves your terminal inside the project folder so every command below finds `manage.py` and `requirements.txt`.

### Step 2 — Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

*(If PowerShell blocks script execution once, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again.)*

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
```

**Why this step matters:** A virtual environment gives `gbug` its own isolated folder for Python packages so installing dependencies does not conflict with other projects or system Python tools.

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

**Why this step matters:** It installs Django, `django-cors-headers`, `python-dotenv`, and `gunicorn` listed in `requirements.txt`; without them, the web server cannot start or accept extension uploads.

### Step 4 — Configure environment variables

Copy `.env.example` to `.env`:

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

Generate a random signing key and paste it as `SECRET_KEY=` inside `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Key settings in `.env`:

- `SECRET_KEY` — Cryptographic key Django uses to sign login sessions and CSRF tokens.
- `CORS_ALLOWED_ORIGINS=chrome-extension://enhbmapedofhcikfblfofbeglicmiahe` — Tells your server to accept uploads from the official **gbug** Chrome Web Store extension.
- `DEBUG=True` *(recommended locally; keep `DEBUG=False` in production)*.

**Why this step matters:** Keeping secrets in `.env` prevents exposing private keys in source code, and setting `CORS_ALLOWED_ORIGINS=chrome-extension://enhbmapedofhcikfblfofbeglicmiahe` stops Chrome from blocking uploads from the extension to your server.

### Step 5 — Prepare the database

```bash
python manage.py makemigrations
python manage.py migrate
```

**Why this step matters:** This creates the local `db.sqlite3` database and builds the tables for users, bug reports, comments, activity history, and hashed API keys; skipping it causes database errors when opening the site.

### Step 6 — Start the server

```bash
python manage.py runserver
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000) in Google Chrome.

*(On Linux/macOS servers, you can alternatively run `chmod +x setup.sh start.sh && ./setup.sh` followed by `./start.sh` to automate Steps 2–6 and run Gunicorn when `DEBUG=False`.)*

**Why this step matters:** It starts the local Django web server so your browser and Chrome extension have a live address (`http://127.0.0.1:8000`) to communicate with.

---

## Account, API Key & Chrome Extension Setup

### Step 7 — Create your account

1. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in Chrome.
2. Click **Create an account** (`/signup/`).
3. Enter a username, optional email, and password, then submit to sign in automatically.

**Why this step matters:** Creating a user account gives you access to the web dashboard and ensures every bug report you capture or receive is linked to your identity with proper access control.

### Step 8 — Generate your Personal API Key

1. Click your circular profile avatar in the top-right navigation bar.
2. Select **Settings** (`/settings/api-key/`).
3. Stay on the **API Key** tab, enter an optional device label, and click **Generate API Key**.
4. Click **Copy Key** right away—for security, the raw token (`bv_...`) is displayed only once and stored as a SHA-256 hash.

**Why this step matters:** Your Personal API Key proves to your server that incoming extension uploads belong to your account without needing your password or sharing browser cookies.

### Step 9 — Install the official gbug Chrome Extension

Install **gbug** directly from the Chrome Web Store:

- [Chrome Web Store — gbug](https://chromewebstore.google.com/detail/gbug/enhbmapedofhcikfblfofbeglicmiahe) (`https://chromewebstore.google.com/detail/gbug/enhbmapedofhcikfblfofbeglicmiahe`)

You do not need to download extension source code, build assets, or load unpacked folders in Developer Mode.

**Why this step matters:** Installing the published Chrome Web Store package ensures you run the verified extension tied to ID `enhbmapedofhcikfblfofbeglicmiahe`, matching your server's CORS rule automatically.

### Step 10 — Connect the Extension to your Server

1. Click the **gbug** icon in Chrome's toolbar.
2. Click **Settings** in the top-right corner of the extension window.
3. Enter your **Server URL** (e.g., `http://127.0.0.1:8000` locally, or `https://bugs.yourdomain.com` when hosted).
4. Paste your **Personal API Key** from Step 8 and click **Save Settings**.

**Why this step matters:** Because `gbug` is self-hosted, the extension needs to know your server address and secret API key so recordings are sent to your private database instead of any third-party service.

### Step 11 — Record and Submit Your First Bug

1. Switch to the browser tab you want to test and click **Start Recording** in the **gbug** window.
2. Reproduce the bug on the page while **gbug** records screen video, console output, and network calls.
3. Click **Stop Recording**.
4. Fill in **Title**, **Priority**, **Category**, **Assign To** (optional teammate), and **Why Added / Steps to Reproduce**, then click **Upload Bug Report**.
5. Click **Open Bug Report** or browse **All Bugs** (`/`) and **Analytics** (`/analytics/`) on your server to inspect the playback, logs, and charts.

**Why this step matters:** Uploading bundles the video, sanitized logs, device metadata, and assignee into one shareable report so developers immediately see what happened and update **All Bugs** and **Analytics** without back-and-forth screenshots.

---

## Troubleshooting & Production Notes

### Common Issues

| Symptom | Likely Cause | Fix |
|---|---|---|
| CORS or network error when clicking **Upload Bug Report** or loading **Assign To** | Extension origin is missing from `.env` or server wasn't restarted | Set `CORS_ALLOWED_ORIGINS=chrome-extension://enhbmapedofhcikfblfofbeglicmiahe` in `.env` and restart `runserver` / `./start.sh`. |
| `401 Unauthorized` response | Wrong, expired, or revoked API key | Open **Settings -> API Key** (`/settings/api-key/`), click **Regenerate**, and paste the new key in the extension. |
| Extension says server is unreachable | Server is stopped or URL/port mismatches | Confirm `python manage.py runserver` (or `./start.sh`) is running and verify the exact `http://` or `https://` Server URL without extra path suffixes. |
| `429 Too Many Requests` | Hourly upload rate limit hit | Wait for the current hour window to reset or raise `UPLOAD_RATE_LIMIT_PER_HOUR` in `.env` (default `20`). |
| `413 Payload Too Large` | Recording exceeds maximum file size | Increase `MAX_UPLOAD_SIZE_MB` in `.env` (default `50` MB) and adjust your reverse proxy body size limit if deployed. |

### Production Deployment Notes

When moving from `http://127.0.0.1:8000` to a public server:

- Set `DEBUG=False` and `ALLOWED_HOSTS=bugs.yourdomain.com` in `.env`.
- Run `python manage.py collectstatic --noinput` before starting Gunicorn (`./start.sh`).
- Place **Caddy** or **Nginx** in front of port `8000` to serve HTTPS, and set `USE_HTTPS=True` in `.env` so session/CSRF cookies remain `Secure`.
- Set `ALLOW_SIGNUP=False` in `.env` if you want to restrict new public account registration after onboarding your team.
- Schedule old report cleanup via cron (`python manage.py cleanup_old_reports`, using `RETENTION_DAYS` from `.env`, default `30`).
- Run the automated test suite anytime with `python manage.py test -v 2` (or `SECRET_KEY=test-secret python manage.py test -v 2` if no `.env` is present).

---

## License

MIT — see [LICENSE](LICENSE).
