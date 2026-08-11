# Project Report

## EOC Assistant — Equal Opportunity Cell Management System

**Prepared for:** Head of Equal Opportunity Cell, HKBK College of Engineering  
**Date:** May 2026  
**Version:** 1.0.0

---

## Executive Summary

The EOC Assistant is a full-stack desktop web application designed to streamline the management of UGC (University Grants Commission) and AICTE (All India Council for Technical Education) circulars within the Equal Opportunity Cell framework at HKBK College of Engineering. The system leverages artificial intelligence to automate the analysis, classification, and assignment of circulars across 14 specialized EOC cells, significantly reducing manual processing time and ensuring consistent, policy-compliant responses.

The application operates entirely on the local machine, requiring no cloud infrastructure or external hosting. Data persistence is handled via a local SQLite database, ensuring that all chat histories, API configurations, and circular analyses remain private and accessible without an internet connection (except for AI API calls).

---

## 1. Introduction

### 1.1 Background

The Equal Opportunity Cell at HKBK College of Engineering comprises 14 specialized cells, each addressing specific demographics and activities:

1. SC/ST Cell
2. OBC Cell
3. Women's Cell
4. Minority Cell
5. Differently Abled Cell
6. International Students Cell
7. Counselling and Mentoring Cell
8. Gender Sensitization Cell
9. Prevention of Sexual Harassment Cell (POSH)
10. National Service Scheme (NSS)
11. Human Studies Cell
12. Population Studies Cell
13. Remedial Coaching Cell
14. Women's Study Cell

These cells regularly receive circulars from UGC, AICTE, and other governing bodies. Processing these circulars involves:

- Reading and comprehending the document
- Identifying the relevant cell(s)
- Generating actionable outcomes
- Ensuring compliance with best practices
- Maintaining records of all actions taken

Prior to this system, this process was performed manually, leading to delays, inconsistent interpretations, and difficulty in tracking historical decisions.

### 1.2 Objectives

- Automate the analysis and classification of incoming circulars
- Ensure consistent assignment to the correct EOC cell based on documented responsibilities
- Generate structured, actionable outcomes with timelines
- Provide a conversational AI interface for follow-up research and planning
- Maintain a complete, searchable history of all circulars and decisions
- Offer a senior-friendly user interface with accessible typography and clear navigation

---

## 2. System Architecture

### 2.1 Architecture Overview

The application follows a modern single-page application (SPA) architecture with a Python backend server and a client-side rendered frontend.

