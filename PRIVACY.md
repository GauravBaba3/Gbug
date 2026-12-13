# Privacy Policy — gbug Chrome Extension

**Effective Date:** December 13, 2026

**gbug** (Chrome Web Store ID: `enhbmapedofhcikfblfofbeglicmiahe`) is an open-source client extension built to capture bug reports for self-hosted **gbug** servers. The extension developer does not operate a central server, collect telemetry, or receive any user data. Every recording, log entry, and credential remains between your browser and the gbug server you configure.

---

## 1. Data Collected & How It Is Used

The **gbug** Chrome Extension processes data only when you configure your server connection or actively record and upload a bug report:

- **Authentication Information:** Your configured **Server URL** and **Personal API Key** are stored locally in Chrome storage (`chrome.storage.local`). The API key is sent in the `X-API-Key` HTTP header strictly to the Server URL you configured in order to retrieve eligible assignees (`GET /api/assignees/`) and authenticate bug report uploads (`POST /api/upload/`).
- **User Activity (Network Monitoring):** Strictly during an active recording session started by you, the extension captures `fetch` and `XMLHttpRequest` network request metadata (HTTP method, URL, status code, duration) alongside browser console output (`log`, `warn`, `error`, uncaught errors, and unhandled rejections) on the active tab so developers can diagnose failures.
- **Website Content:** Only when you click **Start Recording**, stop recording, and explicitly click **Upload Bug Report**, the extension captures your selected screen or tab video (`.webm`), page title, page URL, basic viewport/browser metadata, and the bug details you enter (title, priority, category, assignee, and reproduction steps).

---

## 2. Data Storage, Transmission & Security

- **Direct Transmission Only:** All captured video, logs, and bug report fields are uploaded directly to the self-hosted **gbug** Server URL configured in your extension settings—never to the extension publisher or any external third party.
- **Sensitive Data Redaction:** Before upload (client-side) and again before database storage on your gbug server, the software recursively masks sensitive keys and strings (including passwords, cookies, `Authorization` / Bearer tokens, API keys, OTPs, secrets, and credit card fields) with `[REDACTED]`.
- **No Background Tracking, Ads, or Remote Code:** The extension service worker manages only the recorder window state and recording badge; it does not read pages or monitor activity in the background when you are not recording. The extension contains no remote code, no advertising SDKs, and no third-party analytics.

---

## 3. Data Sharing & Chrome Web Store Policy Compliance

User data accessed by **gbug** is never sold, rented, traded, or transferred to third parties, and is never used for advertising, marketing, or creditworthiness determinations. Data access and transmission are restricted solely to the extension's single purpose: capturing and uploading bug reports to a user-configured gbug server.

---

## 4. User Control & Data Deletion

- **Local Extension Data:** You can update or clear your **Server URL** and **Personal API Key** at any time from the extension **Settings** panel, or permanently erase all locally stored extension settings by uninstalling the **gbug** extension from Google Chrome.
- **Server-Side Bug Reports & API Keys:** Any uploaded bug reports, video files, logs, or personal API keys live exclusively on your self-hosted gbug server. You or your server administrator can revoke API keys in **Settings -> API Key** and delete individual bug reports or run scheduled cleanup (`cleanup_old_reports`) on the server at any time.

---

## 5. Contact

If you have questions about this Privacy Policy or how **gbug** handles data, please open an issue on the project's GitHub repository or use the publisher contact email listed on the **gbug** Chrome Web Store page.
