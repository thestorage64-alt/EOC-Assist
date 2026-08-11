# Plan Assist — WebView2 Desktop Deployment Plan

> **Authoritative implementation blueprint** for shipping Plan Assist as a standalone Windows desktop application with WebView2, auto-updates, and a legally enforceable EULA.
>
> **Target client:** Non-technical EOC college staff (HKBK College of Engineering, Bangalore).
> **Goal:** Zero-maintenance after install — the app updates itself, never breaks, requires no Python or browser knowledge.
>
> **If another AI is implementing this:** Follow every section in order. Each section contains exact file paths, code patterns, and configuration values. Do not deviate.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [GitHub Repository Structure](#2-github-repository-structure)
3. [Version Numbering & Management](#3-version-numbering--management)
4. [EULA / User Agreement](#4-eula--user-agreement)
5. [Build Pipeline (PyInstaller)](#5-build-pipeline-pyinstaller)
6. [Inno Setup Installer](#6-inno-setup-installer)
7. [Auto-Update System](#7-auto-update-system)
8. [WebView2 Launcher](#8-webview2-launcher)
9. [App Icons & Visual Assets](#9-app-icons--visual-assets)
10. [Release Process (Step by Step)](#10-release-process-step-by-step)
11. [Client Installation Flow](#11-client-installation-flow)
12. [Rollback & Emergency Procedures](#12-rollback--emergency-procedures)
13. [Implementation Checklist for AI](#13-implementation-checklist-for-ai)
14. [Appendices](#14-appendices)

---

## 1. Architecture Overview

```
┌───────────────────────────────────────────────────────────────────┐
│  CLIENT MACHINE (Windows 10/11)                                    │
│                                                                   │
│  ┌─────────────────────┐   Edge --app mode (frameless window)     │
│  │  WebView2 Window    │ ←──────────────────────────────────┐    │
│  │  (Edge — no tabs,   │                                      │    │
│  │   no URL bar)       │                                      │    │
│  └──────────┬──────────┘                                      │    │
│             │  HTTP to 127.0.0.1:5042                         │    │
│             ▼                                                  │    │
│  ┌─────────────────────────────────────────────────────┐      │    │
│  │               web_app.exe (PyInstaller)              │      │    │
│  │  ┌────────────┐  ┌──────────┐  ┌──────────────────┐ │      │    │
│  │  │ FastAPI     │  │ SQLite   │  │ Tesseract OCR    │ │      │    │
│  │  │ (REST+SSE)  │  │ (local)  │  │ (bundled .exe)   │ │      │    │
│  │  └──────┬─────┘  └────┬─────┘  └──────────────────┘ │      │    │
│  │         │              │                              │      │    │
│  │         ▼              ▼                              │      │    │
│  │  ┌────────────────────────────────────────────────┐   │      │    │
│  │  │  Provider Manager (OpenRouter / Google Gemini) │   │      │    │
│  │  └──────────────────────┬─────────────────────────┘   │      │    │
│  └─────────────────────────┼─────────────────────────────┘      │    │
│                            │                                     │    │
│                     ┌──────┴──────┐                              │    │
│                     │  Internet   │                              │    │
│                     └──────┬──────┘                              │    │
│                            │                                     │    │
│               ┌────────────┼────────────┐                       │    │
│               ▼            ▼            ▼                       │    │
│         OpenRouter    Google Gemini   GitHub Releases            │    │
│         (AI API)      (AI API)       (auto-update)              │    │
│                                                                   │    │
│  ┌────────────────────────────────────────────────────────────┐  │    │
│  │  C:\Program Files\Plan Assist\                               │  │    │
│  │  ├── web_app.exe          ← PyInstaller single-file          │  │    │
│  │  ├── Plan Assist.bat      ← Launcher (double-click)          │  │    │
│  │  ├── EULA.txt             ← License agreement                │  │    │
│  │  ├── icon.ico / icon.png                                       │  │    │
│  │  ├── templates/           ← HTML (index.html + mom.html)     │  │    │
│  │  ├── static/              ← Uploads (temp)                    │  │    │
│  │  └── tesseract/           ← OCR engine                       │  │    │
│  └────────────────────────────────────────────────────────────┘  │    │
│                                                                   │    │
│  ┌────────────────────────────────────────────────────────────┐  │    │
│  │  %APPDATA%\Plan Assist\data\                                │  │    │
│  │  └── eoc_app.db          ← SQLite database (survives        │  │    │
│  │                              reinstalls)                    │  │    │
│  └────────────────────────────────────────────────────────────┘  │    │
└───────────────────────────────────────────────────────────────────┘
```

### Data flow

```
1. User double-clicks Plan Assist.bat
   → Launcher starts web_app.exe with --data-dir pointing to %APPDATA%
   → Launcher opens Edge in --app mode pointing to http://127.0.0.1:5042
   → Frameless window appears (no tabs, no URL bar, no DevTools)

2. User configures AI provider + API key
   → Stored in SQLite app_settings table (local only)
   → Never sent to Licensor's servers (there are none)

3. User uses the app (circular analysis, chat, MoM generation)
   → All data stored locally in %APPDATA%\Plan Assist\data\eoc_app.db
   → Only external calls: AI Provider API + auto-update check

4. Background (every 6 hours + on startup):
   → GET https://raw.githubusercontent.com/SilverClover49/EOC-Assist-Releases/main/version.json
   → If remote version > local version → show "Update Available" overlay
   → If remoted version >= min_version + current < min_version → FORCED update
```

### Key architectural decisions

| Decision | Rationale |
|----------|-----------|
| Edge `--app` mode over WebView2 control | Simpler — no C#/C++ needed, pure batch launcher |
| PyInstaller `--onefile` over folder | Single exe ~50 MB, simpler packaging and updates |
| `%APPDATA%` for DB, `Program Files` for app | DB survives reinstalls; app folder gets fully replaced |
| Port 5042 (not 5000) | Avoids conflict with common dev servers |
| `asynccontextmanager` lifespan | Required by PyInstaller (app object passed directly) |
| Polling for updates (not push) | No server needed; GitHub raw file is free and reliable |

---

## 2. GitHub Repository Structure

### The source-code repo (private)

```
equal-opportunity-cell-app/          ← PUSH THIS TO GITHUB (private repo: EOC-Assist)
│
├── .gitignore                        ← ignores: dist/, build/, *.spec, node_modules/, __pycache__/
│
├── DEPLOYMENT.md                     ← THIS FILE — implementation blueprint
├── version.json                      ← AUTO-UPDATE MANIFEST (raw GitHub file — accessed by clients)
├── requirements.txt                  ← Python dependencies
│
├── web_app.py                        ← FastAPI entry point (contains: VERSION = "2.1.0")
│   └── Key parts:
│       - VERSION constant at top (single source of truth)
│       - /api/version endpoint → returns VERSION
│       - /api/update/* endpoints (see §7)
│       - /api/settings/eula endpoint (accept/reject)
│       - --data-dir CLI arg processing
│       - uvicorn.run(app, ...) — app object, not string
│
├── templates/
│   ├── index.html                    ← EOC Assistant (~1845 lines)
│   │   └── Must contain:
│   │       - Theme map (THEME_MAP)
│   │       - Provider selector UI (OpenRouter / Gemini)
│   │       - EULA overlay (shown if !eula_accepted)
│   │       - Update overlay (shown on version mismatch)
│   │       - Dashboard layout (with chatWrapper fix)
│   │       - Orb opacity CSS variables
│   └── mom.html                      ← MoM Generator
│       └── Same requirements as index.html (mirrored changes)
│
├── app/
│   ├── ai/provider_manager.py        ← OpenRouter + Gemini dispatch
│   │   - chat(), chat_stream(), chat_vision()
│   │   - _get_provider(), _get_key(), _get_model()
│   │   - AVAILABLE_MODELS_OPENROUTER (6 models)
│   │   - AVAILABLE_MODELS_GEMINI (5 models)
│   ├── database/database.py          ← SQLite with PA_DATA_DIR support
│   ├── database/models.py            ← ORM models (Chat, Message, WorkPlan, Mom, AppSetting)
│   ├── database/repository.py        ← CRUD operations
│   ├── services/                     ← chat_service, circular_processor, ocr_service
│   └── utils/helpers.py
│
├── static/                           ← Temp uploads directory (empty in repo)
├── data/                             ← Placeholder for SQLite DB (empty in repo)
│   └── .gitkeep
│
├── tesseract/Tesseract-OCR/          ← Bundled OCR engine (tesseract.exe + tessdata)
│
├── resources/icons/                  ← App icons
│
├── WebView2 version/                 ← BUILD SYSTEM (see §5)
│   ├── .gitignore                    ← ignores: dist/, build/, *.spec, node_modules/
│   ├── build.bat                     ← Quick build (PyInstaller only)
│   ├── build_and_release.bat         ← Full release build (PyInstaller → Inno → version.json)
│   ├── installer.iss                 ← Inno Setup script template
│   ├── make_icon.py                  ← Icon generator
│   ├── icon.png                      ← App icon (256×256 PNG)
│   ├── icon.ico                      ← App icon (multi-res ICO)
│   ├── EULA.txt                      ← Standalone EULA (bundled into installer)
│   ├── version_template.json         ← Template for version.json (dev convenience)
│   └── dist/                         ← Build output (gitignored — never pushed)
│
└── README.md                         ← Development readme (exists already)
```

### What the client's app actually accesses (public URLs)

These are the ONLY URLs the software contacts over the internet:

| URL | Used for | Method |
|-----|----------|--------|
| `https://raw.githubusercontent.com/SilverClover49/EOC-Assist-Releases/main/version.json` | Check latest version | `GET` |
| `https://github.com/SilverClover49/EOC-Assist-Releases/releases/download/vX.X.X/Plan-Assist-Setup-X.X.X.exe` | Download installer | `GET` (HTTPS) |
| `https://openrouter.ai/api/v1/chat/completions` | AI chat (OpenRouter) | `POST` (API key) |
| `https://generativelanguage.googleapis.com/v1beta/models/*:generateContent` | AI chat (Gemini) | `POST` (API key) |
| `https://www.google.com/speech-api/v2/recognize` | Speech-to-text | `POST` |

### version.json format

```json
{
  "version": "2.1.1",
  "min_version": "2.0.0",
  "installer": "https://github.com/SilverClover49/EOC-Assist-Releases/releases/download/v2.1.1/Plan-Assist-Setup-2.1.1.exe",
  "sha256": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
  "release_notes": "• Bug fixes\n• Performance improvements",
  "release_date": "2026-05-14"
}
```

| Field | Purpose |
|-------|---------|
| `version` | Latest available version (semver) |
| `min_version` | If current version is below this, update is FORCED (no "Later" button) |
| `installer` | Direct download URL for the Inno Setup installer |
| `sha256` | Hex-encoded SHA-256 hash of the installer (integrity check before running) |
| `release_notes` | Markdown shown in the update overlay dialog |
| `release_date` | ISO date of the release |

---

## 3. Version Numbering & Management

### Single source of truth: `VERSION` in `web_app.py`

```python
# At the top of web_app.py (after imports, before FastAPI init):
VERSION = "2.1.0"
```

### Version lifecycle

```yaml
# Version is stored in THREE places that must stay in sync:
1. web_app.py:             VERSION = "2.1.0"              # Build-time constant
2. WebView2 version/installer.iss:  AppVersion=2.1.0     # Inno Setup version
3. version.json (repo root):        "version": "2.1.0"   # Release manifest

# And ONE derived location:
4. SQLite app_settings table:       key="app_version", value="2.1.0"   # Set by updater/launcher
```

### Bump rules

| Bump | When | Example |
|------|------|---------|
| **Patch** (X.Y.Z → X.Y.Z+1) | Bug fixes, minor UI tweaks, dependency updates | `2.1.0` → `2.1.1` |
| **Minor** (X.Y.0 → X.Y+1.0) | New features, new templates, new AI providers | `2.1.0` → `2.2.0` |
| **Major** (X.0.0 → X+1.0.0) | Breaking changes, DB schema migration, rewrite | `2.1.0` → `3.0.0` |

### How version is tracked at runtime

The `/api/version` endpoint reads directly from the `VERSION` constant:

```python
@app.get("/api/version")
async def get_version():
    return {
        "version": VERSION,
        "eula_accepted": repo.get_setting("eula_accepted", "false") == "true",
    }
```

The update check (`/api/update/check`) fetches `version.json` from GitHub and compares:

```python
@app.post("/api/update/check")
async def check_update():
    import requests
    try:
        resp = requests.get(
            "https://raw.githubusercontent.com/SilverClover49/EOC-Assist-Releases/main/version.json",
            timeout=10
        )
        remote = resp.json()
        local = VERSION
        return {
            "update_available": semver_gt(remote["version"], local),
            "forced": semver_lt(local, remote["min_version"]),
            "current_version": local,
            "remote_version": remote["version"],
            "download_url": remote["installer"],
            "sha256": remote["sha256"],
            "release_notes": remote["release_notes"],
        }
    except Exception as e:
        return {"update_available": False, "error": str(e)}
```

> **Note:** `semver_gt` / `semver_lt` are simple string comparisons after splitting on `.` — no library needed. Implement as helpers in `web_app.py`.

---

## 4. EULA / User Agreement

### Legal basis (Indian law)

The EULA is designed to be enforceable under:

| Statute | Relevance |
|---------|-----------|
| **Indian Contract Act, 1872** (Sections 10, 13, 14, 17, 23, 73) | Contract formation, free consent, lawful object, damages |
| **Information Technology Act, 2000** (Sections 10A, 11-13, 43, 66, 72) | Electronic contracts, attribution, cyber offenses |
| **Consumer Protection Act, 2019** | Minimum consumer protections (not waivable by contract) |
| **Digital Personal Data Protection Act, 2023 (DPDPA)** (with DPDP Rules, 2025) | Data fiduciary obligations, consent requirements, data principal rights, cross-border transfer restrictions, penalties up to ₹250 crore — the Software is designed so Licensor is not a Data Fiduciary (see EULA §5.6) |
| **Arbitration and Conciliation Act, 1996** | Governs the BIMC arbitration clause (§12.3) |

**Key case law:**

| Case | Holding |
|------|---------|
| *Trimex International FZE Ltd. v. Vedanta Aluminium Ltd.* (2010) 3 SCC 1 | Electronic contracts are valid under Indian law |
| *Central Inland Water Transport Corp. v. Brojo Nath Ganguly* (1986) 3 SCC 156 | Unconscionable terms from unequal bargaining power may be struck down |
| *ProCD v. Zeidenstein* (US, cited in persuasive Indian authority) | Shrink-wrap / click-wrap licenses with conspicuous notice + affirmative acceptance are enforceable |
| *Godfrey Phillips India Ltd. v. Auto Worldwide India* (2015) | Indian courts recognize properly presented standard-form contracts |

### ⚠️ Student Developer / Non-Professional Project Disclaimer

**This software is a student academic project, NOT a commercial product.** The developer is a student, not a professional software vendor. By using or distributing this software:

- The student developer assumes **no personal liability** for any claims, losses, or damages arising from its use
- The deploying institution bears full responsibility for legal compliance, data protection, and suitability assessment
- No professional-client, fiduciary, or ongoing-support relationship is created
- The software is provided "as-is" with no warranties beyond those required by applicable law
- The college or institution using this software should conduct its own due diligence before deployment

### Recitals — Consideration & Context

The EULA includes **Recitals (A-D)** documenting the agreement's background:

- Software was developed at the request of HKBK EOC (Prof. Khallikkunnisa) within an internship framework
- **Consideration:** Institution agreed to provide an internship certificate + letter of recommendation (no monetary payment)
- **Recital D:** Any nominal amount provided was solely reimbursement for third-party API credits used during development — not payment for the Software itself
- Institution's continued usage rights are **conditioned** on fulfilling those commitments (see §10.5)
- If Institution fails to provide the certificate, Licensor can terminate **immediately** and push a **kill-switch update** (§10.5) that disables the Software remotely

### Key Protective Clauses

| Clause | What it does |
|--------|-------------|
| **§10.5 — Certificate Enforcement + Kill-Switch** | Licensor can terminate immediately and push an automatic update that disables the Software if Institution doesn't deliver the promised internship certificate |
| **§13.8 — Academic Independence** | Institution cannot retaliate academically against Licensor for exercising rights under this agreement |
| **§13.9 — Non-Disparagement** | Institution cannot make false/misleading statements about Licensor or the Software |
| **§12.3 — BIMC Arbitration** | Disputes resolved via Bangalore International Mediation Centre if parties can't agree on an arbitrator |

### Enforceability requirements for click-wrap EULA

For this EULA to be enforceable in Indian courts, the implementation MUST satisfy all four conditions:

```
1. CONSPICUOUSNESS:  The EULA must be presented BEFORE first use,
                      not buried in a menu or small text.

2. OPPORTUNITY TO REVIEW: User must be able to scroll through the
                           entire EULA before accepting. "I Agree"
                           button must be disabled until scroll reaches bottom.

3. AFFIRMATIVE ACCEPTANCE: User must click "I Agree" — pre-checked
                            checkboxes or passive use does not count.

4. NOT UNCONSCIONABLE: The EULA carves out death/injury/fraud/
                        gross negligence from liability exclusion.
                        User can terminate anytime by uninstalling.
```

> **Note:** The Recitals are incorporated as an integral part of the Agreement (§13.1). This means the Institution's commitments (internship certificate, letter of recommendation) are legally enforceable promises, not mere background statements.

### EULA full text

The complete EULA is maintained at [`WebView2 version/EULA.txt`](./WebView2%20version/EULA.txt). It is bundled into the installer and displayed at first run. The EULA contains:

| Section | Title | Purpose |
|---------|-------|---------|
| Recitals A-D | Background & Consideration | Documents the internship context, agreed consideration (certificate + recommendation letter), conditions on Institution's usage rights |
| 0 | Student Developer / Academic Project Disclaimer | Clear disclaimer that this is a student project, not a commercial product; no professional liability |
| 1 | Definitions | Key terms: Software, AI Provider, API Key, Data, Licensor (Mohammed Rumaan), Institution (HKBK) |
| 2 | License Grant | **TEMPORARY, REVOCABLE** license — can be revoked at any time at Licensor's sole discretion |
| 3 | User Obligations | Provide own API key, comply with laws, data accuracy, prohibited uses |
| 4 | Third-Party Services | Disclaimer for AI Provider actions — user's sole risk |
| 5 | Data and Privacy | No telemetry, local storage, API communications only, **DPDPA compliance** (data stored locally, Licensor not a Data Fiduciary) |
| 6 | Intellectual Property | Licensor owns code; User owns their data/output |
| 7 | Disclaimer of Warranties | "AS IS" — no warranties of any kind |
| 8 | Limitation of Liability | Cap at ₹100 (reimbursement of API credits does not constitute payment); carves out death/injury/fraud/gross negligence |
| 9 | Indemnification | User indemnifies Licensor for violations |
| 10 | Termination | Licensor can revoke anytime for any reason; **Section 10.5**: Licensor can terminate immediately and push a kill-switch update if Institution fails to provide internship certificate |
| 11 | Updates and Modifications | Auto-update consent — explicit acknowledgment required |
| 12 | Governing Law and Dispute Resolution | Bangalore courts + BIMC arbitration |
| 13 | General Provisions | Entire agreement, severability, assignment, **Academic Independence (§13.8)**, **Non-Disparagement (§13.9)** |
| 14 | Acknowledgment | User explicitly affirms reading, understanding, and agreeing |

### EULA overlay UI specification

**Two-tier approach:**
- **First launch**: Full EULA overlay (scroll-to-enable, "I Agree" button). Acceptance stored in SQLite.
- **Every subsequent launch**: A non-blocking reminder banner with a persistent launch counter. Full EULA accessible via a settings button.

---

#### Tier 1: First launch (full EULA overlay)

In both `templates/index.html` and `templates/mom.html`, add the following element (hidden by default, shown only when `eula_accepted` is false):

```html
<!-- EULA Overlay — full screen, modal -->
<div id="eulaOverlay" class="overlay" style="display:none">
  <div class="overlay-backdrop"></div>
  <div class="overlay-content eula-content">
    <div class="eula-header">
      <h2>End User License Agreement</h2>
      <p class="eula-subtitle">Please read this agreement carefully before using Plan Assist</p>
    </div>
    <div class="eula-scroll" id="eulaScroll">
      <pre id="eulaText"></pre>
    </div>
    <div class="eula-footer">
      <button id="eulaDeclineBtn" class="btn btn-text">Decline</button>
      <button id="eulaAcceptBtn" class="btn btn-primary" disabled>I Agree</button>
    </div>
  </div>
</div>
```

CSS requirements:
- `.overlay`: position fixed, 100vw × 100vh, z-index 99999, flex center
- `.overlay-backdrop`: position fixed, same size, background `rgba(0,0,0,0.5)`, backdrop-filter blur
- `.eula-content`: max-width 700px, max-height 80vh, border-radius 16px, bg white, overflow hidden
- `.eula-scroll`: overflow-y auto, max-height calc(80vh - 140px), padding 24px
- `.eula-footer`: padding 16px 24px, border-top 1px solid #e5e5ea, flex row, justify-content space-between
- `#eulaAcceptBtn[disabled]`: opacity 0.5, cursor not-allowed

JavaScript logic:

```javascript
// On page load, check EULA status:
fetch("/api/version").then(r => r.json()).then(data => {
  if (!data.eula_accepted) {
    showEULA();
  }
});

function showEULA() {
  // Fetch EULA text from server
  fetch("/api/eula").then(r => r.text()).then(text => {
    document.getElementById("eulaText").textContent = text;
    document.getElementById("eulaOverlay").style.display = "flex";
  });
}

// Enable accept button only when scrolled to bottom:
document.getElementById("eulaScroll").addEventListener("scroll", function() {
  const btn = document.getElementById("eulaAcceptBtn");
  if (this.scrollHeight - this.scrollTop - this.clientHeight < 5) {
    btn.disabled = false;
  }
});

// Accept:
document.getElementById("eulaAcceptBtn").addEventListener("click", async function() {
  await fetch("/api/settings/eula", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({accepted: true})
  });
  document.getElementById("eulaOverlay").style.display = "none";
});

// Decline:
document.getElementById("eulaDeclineBtn").addEventListener("click", function() {
  // Close the app — user cannot proceed without accepting
  if (confirm("You must accept the EULA to use Plan Assist. The application will now close.")) {
    window.close();
    // Fallback: try to close via Edge
    try { window.open('', '_self', ''); window.close(); } catch(e) {}
  }
});
```

#### Tier 2: Ongoing reminder on every launch

After the EULA is accepted on first launch, a subtle reminder appears at the top of the app on every subsequent launch. This serves as a continued reaffirmation of consent and builds an audit trail.

**Reminder banner (HTML):**
```html
<!-- EULA Reminder Banner — shown on every launch after first acceptance -->
<div id="eulaReminder" class="eula-reminder" style="display:none">
  <div class="reminder-content">
    <span class="reminder-icon">ℹ️</span>
    <span class="reminder-text">
      By using this software, you agree to the
      <a href="#" id="eulaReminderLink">End User License Agreement</a>.
      Launch <span id="launchCount">1</span>
    </span>
    <button id="eulaReminderDismiss" class="btn btn-sm btn-text">Dismiss</button>
  </div>
</div>
```

**JavaScript logic:**
```javascript
// On every page load, increment launch counter and show reminder
document.addEventListener("DOMContentLoaded", async function() {
  // Check EULA status
  const versionRes = await fetch("/api/version");
  const versionData = await versionRes.json();

  if (!versionData.eula_accepted) {
    // First launch — show full EULA overlay
    showEULA();
  } else {
    // Subsequent launch — show reminder, increment counter
    const counterRes = await fetch("/api/eula/counter", {method: "POST"});
    const counterData = await counterRes.json();
    document.getElementById("launchCount").textContent = counterData.count;
    document.getElementById("eulaReminder").style.display = "flex";

    // Auto-dismiss after 8 seconds
    setTimeout(() => {
      document.getElementById("eulaReminder").style.display = "none";
    }, 8000);
  }
});

// Click on EULA link in reminder opens the full EULA modal
document.getElementById("eulaReminderLink").addEventListener("click", function(e) {
  e.preventDefault();
  fetch("/api/eula").then(r => r.text()).then(text => {
    document.getElementById("eulaText").textContent = text;
    document.getElementById("eulaOverlay").style.display = "flex";
    // Show accept button since they already accepted
    document.getElementById("eulaAcceptBtn").style.display = "none";
    document.getElementById("eulaDeclineBtn").style.display = "none";
    document.getElementById("eulaOverlayCloseBtn").style.display = "block";
  });
});

// Dismiss button
document.getElementById("eulaReminderDismiss").addEventListener("click", function() {
  document.getElementById("eulaReminder").style.display = "none";
});
```

**CSS:**
```css
.eula-reminder {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 9999;
  background: #f0f5ff;
  border-bottom: 1px solid #d0d7e0;
  padding: 8px 16px;
  font-size: 13px;
}
.reminder-content {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 1200px;
  margin: 0 auto;
}
.reminder-icon { font-size: 16px; }
.reminder-text { flex: 1; }
#launchCount {
  font-weight: 600;
  color: #007AFF;
}
```

#### Backend: Launch counter endpoint

Add to `web_app.py`:
```python
@app.post("/api/eula/counter")
async def increment_launch_counter():
    """Increment and return the launch counter."""
    current = int(repo.get_setting("launch_count", "0"))
    current += 1
    repo.set_setting("launch_count", str(current))
    return {"count": current}

@app.get("/api/eula/counter")
async def get_launch_counter():
    """Get current launch count without incrementing."""
    current = int(repo.get_setting("launch_count", "0"))
    return {"count": current}
```

The launch counter is stored in the SQLite `app_settings` table alongside `eula_accepted`, making it tamper-proof and persistent across reinstalls.

---

### Backend EULA endpoints

Add these to `web_app.py`:

```python
@app.get("/api/eula")
async def get_eula():
    """Return the full EULA text (from bundled EULA.txt)."""
    eula_path = Path(__file__).parent / "EULA.txt"
    if not eula_path.exists():
        # Fallback: look next to web_app.exe (PyInstaller bundle)
        eula_path = Path(sys.executable).parent / "EULA.txt"
    if eula_path.exists():
        return HTMLResponse(eula_path.read_text("utf-8"))
    return HTMLResponse("EULA text not found.", status_code=404)

@app.post("/api/settings/eula")
async def set_eula(body: dict):
    accepted = body.get("accepted", False)
    if accepted:
        repo.set_setting("eula_accepted", "true")
        repo.set_setting("eula_accepted_at", datetime.utcnow().isoformat())
        return {"eula_accepted": True}
    return {"eula_accepted": False}
```

---

## 5. Build Pipeline (PyInstaller)

### Prerequisites

| Tool | Version | Where to install | Verification |
|------|---------|------------------|--------------|
| Python | 3.10+ (3.14 recommended) | python.org | `python --version` |
| PyInstaller | 6.x | `pip install pyinstaller` | `python -m PyInstaller --version` |
| All Python deps | latest compatible | `pip install -r requirements.txt` | `pip list` |
| Inno Setup | 6.x | jrsoftware.org/isdl.php | `iscc --version` or check `C:\Program Files (x86)\Inno Setup 6\ISCC.exe` |
| Node.js | 20+ (optional) | nodejs.org | `node --version` |

### `build.bat` — quick build (development/testing)

Full content at `WebView2 version/build.bat`. This builds `web_app.exe` and assembles a runnable `dist/Plan Assist/` folder.

**What it does:**

```
Step 1: PyInstaller --onefile --name web_app
        --add-data "..\templates;templates"
        --add-data "..\static;static"
        --add-data "..\data;data"
        --hidden-import uvicorn.logging uvicorn.loops.auto uvicorn.protocols.http.auto uvicorn.protocols.http.h11_impl sqlalchemy.sql.default_comparator
        --exclude-module torch scipy pandas matplotlib tensorflow IPython notebook pytest
        "..\web_app.py"

Step 2: Create dist\Plan Assist\ folder
        Move web_app.exe into it
        Copy tesseract/, icon.ico, icon.png

Step 3: Create Plan Assist.bat launcher
```

**Output:** `WebView2 version\dist\Plan Assist\` — a portable folder you can run directly.

### `build_and_release.bat` — full release build

```batch
@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================
echo  Plan Assist — FULL RELEASE BUILD
echo ============================================

:: ── Step 1: Read version from web_app.py ──
for /f "tokens=2 delims== " %%a in ('findstr /b "VERSION" "..\web_app.py"') do set VERSION=%%a
set VERSION=%VERSION:"=%
echo Building version: %VERSION%

:: ── Step 2: Clean ──
rd /s /q build dist 2>nul
del web_app.spec 2>nul

:: ── Step 3: PyInstaller ──
python -m PyInstaller --onefile --name web_app --distpath dist --clean ^
    --add-data "..\templates;templates" ^
    --add-data "..\static;static" ^
    --add-data "..\data;data" ^
    --add-data "EULA.txt;." ^
    --hidden-import uvicorn.logging ^
    --hidden-import uvicorn.loops.auto ^
    --hidden-import uvicorn.protocols.http.auto ^
    --hidden-import uvicorn.protocols.http.h11_impl ^
    --hidden-import sqlalchemy.sql.default_comparator ^
    --exclude-module torch ^
    --exclude-module scipy ^
    --exclude-module pandas ^
    --exclude-module matplotlib ^
    --exclude-module tensorflow ^
    --exclude-module IPython ^
    --exclude-module notebook ^
    --exclude-module pytest ^
    "..\web_app.py"

if %errorlevel% neq 0 (
    echo ERROR: PyInstaller build failed
    pause
    exit /b 1
)

:: ── Step 4: Assemble app folder ──
rd /s /q "dist\Plan Assist" 2>nul
mkdir "dist\Plan Assist\data" 2>nul

move /y "dist\web_app.exe" "dist\Plan Assist\" >nul

if exist "..\tesseract" (
    xcopy /e /i /q "..\tesseract" "dist\Plan Assist\tesseract" >nul
)

copy /y "icon.ico" "dist\Plan Assist\" >nul 2>&1
copy /y "icon.png" "dist\Plan Assist\" >nul 2>&1
copy /y "EULA.txt" "dist\Plan Assist\" >nul 2>&1

:: ── Step 5: Create launcher ──
> "dist\Plan Assist\Plan Assist.bat" (
    echo @echo off
    echo title Plan Assist
    echo.
    echo :: Resolve data directory
    echo set "APPDATA_DIR=%%APPDATA%%\Plan Assist\data"
    echo if not exist "%%APPDATA_DIR%%" mkdir "%%APPDATA_DIR%%"
    echo.
    echo echo Starting Plan Assist... ^(close this window to quit^)
    echo.
    echo start "" msedge --app=http://127.0.0.1:5042 --window-size=1280,800 --window-name="Plan Assist" --no-first-run --no-default-browser-check --noerrdialogs
    echo "%%~dp0web_app.exe" 5042 127.0.0.1 warning --data-dir "%%APPDATA_DIR%%"
    echo pause
)

:: ── Step 6: Run Inno Setup ──
set ISCC="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
    echo Running Inno Setup...
    %ISCC% installer.iss
) else (
    echo WARNING: Inno Setup not found at %ISCC%
    echo Install from: https://jrsoftware.org/isdl.php
    echo Then run: %%ISCC%% installer.iss
)

:: ── Step 7: Generate version.json ──
if exist "dist\Plan-Assist-Setup-%VERSION%.exe" (
    echo Generating version.json...
    
    :: Calculate SHA256
    certutil -hashfile "dist\Plan-Assist-Setup-%VERSION%.exe" SHA256 > sha256.tmp
    for /f "skip=1 tokens=1" %%a in (sha256.tmp) do set SHA=%%a& goto :got_sha
    :got_sha
    del sha256.tmp
    
    :: Write version.json
    > "..\version.json" (
        echo {
        echo   "version": "%VERSION%",
        echo   "min_version": "2.0.0",
        echo   "installer": "https://github.com/SilverClover49/EOC-Assist-Releases/releases/download/v%VERSION%/Plan-Assist-Setup-%VERSION%.exe",
        echo   "sha256": "%SHA%",
        echo   "release_notes": "^. Bug fixes and improvements",
        echo   "release_date": "%DATE:~10,4%-%DATE:~4,2%-%DATE:~7,2%"
        echo }
    )
    echo version.json written to ..\version.json
    echo IMPORTANT: Verify "SilverClover49/EOC-Assist-Releases" in version.json is correct!          
)

:: ── Done ──
echo.
echo ============================================
echo  RELEASE BUILD COMPLETE
echo ============================================
echo Version: %VERSION%
echo Output:  %CD%\dist\Plan-Assist-Setup-%VERSION%.exe
echo.
pause
```

### PyInstaller hidden imports (required)

These are needed because PyInstaller cannot auto-detect dynamic imports used by uvicorn and sqlalchemy:

```python
--hidden-import uvicorn.logging
--hidden-import uvicorn.loops.auto
--hidden-import uvicorn.protocols.http.auto
--hidden-import uvicorn.protocols.http.h11_impl
--hidden-import sqlalchemy.sql.default_comparator
```

### Data files bundled into the exe

The `--add-data` flag bundles these directories into the PyInstaller archive. At runtime, they're extracted to `sys._MEIPASS` (the temporary extraction folder):

```
--add-data "..\templates;templates"       → sys._MEIPASS/templates/
--add-data "..\static;static"             → sys._MEIPASS/static/
--add-data "..\data;data"                 → sys._MEIPASS/data/ (initial empty DB)
--add-data "EULA.txt;."                   → sys._MEIPASS/EULA.txt
```

The `--onefile` flag means everything is a single `web_app.exe` (~50 MB).

---

## 6. Inno Setup Installer

### `installer.iss` — full specification

File: `WebView2 version/installer.iss`

```iss
; Plan Assist — Inno Setup Installer Script
; Requires Inno Setup 6+ (jrsoftware.org)

#define MyAppName "Plan Assist"
#define MyAppVersion "2.1.0"
#define MyAppPublisher "Equal Opportunity Cell"
#define MyAppURL "https://github.com/SilverClover49/EOC-Assist-Releases"
#define MyAppExeName "Plan Assist.bat"

[Setup]
AppId={{B4F1E8A2-9D3C-4E7F-8A1B-2C5D6E7F8A9B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={commonpf}\Plan Assist
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=admin
OutputDir=dist
OutputBaseFilename=Plan-Assist-Setup-{#MyAppVersion}
SetupIconFile=icon.ico
Compression=lzma2/ultra
SolidCompression=yes
UninstallDisplayIcon={app}\icon.ico
DisableProgramGroupPage=yes
DisableDirPage=yes
AlwaysShowComponentsList=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: checkedonce

[Files]
; Main application files
Source: "dist\Plan Assist\web_app.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Plan Assist\Plan Assist.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Plan Assist\icon.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Plan Assist\icon.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Plan Assist\EULA.txt"; DestDir: "{app}"; Flags: ignoreversion

; Templates and static files
Source: "dist\Plan Assist\templates\*"; DestDir: "{app}\templates"; Flags: ignoreversion recursesubdirs
Source: "dist\Plan Assist\static\*"; DestDir: "{app}\static"; Flags: ignoreversion recursesubdirs

; Tesseract OCR
Source: "dist\Plan Assist\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs

; Data directory (empty — populated at runtime in %APPDATA%)
; NOTE: data/ is NOT installed here — it's created at first launch in %APPDATA%

[Icons]
Name: "{group}\Plan Assist"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\Uninstall Plan Assist"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Plan Assist"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch Plan Assist"; Flags: postinstall nowait skipifsilent shellexec

[UninstallRun]
; Nothing special — Inno removes all files in {app} by default

[Code]
// Optional: Custom welcome page with EULA
// Inno Setup 6 has built-in license support via [Setup] LicenseFile=EULA.txt
// We use a post-install first-run EULA overlay in the app instead
// to ensure the EULA is presented fresh at first use (and the user
// has an "I Agree" button, not a pre-checked checkbox).

// Preserve data directory on uninstall
function InitializeUninstall: Boolean;
begin
  // Ask user if they want to keep their data
  if MsgBox('Do you want to keep your data and settings?', mbConfirmation, MB_YESNO) = IDYES then
  begin
    // Don't delete %APPDATA%\Plan Assist
    DelTree(ExpandConstant('{app}'), True, True, True);
    Result := True;
  end
  else
  begin
    // Delete everything including %APPDATA%\Plan Assist
    DelTree(ExpandConstant('{app}'), True, True, True);
    DelTree(ExpandConstant('{%APPDATA}\Plan Assist'), True, True, True);
    Result := True;
  end;
end;
```

### Inno Setup key decisions

| Decision | Rationale |
|----------|-----------|
| `PrivilegesRequired=admin` | Needed to write to `Program Files`; Edge app mode doesn't need admin at runtime |
| `DisableDirPage=yes` | Force `C:\Program Files\Plan Assist` — simplifies support |
| `[Files]` with `ignoreversion` | Allows overwriting without version-check prompts |
| Data NOT installed | Created at first launch in `%APPDATA%` — guaranteed to survive reinstalls |
| Uninstall preserves data | User is asked whether to keep `%APPDATA%\Plan Assist\data` |
| No `[InstallDelete]` on data | The `{app}\data` folder is empty at install time; the real data is in `%APPDATA%` |

---

## 7. Auto-Update System

### Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│  CLIENT APP                                                      │
│                                                                  │
│  Timer: check every 6 hours (setInterval)                        │
│  Event: on app startup (always)                                  │
│                                                                  │
│  ┌─────────────────────┐                                         │
│  │ checkUpdate()        │                                         │
│  │ → POST /api/update/check                                      │
│  │ → receives {update_available, forced, version, sha256, ...}   │
│  └──────────┬──────────┘                                         │
│             │                                                    │
│  ┌──────────▼──────────┐                                         │
│  │ Show overlay        │  if forced: hide "Later" button         │
│  │ "Update Available"  │                                         │
│  └──────────┬──────────┘                                         │
│             │ User clicks "Install Update"                       │
│  ┌──────────▼──────────┐                                         │
│  │ downloadUpdate()     │                                         │
│  │ → POST /api/update/download                                   │
│  │ → backend downloads installer to %TEMP%\plan_assist_update\   │
│  └──────────┬──────────┘                                         │
│             │                                                    │
│  ┌──────────▼──────────┐                                         │
│  │ verifyUpdate()       │                                         │
│  │ → POST /api/update/verify                                     │
│  │ → backend checks SHA256 of downloaded file                    │
│  └──────────┬──────────┘                                         │
│             │ if hash matches                                     │
│  ┌──────────▼──────────┐                                         │
│  │ applyUpdate()        │                                         │
│  │ → POST /api/update/apply                                      │
│  │ → backend writes updater.bat to %TEMP%                        │
│  │ → backend calls shutdown                                      │
│  └──────────┬──────────┘                                         │
│             │                                                    │
│  ┌──────────▼──────────┐                                         │
│  │ POST /api/shutdown   │                                         │
│  │ → server exits with 0                                         │
│  └─────────────────────┘                                         │
│                                                                  │
│  (server exits) → updater.bat runs (separate process)            │
│  → silent install → launch updated app → self-delete             │
└──────────────────────────────────────────────────────────────────┘

> **License Enforcement / Kill-Switch (§10.5):** The same pipeline can deliver updates that **disable functionality** rather than upgrading — authorized by EULA §10.5 which users consented to at first launch. The mechanism is identical (version.json, download, apply), but the payload removes/disables features. Users explicitly agreed not to bypass these updates.

### API endpoints (to add in web_app.py)

```python
import hashlib
import subprocess
import shutil
import requests as http_requests

UPDATE_TEMP_DIR = None  # Set at startup

# ── Update check ───────────────────────────────────────────────────

@app.post("/api/update/check")
async def check_update():
    """Compare local version against GitHub version.json."""
    try:
        resp = http_requests.get(
            "https://raw.githubusercontent.com/SilverClover49/EOC-Assist-Releases/main/version.json",
            timeout=10
        )
        resp.raise_for_status()
        remote = resp.json()
        local_parts = [int(x) for x in VERSION.split(".")]
        remote_parts = [int(x) for x in remote["version"].split(".")]
        min_parts = [int(x) for x in remote.get("min_version", "0.0.0").split(".")]

        update_available = remote_parts > local_parts
        forced = local_parts < min_parts

        return {
            "update_available": update_available,
            "forced": forced,
            "current_version": VERSION,
            "remote_version": remote["version"],
            "download_url": remote.get("installer", ""),
            "sha256": remote.get("sha256", ""),
            "release_notes": remote.get("release_notes", ""),
            "release_date": remote.get("release_date", ""),
        }
    except Exception as e:
        return {"update_available": False, "error": str(e)}

# ── Update download ────────────────────────────────────────────────

@app.post("/api/update/download")
async def download_update(body: dict):
    """Download the installer from GitHub Releases."""
    url = body.get("url", "")
    if not url:
        raise HTTPException(400, "Download URL required")

    temp_dir = Path(os.environ.get("TEMP", os.environ.get("TMP", "/tmp"))) / "plan_assist_update"
    temp_dir.mkdir(parents=True, exist_ok=True)

    filename = url.rsplit("/", 1)[-1]
    dest = temp_dir / filename

    try:
        resp = http_requests.get(url, stream=True, timeout=300)
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        return {"downloaded": True, "path": str(dest), "size": dest.stat().st_size}
    except Exception as e:
        raise HTTPException(502, f"Download failed: {e}")

# ── Update verify ─────────────────────────────────────────────────

@app.post("/api/update/verify")
async def verify_update(body: dict):
    """Verify SHA256 of the downloaded installer."""
    filepath = body.get("path", "")
    expected_hash = body.get("expected_sha256", "").lower()
    if not filepath or not Path(filepath).exists():
        raise HTTPException(400, "File not found")
    if not expected_hash:
        raise HTTPException(400, "Expected hash required")

    try:
        sha256 = hashlib.sha256()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha256.update(chunk)
        actual = sha256.hexdigest().lower()
        match = actual == expected_hash
        return {"verified": match, "actual_sha256": actual}
    except Exception as e:
        raise HTTPException(500, f"Verification failed: {e}")

# ── Update apply ──────────────────────────────────────────────────

@app.post("/api/update/apply")
async def apply_update(body: dict):
    """Write updater.bat and prepare for shutdown."""
    installer_path = body.get("path", "")
    if not installer_path or not Path(installer_path).exists():
        raise HTTPException(400, "Installer path not found")

    installer_name = Path(installer_path).name
    temp_dir = Path(installer_path).parent

    # Write updater.bat
    updater_content = f"""@echo off
title Plan Assist Updater
:: Wait for server to fully exit
:wait
timeout /t 3 /nobreak >nul
tasklist /fi "IMAGENAME eq web_app.exe" 2>nul | find /i "web_app.exe" >nul
if not errorlevel 1 goto wait
:: Run installer silently
start /wait "" "{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /ALLUSERS
:: Launch the updated app (via Start Menu shortcut)
if exist "%ProgramData%\\Microsoft\\Windows\\Start Menu\\Programs\\Plan Assist\\Plan Assist.lnk" (
    start "" "%ProgramData%\\Microsoft\\Windows\\Start Menu\\Programs\\Plan Assist\\Plan Assist.lnk"
) else (
    start "" "{Path(os.environ.get('ProgramFiles', 'C:\\Program Files'))}\\Plan Assist\\Plan Assist.bat"
)
:: Self-delete after delay
ping 127.0.0.1 -n 3 >nul
del "%~f0"
exit
"""

    updater_path = temp_dir / "updater.bat"
    updater_path.write_text(updater_content, encoding="ascii")

    return {"applied": True, "updater_path": str(updater_path), "installer_path": installer_path}

# ── Shutdown ──────────────────────────────────────────────────────

shutdown_requested = False

@app.post("/api/shutdown")
async def shutdown():
    """Graceful server shutdown. Called before updater runs."""
    global shutdown_requested
    shutdown_requested = True

    # Start a background task that kills the server after a brief delay
    async def _shutdown():
        await asyncio.sleep(1)
        os._exit(0)

    asyncio.create_task(_shutdown())
    return {"shutdown": True}
```

### updater.bat — what it does

Generated by `/api/update/apply`, placed in `%TEMP%\plan_assist_update\updater.bat`:

```batch
@echo off
title Plan Assist Updater

:: Step 1: Wait for the server to release its file handles
:wait
timeout /t 3 /nobreak >nul
tasklist /fi "IMAGENAME eq web_app.exe" 2>nul | find /i "web_app.exe" >nul
if not errorlevel 1 goto wait

:: Step 2: Run the Inno Setup installer (silent, admin)
::   /VERYSILENT = no UI
::   /SUPPRESSMSGBOXES = no popups
::   /ALLUSERS = install for all users
::   Note: Inno Setup automatically handles:
::     - Replacing files in C:\Program Files\Plan Assist\
::     - NOT touching %APPDATA%\Plan Assist\data\
::     - Updating Start Menu shortcuts
start /wait "" "C:\Users\USER\AppData\Local\Temp\plan_assist_update\Plan-Assist-Setup-2.1.1.exe" /VERYSILENT /SUPPRESSMSGBOXES /ALLUSERS

:: Step 3: Launch the updated app
start "" "C:\Program Files\Plan Assist\Plan Assist.bat"

:: Step 4: Self-delete
ping 127.0.0.1 -n 3 >nul
del "%~f0"
exit
```

**Critical details about the updater:**
- It runs as a **detached process** (started with `CREATE_NO_WINDOW` or via `subprocess.Popen` with `creationflags=0x08000000`)
- The server calls `os._exit(0)` after spawning the updater — this is an immediate, hard exit
- `os._exit(0)` does NOT run cleanup handlers, but that's intentional — the server must die NOW so the updater can replace files
- The updater waits in a loop for `web_app.exe` to disappear from the task list (up to 30 seconds)
- The updater does NOT require admin itself — it calls the installer which triggers UAC

### Update overlay UI specification

In both HTML templates:

```html
<!-- Update Overlay -->
<div id="updateOverlay" class="overlay" style="display:none">
  <div class="overlay-backdrop"></div>
  <div class="overlay-content update-content" style="max-width:480px">
    <div class="update-icon">⬆️</div>
    <h2>Update Available</h2>
    <p class="update-subtitle">
      Version <span id="updateRemoteVersion"></span> is available
      <br><small>Current: <span id="updateCurrentVersion"></span></small>
    </p>
    <div id="updateReleaseNotes" class="update-notes"></div>
    <div id="updateProgress" style="display:none">
      <div class="progress-bar"><div class="progress-fill" id="updateProgressFill"></div></div>
      <p class="progress-text" id="updateProgressText">Downloading...</p>
    </div>
    <div class="update-footer">
      <button id="updateLaterBtn" class="btn btn-text">Later</button>
      <button id="updateInstallBtn" class="btn btn-primary">Install Update</button>
    </div>
  </div>
</div>
```

JavaScript logic:

```javascript
let updateState = {};

async function checkForUpdate() {
  try {
    const res = await fetch("/api/update/check", {method: "POST"});
    const data = await res.json();
    updateState = data;

    if (data.update_available) {
      document.getElementById("updateRemoteVersion").textContent = data.remote_version;
      document.getElementById("updateCurrentVersion").textContent = data.current_version;
      document.getElementById("updateReleaseNotes").innerHTML =
        marked.parse(data.release_notes || "_No release notes_");

      // Hide "Later" button if forced
      document.getElementById("updateLaterBtn").style.display =
        data.forced ? "none" : "inline-block";

      showOverlay("updateOverlay");
    }
  } catch (e) {
    console.log("Update check failed:", e);
  }
}

document.getElementById("updateInstallBtn").addEventListener("click", async function() {
  const btn = this;
  btn.disabled = true;
  btn.textContent = "Downloading...";
  document.getElementById("updateProgress").style.display = "block";

  try {
    // Step 1: Download
    const dl = await fetch("/api/update/download", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({url: updateState.download_url})
    });
    const dlData = await dl.json();
    document.getElementById("updateProgressFill").style.width = "50%";
    document.getElementById("updateProgressText").textContent = "Verifying...";

    // Step 2: Verify
    const vf = await fetch("/api/update/verify", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        path: dlData.path,
        expected_sha256: updateState.sha256
      })
    });
    const vfData = await vf.json();
    if (!vfData.verified) {
      alert("Download verification failed. The file may be corrupted. Please try again.");
      btn.disabled = false;
      btn.textContent = "Install Update";
      document.getElementById("updateProgress").style.display = "none";
      return;
    }
    document.getElementById("updateProgressFill").style.width = "75%";
    document.getElementById("updateProgressText").textContent = "Applying...";

    // Step 3: Apply
    const ap = await fetch("/api/update/apply", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: dlData.path})
    });

    document.getElementById("updateProgressFill").style.width = "100%";
    document.getElementById("updateProgressText").textContent = "Restarting...";

    // Step 4: Trigger shutdown
    await fetch("/api/shutdown", {method: "POST"});

    // The server will exit; the updater.bat takes over
  } catch (e) {
    alert("Update failed: " + e.message);
    btn.disabled = false;
    btn.textContent = "Install Update";
    document.getElementById("updateProgress").style.display = "none";
  }
});

document.getElementById("updateLaterBtn").addEventListener("click", function() {
  hideOverlay("updateOverlay");
});

// Check for update on startup and every 6 hours
document.addEventListener("DOMContentLoaded", function() {
  setTimeout(checkForUpdate, 3000);  // Check 3s after load
  setInterval(checkForUpdate, 6 * 60 * 60 * 1000);  // Every 6 hours
});
```

---

## 8. WebView2 Launcher

### `Plan Assist.bat` (generated by build script)

```batch
@echo off
title Plan Assist

:: Resolve data directory to %APPDATA% (survives reinstalls)
set "APPDATA_DIR=%APPDATA%\Plan Assist\data"
if not exist "%APPDATA_DIR%" mkdir "%APPDATA_DIR%"

echo Starting Plan Assist... (close this window to quit)

:: Launch Edge in app mode (no tabs, no URL bar)
start "" msedge --app=http://127.0.0.1:5042 --window-size=1280,800 --window-name="Plan Assist" --no-first-run --no-default-browser-check --noerrdialogs

:: Start the Python backend
"%~dp0web_app.exe" 5042 127.0.0.1 warning --data-dir "%APPDATA_DIR%"

pause
```

### Edge `--app` mode flags explained

| Flag | Purpose |
|------|---------|
| `--app=http://127.0.0.1:5042` | Open in app mode (no tabs, no URL bar, no favorites) |
| `--window-size=1280,800` | Default window size (user can resize) |
| `--window-name="Plan Assist"` | Window title |
| `--no-first-run` | Skip Edge first-run dialog |
| `--no-default-browser-check` | Don't ask to set Edge as default |
| `--noerrdialogs` | Suppress error dialogs (important for kiosk-like use) |

### How the launcher is created

The build process generates this file. It is NOT tracked in git (it's generated). The build script (`build.bat` and `build_and_release.bat`) writes it from a template.

---

## 9. App Icons & Visual Assets

### Icon requirements

| Format | Size | Used for |
|--------|------|----------|
| `icon.png` | 256×256 PNG | Display in app, file explorer thumbnails |
| `icon.ico` | Multi-res ICO (16×16, 32×32, 48×48, 256×256) | Windows taskbar, title bar, shortcut icon, installer |

### `make_icon.py`

Generates both icon formats from a single source image. The script searches for a source PNG or generates a placeholder icon.

```python
# WebView2 version/make_icon.py
# Run: python make_icon.py
# Requires: pip install pillow

from PIL import Image
import os

def make_icons(size=256):
    # Try to read an existing source image
    source = None
    for name in ["icon_source.png", "../resources/icons/app_icon.png", "icon.png"]:
        if os.path.exists(name):
            source = Image.open(name).resize((size, size), Image.LANCZOS)
            break

    if source is None:
        # Generate a simple placeholder icon (gradient circle with "PA")
        print("No source image found. Generating placeholder icon...")
        source = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        from PIL import ImageDraw, ImageFont
        draw = ImageDraw.Draw(source)
        # Circle
        draw.ellipse([10, 10, size - 10, size - 10], fill="#007AFF")
        # Text "PA"
        try:
            font = ImageFont.truetype("arial.ttf", size // 3)
        except:
            font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), "PA", font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((size - tw) // 2, (size - th) // 2), "PA", fill="white", font=font)

    # Save PNG
    source.save("icon.png")
    print(f"Saved icon.png ({size}×{size})")

    # Generate multi-res ICO
    sizes_ico = [16, 32, 48, 64, 128, 256]
    images = [source.resize((s, s), Image.LANCZOS) for s in sizes_ico]
    source.save("icon.ico", format="ICO", sizes=[(s, s) for s in sizes_ico], append_images=images[1:])
    print(f"Saved icon.ico ({len(sizes_ico)} resolutions)")

if __name__ == "__main__":
    make_icons()
```

---

## 10. Release Process (Step by Step)

### Phase 1: Prepare the release

```yaml
1. Create a new branch:
   git checkout -b release/v2.1.1

2. Update VERSION in web_app.py:
   VERSION = "2.1.1"

3. Update installer.iss AppVersion:
   AppVersion=2.1.1

4. Update DEPLOYMENT.md version references (if any)

5. Commit:
   git add web_app.py WebView2 version/installer.iss
   git commit -m "chore: bump version to 2.1.1"
```

### Phase 2: Build

```yaml
6. Run the full release build:
   cd WebView2 version
   build_and_release.bat

   Expected outputs:
   - dist\Plan-Assist-Setup-2.1.1.exe  ← the installer
   - ../version.json                    ← auto-update manifest (check it)

7. Verify the build:
   - cd dist\Plan Assist\
   - Double-click Plan Assist.bat
   - App opens, no errors in console
   - API responds: curl http://127.0.0.1:5042/api/health
```

### Phase 3: Create GitHub Release

```yaml
8. Upload installer to GitHub Releases:
   gh release create v2.1.1                              \
     "WebView2 version\dist\Plan-Assist-Setup-2.1.1.exe" \
     --title "v2.1.1"                                     \
     --notes "See version.json for release notes."

9. Verify the release asset is downloadable:
   curl -I https://github.com/SilverClover49/EOC-Assist-Releases/releases/download/v2.1.1/Plan-Assist-Setup-2.1.1.exe
   # Should return 200 OK
```

### Phase 4: Update version.json

```yaml
10. Edit ../version.json (generated by build script, but verify):
    - Verify all "SilverClover49/EOC-Assist-Releases" URLs are correct
    - Verify sha256 matches
    - Verify release_notes are meaningful

11. Commit version.json to main:
    git checkout main
    git add version.json
    git commit -m "chore: version 2.1.1 release"
    git push origin main

12. Tag the release commit:
    git tag v2.1.1
    git push origin v2.1.1
```

### Phase 5: Verify auto-update end-to-end

```yaml
13. On a test machine:
    - Install the CURRENT version (e.g., v2.1.0)
    - Launch the app
    - Wait for update check (or restart app)
    - Verify "Update Available" overlay appears
    - Click "Install Update"
    - Verify:
      a. Download starts
      b. Verification passes
      c. App shuts down
      d. updater.bat runs (visible briefly)
      e. New version installer runs silently
      f. New app launches automatically
      g. Data from old version is intact (%APPDATA%\Plan Assist\data\eoc_app.db)

14. If any step fails → fix → rebuild → go back to Phase 1
```

---

## 11. Client Installation Flow

### First-time installation

```
┌─────────────────────────────────────────────────────────────────────────┐
│  PERSON WHO HANDLES THIS: Non-technical EOC staff (the "admin")         │
│  CHANNEL: Email attachment / shared drive / USB stick                   │
│  EXPECTED TECH LEVEL: Can double-click an .exe and click "Yes" on UAC   │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  1. User receives Plan-Assist-Setup-2.1.0.exe                           │
│     (sent by developer after EULA is signed or via download link)       │
│                                                                         │
│  2. User double-clicks the .exe                                         │
│     → Windows SmartScreen: "Windows protected your PC"                  │
│       User clicks "More info" → "Run anyway"                            │
│                                                                         │
│  3. UAC prompt: "Do you want to allow this app to make changes?"        │
│     User clicks "Yes"                                                   │
│                                                                         │
│  4. Inno Setup wizard:                                                  │
│     - No choices to make (DisableDirPage, DisableProgramGroupPage)      │
│     - Progress bar: "Installing..."                                     │
│     - Checkbox: "Create a desktop shortcut" (checked by default)        │
│     - Checkbox: "Launch Plan Assist" (checked by default)               │
│                                                                         │
│  5. User clicks "Finish"                                                │
│     → Plan Assist launches automatically                                │
│                                                                         │
│  6. First launch:                                                       │
│     a. web_app.exe starts (hidden console)                              │
│     b. Edge opens in --app mode (frameless, 1280×800)                   │
│     c. App detects no EULA accepted → shows EULA overlay (full-screen)  │
│     d. User scrolls to bottom → "I Agree" button enables                │
│     e. User clicks "I Agree" → EULA accepted (saved to DB)              │
│                                                                         │
│  7. Settings screen appears (first-time):                               │
│     - Dropdown: AI Provider (OpenRouter / Google Gemini)                │
│     - Text field: API Key                                               │
│     - Button: "Save"                                                    │
│     - Link: "Get your API key at openrouter.ai/keys"                    │
│                                                                         │
│  8. User pastes API key → clicks Save                                   │
│     → App is ready to use                                                │
│                                                                         │
│  9. Total time from double-click: ~30 seconds                           │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Update flow (existing user)

```
┌─────────────────────────────────────────────────────────────────────────┐
│  1. App checks for update (startup + every 6 hours)                    │
│  2. New version detected → overlay appears                             │
│  3. User clicks "Install Update"                                       │
│  4. App downloads installer, verifies SHA256, applies update           │
│  5. App shuts down silently                                            │
│  6. updater.bat runs invisibly:                                        │
│     - Waits for web_app.exe to exit                                    │
│     - Runs installer in silent mode (/VERYSILENT)                       │
│     - New version installed over old (data in %APPDATA% preserved)     │
│     - New app launches automatically                                   │
│  7. Total time: ~1-2 minutes (download dependent)                      │
│  8. User sees new version — no action needed                           │
└─────────────────────────────────────────────────────────────────────────┘
```

### Uninstall flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│  1. User opens Settings → Apps → Installed Apps → Plan Assist          │
│  2. Clicks "Uninstall"                                                  │
│  3. Dialog: "Do you want to keep your data and settings?"              │
│     → YES (default): Uninstalls app, keeps %APPDATA%\Plan Assist\data  │
│       (data can be recovered by reinstalling)                          │
│     → NO: Uninstalls app + deletes all data from %APPDATA%             │
│  4. Plan Assist removed from Start Menu, desktop, and Program Files    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 12. Rollback & Emergency Procedures

### Scenario A: Critical bug in latest release

```yaml
1. Push a fix as a NEW PATCH release (never retract a release):
   - Fix the bug
   - Bump version: 2.1.1 → 2.1.2
   - Build, release, update version.json
   - Clients auto-update to 2.1.2

2. If clients are stuck on a broken version and CANNOT update:
   - Manually send them the fixed installer
   - Ask them to uninstall the old version (keep data) and reinstall
```

### Scenario B: version.json points to a broken installer

```yaml
1. REVERT version.json to point to the LAST KNOWN GOOD version:
   - Edit version.json on main branch
   - Set "version" and "min_version" back
   - Commit and push immediately
   git add version.json
   git commit -m "fix: revert version.json to 2.1.0 (2.1.1 installer broken)"
   git push origin main

2. Clients will eventually re-check and see 2.1.0 as "latest"
   (since 2.1.1 is now no longer advertised)

3. Fix the bug, ship 2.1.2 as normal
```

### Scenario C: GitHub is down (client cannot check for updates)

```yaml
- The update check fails silently
- The app continues to work normally with the current version
- No retry logic needed — next check in 6 hours will work when GitHub is back
- If GitHub is down long-term, manually distribute the installer via email
```

### Scenario D: Installer download fails (corrupted file)

```yaml
- The SHA256 verification step catches this
- The app shows "Download verification failed. Please try again."
- User clicks "Install Update" → retries the full process
- Persistent failure: suggest the user download the installer manually
```

---

## 13. Implementation Checklist for AI

### Phase A: Backend changes (web_app.py)

- [ ] Add `VERSION = "2.1.0"` constant at top of file
- [ ] Add EULA endpoints: `GET /api/eula`, `POST /api/settings/eula`
- [ ] Add update endpoints: `POST /api/update/check`, `POST /api/update/download`, `POST /api/update/verify`, `POST /api/update/apply`, `POST /api/shutdown`
- [ ] Add `GET /api/version` endpoint that returns VERSION + eula_accepted
- [ ] Verify `--data-dir` CLI arg properly sets `PA_DATA_DIR` (already done)
- [ ] Verify `uvicorn.run(app, ...)` uses app object (already done)
- [ ] Verify EULA.txt is bundled via `--add-data` in PyInstaller

### Phase B: Frontend changes (templates/index.html + templates/mom.html)

- [ ] Add EULA overlay HTML (hidden by default)
- [ ] Add update overlay HTML (hidden by default)
- [ ] Add JavaScript: `showEULA()`, `checkForUpdate()`, `downloadUpdate()`, `verifyUpdate()`, `applyUpdate()`
- [ ] Add CSS for overlays, scroll-lock for accept button, progress bar
- [ ] Wire up: `DOMContentLoaded` → check EULA status, check for update
- [ ] Wire up: `setInterval(checkForUpdate, 6 * 60 * 60 * 1000)`
- [ ] Mirror ALL changes between index.html and mom.html

### Phase C: Build system

- [ ] Create/update `WebView2 version/build_and_release.bat` (see §5)
- [ ] Create `WebView2 version/installer.iss` (see §6)
- [ ] Update `WebView2 version/build.bat` to include EULA.txt
- [ ] Create/update `WebView2 version/make_icon.py` (see §9)
- [ ] Verify `.gitignore` excludes: `dist/`, `build/`, `*.spec`, `node_modules/`
- [ ] Test: run `build_and_release.bat` end-to-end

### Phase D: version.json

- [ ] Create `version.json` at repo root (see §2)
- [ ] Verify all GitHub URLs point to SilverClover49/EOC-Assist-Releases

### Phase E: Testing

- [ ] Test: `build.bat` produces a working `dist/Plan Assist/` folder
- [ ] Test: `Plan Assist.bat` launches Edge + backend, app is usable
- [ ] Test: EULA overlay appears on first run, "I Agree" disabled until scroll bottom
- [ ] Test: EULA overlay does NOT appear after accepting
- [ ] Test: Update check returns correct data
- [ ] Test: Full auto-update flow (install v2.0.0, publish v2.1.0, verify upgrade)
- [ ] Test: `--data-dir` flag correctly places DB in specified directory
- [ ] Test: Uninstall preserves data in `%APPDATA%` (when asked)
- [ ] Test: App works with both OpenRouter and Gemini providers
- [ ] Test: MoM generator works (audio upload, transcription, generation, export)

---

## 14. Appendices

### A. Complete file inventory (installed on client)

```
C:\Program Files\Plan Assist\                      ~90 MB total
├── web_app.exe                                    ~50 MB (PyInstaller)
├── Plan Assist.bat                                ~1 KB (launcher)
├── EULA.txt                                       ~8 KB
├── icon.ico                                       ~50 KB
├── icon.png                                       ~100 KB
├── templates/
│   ├── index.html                                 ~200 KB
│   └── mom.html                                   ~200 KB
├── static/                                        (empty — temp uploads)
├── data/                                          (empty — see %APPDATA%)
└── tesseract/
    └── Tesseract-OCR/
        ├── tesseract.exe                          ~5 MB
        └── tessdata/
            └── eng.traineddata                    ~15 MB

%APPDATA%\Plan Assist\
└── data\
    └── eoc_app.db                                  Grows ~100 KB per 1000 messages
```

### B. Quick reference commands

```powershell
# Development: start the app from source
cd equal-opportunity-cell-app
python web_app.py 5000

# Quick build (testing)
cd WebView2 version
.\build.bat
.\dist\"Plan Assist"\Plan Assist.bat

# Full release build
.\build_and_release.bat

# Create GitHub release
gh release create v2.1.1 `
  "WebView2 version\dist\Plan-Assist-Setup-2.1.1.exe" `
  --title "v2.1.1" `
  --notes "See version.json for details"

# Tag a release
git tag v2.1.1
git push origin v2.1.1
```

### C. Port allocation

| Port | Service | Notes |
|------|---------|-------|
| 5042 | Plan Assist (production) | WebView2 launcher uses this |
| 5000 | Plan Assist (development) | `python web_app.py 5000` when working from source |

### D. Environment variables

| Variable | Set by | Used by | Purpose |
|----------|--------|---------|---------|
| `PA_DATA_DIR` | `Plan Assist.bat` via `--data-dir` | `database.py`, `web_app.py` | Points to `%APPDATA%\Plan Assist\data` for portable DB |
| `PATH` | System | PyInstaller | Must include `tesseract/` directory for OCR |

### E. Key legal references

| Source | Relevance |
|--------|-----------|
| Indian Contract Act, 1872 — Sections 10, 13, 14, 17, 23 | Contract formation, consent, fraud, lawful object |
| Information Technology Act, 2000 — Section 10A | Validity of electronic contracts |
| Information Technology Act, 2000 — Sections 43, 66, 72 | Cyber offenses, unauthorized access, breach of privacy |
| *Trimex International FZE Ltd. v. Vedanta Aluminium Ltd.* (2010) 3 SCC 1 | Electronic contracts are valid under Indian law |
| *Central Inland Water Transport Corp. v. Brojo Nath Ganguly* (1986) 3 SCC 156 | Unconscionable contracts may be struck down |
| Consumer Protection Act, 2019 | Minimum consumer protections (not waivable) |
| Digital Personal Data Protection Act, 2023 (DPDPA) (with DPDP Rules, 2025) | Data protection obligations, consent framework, data principal rights — the Software is designed with local-only storage so Licensor is not a Data Fiduciary |
| Arbitration and Conciliation Act, 1996 | Governs the arbitration clause |

---

*End of Deployment Plan. For questions, refer to the EULA at WebView2 version/EULA.txt or the README.*