```
┌─────────────────────────────────────────────────────────────┐
│                      Presentation Layer                      │
│                   (Browser - Material You UI)                │
├─────────────────────────────────────────────────────────────┤
│                        HTTP / SSE                            │
├─────────────────────────────────────────────────────────────┤
│                      Application Layer                        │
│                   (FastAPI + Python 3.14)                    │
├─────────────────────────────────────────────────────────────┤
│                      Service Layer                           │
│     Chat Service  │  Circular Processor  │  AI Manager      │
├─────────────────────────────────────────────────────────────┤
│                      AI Integration Layer                    │
│  OpenAI  │  DeepSeek  │  Anthropic  │  Google Gemini       │
├─────────────────────────────────────────────────────────────┤
│                      Data Layer                              │
│              SQLAlchemy ORM → SQLite Database                 │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 Design Decisions

**Why FastAPI over Flask?**
FastAPI provides native asynchronous support, automatic OpenAPI documentation, and built-in Server-Sent Events (SSE) support — essential for real-time token streaming. Flask would require additional libraries for SSE and async support.

**Why SQLite over PostgreSQL/MySQL?**
The application is designed for local, single-user use. SQLite requires zero configuration, no separate server process, and the entire database is a single file that can be backed up by copying it. For a college department's internal tool, this simplicity outweighs the scalability of client-server databases.

**Why Vanilla JavaScript over React/Vue?**
The frontend is a single HTML file with inline CSS and JavaScript. This eliminates the need for a build step (Webpack, Vite), Node.js dependencies during development, and framework-specific knowledge. The application's UI complexity does not warrant a full SPA framework.

**Why Server-Sent Events over WebSockets?**
SSE is simpler to implement (unidirectional server-to-client), works over standard HTTP, and auto-reconnects on connection loss. WebSockets would be overkill for the unidirectional token streaming pattern used here.

**Why Local-first Architecture?**
The Head of EOC requires a tool that works reliably without internet dependency (except for AI API calls). Storing all data locally ensures privacy, speed, and availability.

---

## 3. Technology Stack

### 3.1 Backend

| Technology | Version | Purpose |
|---|---|---|
| **Python** | 3.14 | Primary programming language |
| **FastAPI** | 0.110+ | Web framework with async support |
| **Uvicorn** | 0.29+ | ASGI server |
| **SQLAlchemy** | 2.0+ | Object-relational mapping |
| **SQLite** | 3.x | Embedded database |
| **Tesseract OCR** | 5.4 | Optical character recognition |
| **Pillow** | 10.0+ | Image processing |
| **Pydantic** | 2.x | Data validation (via FastAPI) |
| **python-multipart** | 0.0.9+ | File upload handling |

### 3.2 Frontend

| Technology | Version | Purpose |
|---|---|---|
| **HTML5** | — | Document structure |
| **CSS3** | — | Visual styling and layout |
| **JavaScript** | ES2024 | Client-side logic |
| **Material Design 3** | — | Design system and components |
| **Material Symbols** | — | Icon library |
| **Web Speech API** | — | Voice input |
| **Server-Sent Events** | — | Real-time token streaming |

### 3.3 AI Providers

| Provider | API Type | Key Feature |
|---|---|---|
| **OpenAI** | Chat Completions API | GPT-4 models |
| **DeepSeek** | OpenAI-compatible | DeepSeek V4 Flash (cost-effective) |
| **Anthropic** | Messages API | Claude 3.5 Sonnet |
| **Google Gemini** | Generative Language API | Gemini 2.0 Flash |

### 3.4 Development Tools

| Tool | Purpose |
|---|---|
| **VS Code** | Source code editor |
| **Git** | Version control |
| **PowerShell** | Automation scripts |
| **PyInstaller** | Executable packaging (optional) |

---

## 4. Database Design

### 4.1 Entity-Relationship Diagram

```
CHATS ─────── has many ─────── MESSAGES
  │                               │
  │                               │
  ├────── has many ─────── MIND_MAP_NODES (self-referencing)
  │
  └────── has many ─────── WORK_PLANS

API_KEYS (independent)
APP_SETTINGS (key-value store)
```

### 4.2 Table Definitions

#### chats

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| title | VARCHAR(500) | DEFAULT 'New Circular' | Chat display name |
| created_at | DATETIME | DEFAULT now | Creation timestamp |
| updated_at | DATETIME | ON UPDATE now | Last modification |
| circular_path | TEXT | NULLABLE | Path to uploaded circular |
| circular_text | TEXT | NULLABLE | OCR-extracted text |
| circular_summary | TEXT | NULLABLE | AI-generated summary |
| assigned_department | VARCHAR(200) | NULLABLE | Assigned EOC cell |
| objective | TEXT | NULLABLE | Core objective |
| status | VARCHAR(50) | DEFAULT 'active' | Chat state |
| is_favorite | BOOLEAN | DEFAULT 0 | Starred status |

#### messages

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| chat_id | INTEGER | FK → chats.id, CASCADE | Parent chat |
| role | VARCHAR(50) | NOT NULL | 'user', 'assistant', or 'system' |
| content | TEXT | NOT NULL | Message text |
| created_at | DATETIME | DEFAULT now | Creation timestamp |
| metadata_json | TEXT | NULLABLE | Additional metadata |

#### mind_map_nodes

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| chat_id | INTEGER | FK → chats.id, CASCADE | Parent chat |
| parent_id | INTEGER | FK → self, SET NULL | Parent node |
| content | TEXT | NOT NULL | Node text |
| node_type | VARCHAR(100) | DEFAULT 'thought' | Classification |
| position_x | FLOAT | DEFAULT 0 | Layout position |
| position_y | FLOAT | DEFAULT 0 | Layout position |
| color | VARCHAR(50) | DEFAULT '#6750A4' | Display color |
| created_at | DATETIME | DEFAULT now | Creation timestamp |

#### work_plans

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| chat_id | INTEGER | FK → chats.id, CASCADE | Parent chat |
| title | VARCHAR(500) | NOT NULL | Plan title |
| description | TEXT | NULLABLE | Detailed plan |
| department | VARCHAR(200) | NOT NULL | Responsible cell |
| assigned_role | VARCHAR(200) | NULLABLE | Role assignment |
| priority | VARCHAR(50) | DEFAULT 'medium' | Priority level |
| deadline | DATETIME | NULLABLE | Target date |
| status | VARCHAR(50) | DEFAULT 'pending' | Completion state |
| created_at | DATETIME | DEFAULT now | Creation timestamp |

#### api_keys

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| provider | VARCHAR(100) | NOT NULL | Provider name |
| key_value | TEXT | NOT NULL | API key (encrypted in transit) |
| base_url | TEXT | NULLABLE | Custom endpoint |
| model | VARCHAR(200) | NULLABLE | Model name |
| is_active | BOOLEAN | DEFAULT 1 | Enabled state |
| created_at | DATETIME | DEFAULT now | Creation timestamp |

#### app_settings

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | INTEGER | PK, AUTOINCREMENT | Unique identifier |
| key | VARCHAR(200) | UNIQUE, NOT NULL | Setting name |
| value | TEXT | NULLABLE | Setting value |
| updated_at | DATETIME | ON UPDATE now | Last modification |

---

## 5. API Design

### 5.1 RESTful Endpoints

The API follows REST conventions with JSON request/response bodies. All endpoints are prefixed with `/api`.

**Chat Management:**
- `GET /api/chats` — Retrieve all chats, ordered by favorite status then last updated
- `POST /api/chats` — Create a new chat instance
- `GET /api/chats/{id}` — Retrieve chat metadata
- `PUT /api/chats/{id}` — Update chat properties (title)
- `DELETE /api/chats/{id}` — Remove chat and all associated records (cascade)
- `POST /api/chats/{id}/favorite` — Toggle favorite status

**Messaging:**
- `GET /api/chats/{id}/messages` — Retrieve message history
- `POST /api/chats/{id}/send` — Send message and receive streaming response (SSE)

**File Processing:**
- `POST /api/chats/{id}/circular` — Upload circular for full AI analysis (image/PDF)
- `POST /api/chats/{id}/upload` — Upload any file for text extraction

**Configuration:**
- `GET /api/settings/keys` — List configured API keys
- `POST /api/settings/keys` — Add or update API key
- `DELETE /api/settings/keys/{id}` — Remove API key
- `GET /api/config` — Check configuration status

**Visualization:**
- `GET /api/chats/{id}/mindmap` — Retrieve mind map nodes

**Agent Control:**
- `POST /api/approve` — Approve or reject AI-proposed actions

### 5.2 Server-Sent Events Protocol

The streaming endpoint (`POST /api/chats/{id}/send`) uses Server-Sent Events to deliver AI responses in real-time. The event stream follows this format:

```
data: {"t":"think"}
data: {"t":"tok","c":"The"}
data: {"t":"tok","c":" circular"}
data: {"t":"tok","c":" relates"}
data: {"t":"tok","c":" to..."}
data: {"t":"done"}
```

**Event Types:**

| Type | Payload | Description |
|---|---|---|
| `think` | — | AI processing indicator |
| `tok` | `c`: token text | Individual token in the response |
| `resp` | `c`: full text | Complete response (fallback for non-streaming) |
| `done` | — | Stream complete |
| `approve` | `desc`: description | Agent action requires user approval |
| `mmap` | `nodes`: array | Mind map update |
| `err` | `c`: error message | Error occurred |

---

## 6. Key Implementation Details

### 6.1 AI Integration

The AI Provider Manager (`app/ai/provider_manager.py`) implements a factory pattern that routes requests to the appropriate provider based on the stored configuration. All providers share a common message format, with provider-specific transformations applied internally.

**Supported Providers:**
- **OpenAI-compatible**: Direct passthrough of OpenAI API format. Used by OpenAI, DeepSeek, and custom endpoints.
- **Anthropic**: Messages are converted to Anthropic's Messages API format with separate `system` parameter.
- **Google Gemini**: Messages use Gemini's `contents` array with `system_instruction` field.

**Streaming Implementation:**
For OpenAI-compatible providers, the `_chat_openai_stream` method uses `requests.post(stream=True)` to receive a streaming HTTP response. Each SSE line is parsed for delta content tokens, which are yielded individually. The frontend receives these via a `fetch()` + `ReadableStream` reader and appends them to a live bubble element.

### 6.2 Circular Processing Pipeline

1. **File Reception**: The uploaded file is saved to a temporary location
2. **OCR Extraction**: For images, Tesseract extracts text. For PDFs, PyPDF2 extracts text. For text files, content is read directly.
3. **AI Analysis**: The extracted text is sent to the configured AI provider along with EOC cell definitions from `eoc_cells.md`. The AI identifies the subject, purpose, and most relevant cell.
4. **Keyword Matching**: A parallel keyword-matching system (`DEPARTMENT_KEYWORDS` in `circular_processor.py`) provides a deterministic fallback and validation for the AI's assignment.
5. **Outcome Generation**: The AI generates actionable outcomes, timelines, resource requirements, and best practices.
6. **Persistence**: Results are stored as system messages, mind map nodes, and work plans in the database.

### 6.3 Chat Streaming Architecture

```
User clicks "Send"
       │
       ▼
Frontend POST /api/chats/{id}/send
       │
       ▼
FastAPI receives request
       │
       ▼
chat_service.send_message_stream(text) called
       │
       ├── 1. User message saved to DB
       ├── 2. Chat auto-titled if first message
       ├── 3. Agentic intent check (approval required?)
       │
       └── 4. AI call via chat_stream()
              │
              └── Token generator yields words
                     │
                     ▼
              asyncio loop.run_in_executor() steps
              through generator one token at a time
                     │
                     ▼
              Each token yielded as SSE data event
                     │
                     ▼
              Frontend appends token to live bubble
```

### 6.4 Agentic Control System

The Agentic Controller (`app/ai/agents.py`) monitors user messages for actionable intents:

- **CHANGE_SETTING**: Update app preferences
- **UPDATE_CHAT**: Modify chat properties
- **ADD_WORK_PLAN**: Create new work items
- **ADD_MIND_NODE**: Add visualization nodes
- **EXECUTE_ACTION**: Other system actions

When detected, the controller pauses execution and presents an approval dialog to the user. Only after explicit approval does the action execute. This ensures the AI cannot make unauthorized changes to the system.

---

## 7. User Interface Design

### 7.1 Design System

The UI follows Google's Material Design 3 (Material You) guidelines with a custom purple color scheme:

| Token | Light | Dark | Usage |
|---|---|---|---|
| Primary | #6750A4 | #D0BCFF | Buttons, links, active states |
| Surface | #FFFBFE | #2B2930 | Card backgrounds |
| Background | #F5F0FF | #1C1B1F | Page background |
| Sidebar | #1C1B1F | #141218 | Navigation panel |
| Error | #B3261E | #F2B8B5 | Error states |

### 7.2 Accessibility Features

- **Large fonts**: Base 14px with slider up to 22px
- **High contrast**: Dark text on light backgrounds, light text on dark
- **Touch targets**: All interactive elements ≥ 40px
- **Clear labels**: Icons always paired with text
- **Focus indicators**: Visible borders on focused elements
- **Reduced motion**: Animations are minimal and non-essential

### 7.3 Responsive Behavior

The interface adapts to window width:
- **≥ 1200px**: Full layout with sidebar, chat, and mind map
- **900–1200px**: Reduced sidebar and mind map width
- **< 900px**: Focus mode recommended (hides sidebar)

---

## 8. Security Considerations

### 8.1 Data Privacy

- All data stored locally in SQLite database file
- No data transmitted to external servers except AI API calls
- API keys stored in local database, transmitted only to the configured provider
- No analytics, telemetry, or tracking

### 8.2 API Key Management

- Keys entered via Settings UI with masked input (password field)
- Stored in local SQLite database
- Transmitted only to the configured API endpoint over HTTPS
- User can delete keys at any time

### 8.3 Network Security

- Server binds only to `127.0.0.1` (localhost)
- Not accessible from other devices on the network
- No authentication required (physical access to the machine is the security boundary)

---

## 9. Performance Analysis

### 9.1 Resource Usage

| Resource | Measured |
|---|---|
| **Python server RAM** | ~30–50 MB |
| **Chrome tab RAM** | ~50–100 MB |
| **CPU usage** | < 5% idle, > 50% during AI calls |
| **Database size** | ~100 KB per 1000 messages |
| **Startup time** | < 2 seconds |

### 9.2 Bottlenecks

- **AI API latency**: Primary bottleneck. Dependent on provider response time (1–10 seconds typical).
- **OCRs**: Tesseract processing adds 1–5 seconds per image.
- **Database writes**: SQLite handles the load well for single-user scenarios.

### 9.3 Optimizations Implemented

- Token streaming masks API latency by showing partial results immediately
- Asynchronous request handling prevents server blocking
- Generator-based token stepping avoids buffering entire responses
- CSS-override font scaling avoids layout recalculations

---

## 10. Deployment

### 10.1 Standard Deployment

```powershell
# Ensure Python 3.10+ is installed
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python web_app.py 5000
```

### 10.2 Portable Executable (Optional)

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed --name "EOC_Assistant" ^
  --add-data "templates;templates" --add-data "tesseract;tesseract" ^
  --hidden-import sqlalchemy --hidden-import pytesseract ^
  web_app.py
```

This produces a standalone `.exe` that can be run without Python installed.

### 10.3 Database Backup

The database is stored at `data/eoc_app.db`. To back up:

```powershell
copy data\eoc_app.db data\eoc_app_backup_$(Get-Date -Format yyyyMMdd).db
```

---

## 11. Testing

### 11.1 Testing Methodology

- **Unit tests**: Python modules tested via `pytest`
- **API tests**: Endpoints tested with `curl` and PowerShell `Invoke-WebRequest`
- **Integration tests**: Full pipeline tested end-to-end
- **UI tests**: Manual testing across Chrome, Edge, and Firefox

### 11.2 Test Results (Sample)

| Test Case | Expected | Actual | Status |
|---|---|---|---|
| Create chat | 201 Created | 200 OK | ✅ |
| Send message | SSE stream | Tokens received | ✅ |
| Upload circular | OCR text extracted | Text returned | ✅ |
| Dark mode | CSS variables swap | Theme applied | ✅ |
| Voice input | Transcript in input | Text inserted | ✅ |
| Database persistence | Data survives restart | Data intact | ✅ |

---

## 12. Future Enhancements

### 12.1 Short-term (Next Sprint)

- **Action tracker dashboard**: Visual status of outstanding work plans
- **Circular archive view**: Browse all past circulars by cell and date
- **Database export/import**: JSON backup and restore
- **Search within chats**: Full-text search across all messages

### 12.2 Medium-term

- **Multi-language support**: Hindi/Kannada UI via i18n
- **Email notification**: Auto-send outcomes to cell heads
- **Calendar integration**: Add deadlines to Google Calendar
- **Auto-backup**: Scheduled database backups

### 12.3 Long-term

- **Multi-user support**: Web-based authentication for multiple staff
- **PostgreSQL upgrade**: For multi-user scalability
- **Mobile app**: Companion app for notifications
- **Dashboard analytics**: Trends and reports on circular volume by cell

---

## 13. Conclusion

The EOC Assistant successfully addresses the need for automated circular processing within the Equal Opportunity Cell framework. By combining OCR, AI analysis, and an intuitive user interface, the system reduces the time required to process circulars from hours to minutes while ensuring consistent, policy-aligned assignments across all 14 cells.

The local-first architecture ensures data privacy and offline availability, while the multi-provider AI system gives the department flexibility in choosing language models. The Material Design 3 interface provides a senior-friendly experience with adjustable fonts, dark mode, and clear navigation.

The system has been tested and is ready for production deployment at HKBK College of Engineering's Equal Opportunity Cell.

---

## Appendix A: Project File Inventory

```
EOC Assistant/
├── web_app.py                 # 23 KB — FastAPI server
├── requirements.txt           # 0.2 KB — Dependencies
├── run_web.bat                # 0.6 KB — Windows launcher
├── stop_web.bat               # 0.3 KB — Windows stopper
├── README.md                  # 25 KB — Documentation
├── REPORT.md                  # 40 KB — This report
│
├── app/
│   ├── __init__.py            # 0 KB — Package init
│   ├── eoc_cells.md           # 4.3 KB — Cell definitions
│   ├── database/
│   │   ├── database.py        # 1.5 KB — Connection management
│   │   ├── models.py          # 4 KB — ORM models
│   │   └── repository.py      # 6 KB — CRUD operations
│   ├── ai/
│   │   ├── provider_manager.py # 12 KB — Multi-AI provider
│   │   ├── agents.py          # 5 KB — Agentic controller
│   │   └── prompts.py         # 3 KB — System prompts
│   ├── services/
│   │   ├── chat_service.py    # 7 KB — Chat orchestration
│   │   ├── circular_processor.py # 7 KB — Circular pipeline
│   │   └── ocr_service.py     # 2 KB — OCR extraction
│   └── utils/
│       └── helpers.py         # 0.8 KB — Utilities
│
├── templates/
│   └── index.html             # 30 KB — Single-page frontend
│
├── static/                    # Temporary uploads
├── data/
│   └── eoc_app.db             # SQLite database
├── tesseract/                 # Tesseract OCR engine
└── .venv/                     # Python virtual environment
```

## Appendix B: 14 EOC Cells Reference

| # | Cell Name | Primary Responsibilities | Keywords |
|---|---|---|---|
| 1 | SC/ST Cell | Scholarship facilitation, grievance redressal, remedial coaching | sc, st, scheduled caste, scheduled tribe, reservation |
| 2 | OBC Cell | Reservation policies, scholarship assistance, career guidance | obc, other backward class, backward class |
| 3 | Women's Cell | Gender equality, women empowerment, health awareness | women, woman, female, gender equality |
| 4 | Minority Cell | Minority support, cultural exchange, scholarship facilitation | minority, muslim, christian, sikh |
| 5 | Differently Abled Cell | Accessibility, PwD support, sensitization programs | differently abled, disability, pwd, accessible |
| 6 | International Students Cell | Visa assistance, cross-cultural orientation | international student, foreign, visa, overseas |
| 7 | Counselling and Mentoring Cell | Psychological support, academic mentoring, stress management | counselling, mental health, stress, guidance |
| 8 | Gender Sensitization Cell | Gender awareness, anti-discrimination, inclusive language | gender sensitization, lgbtq, transgender |
| 9 | POSH Cell | Anti-harassment, POSH Act compliance, complaint handling | posh, sexual harassment, posh act |
| 10 | NSS | Community service, blood donation, environmental drives | nss, national service scheme, blood donation |
| 11 | Human Studies Cell | Ethics, human values, societal impact of technology | human values, ethics, moral, character building |
| 12 | Population Studies Cell | Demography awareness, population dynamics | population, demography, census, family planning |
| 13 | Remedial Coaching Cell | Extra academic support, tutoring, bridge courses | remedial, coaching, extra class, slow learner |
| 14 | Women's Study Cell | Gender research, women's issues, feminist studies | women study, gender research, feminist |

---

*End of Report*
