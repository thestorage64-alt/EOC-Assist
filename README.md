# EOC Assistant

**Equal Opportunity Cell Management System — HKBK College of Engineering**

A full-stack web application for managing UGC/AICTE circulars with AI-powered analysis, department assignment, and action planning. Built for the Head of the Equal Opportunity Cell to streamline circular processing across 14 specialized cells.

---

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Tech Stack](#tech-stack)
- [Database Schema](#database-schema)
- [API Reference](#api-reference)
- [Project Structure](#project-structure)
- [Setup & Installation](#setup--installation)
- [Usage Guide](#usage-guide)
- [Features](#features)
- [Browser Support](#browser-support)
- [License](#license)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    Browser (Chrome)                      │
│               Single-Page Application                    │
│          HTML + CSS + JavaScript (Material You)          │
└─────────────────────────┬───────────────────────────────┘
                          │ HTTP / SSE
                          ▼
┌─────────────────────────────────────────────────────────┐
│                  FastAPI Web Server                      │
│              Python 3.14 + Uvicorn                       │
│          127.0.0.1:5000 (local-only)                    │
├─────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────────┐  ┌──────────────────┐   │
│  │ REST API  │  │ SSE Stream   │  │ File Upload API  │   │
│  │ (JSON)    │  │ (Real-time)  │  │ (multipart)      │   │
│  └─────┬─────┘  └──────┬───────┘  └────────┬─────────┘   │
│        │               │                    │             │
│        ▼               ▼                    ▼             │
│  ┌────────────────────────────────────────────────────┐   │
│  │                  Chat Service                       │   │
│  │  ┌──────────┐  ┌──────────┐  ┌────────────────┐    │   │
│  │  │ AI Agent  │  │ Circular │  │ MOM Generator │    │   │
│  │  │ Manager   │  │Processor │  │ Generator      │    │   │
│  │  └─────┬─────┘  └────┬────┘  └────────┬───────┘    │   │
│  └────────┼──────────────┼────────────────┼────────────┘   │
│           │              │                │                │
│           ▼              ▼                ▼                │
│  ┌────────────────────────────────────────────────────┐   │
│  │              AI Provider Manager                    │   │
│  │  OpenAI  │  Anthropic  │  DeepSeek  │  Gemini      │   │
│  └────────────────────────────────────────────────────┘   │
│                           │                                │
│                           ▼                                │
│  ┌────────────────────────────────────────────────────┐   │
│  │              SQLAlchemy ORM → SQLite                │   │
│  │           data/eoc_app.db (local file)              │   │
│  └────────────────────────────────────────────────────┘   │
│                           │                                │
│                           ▼                                │
│  ┌────────────────────────────────────────────────────┐   │
│  │              Tesseract OCR Engine                   │   │
│  │           tesseract/Tesseract-OCR/                  │   │
│  └────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Data Flow

```
1. User uploads circular (image/PDF)
       │
       ▼
2. Tesseract OCR extracts text
       │
       ▼
3. AI Provider (DeepSeek/OpenAI/etc.) analyzes text
   - Identifies subject & requirements
   - Assigns to correct EOC cell from 14 options
   - Generates outcomes & action plans
       │
       ▼
4. Results saved to SQLite database
   - Chat created with circular context
   - Messages stored with role (user/assistant/system)
   - Mind map nodes generated
   - Work plan created
       │
       ▼
5. Frontend receives SSE stream (real-time tokens)
   - Response appears word-by-word
   - Mind map updated
   - Chat sidebar refreshed
```

---

## Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Backend Framework** | FastAPI (Python 3.14) | Async REST API + SSE streaming |
| **Server** | Uvicorn | ASGI server for FastAPI |
| **Database** | SQLite 3 | Local file-based persistence |
| **ORM** | SQLAlchemy 2.0 | Database models & queries |
| **AI Integration** | requests (HTTP) | OpenAI/DeepSeek/Anthropic/Gemini APIs |
| **OCR** | Tesseract 5.4 | Optical character recognition for circulars |
| **Image Processing** | Pillow | Image pre-processing for OCR |
| **Frontend** | Vanilla HTML/CSS/JS | Single-page application |
| **UI Framework** | Material Design 3 (Google) | Design system & components |
| **Icons** | Material Symbols | Icon set |
| **Streaming** | Server-Sent Events | Real-time token display |
| **Voice** | Web Speech API | Browser-native voice input |

### AI Providers Supported

| Provider | API Format | Default Model |
|---|---|---|
| **OpenAI** | OpenAI-compatible | `gpt-4` |
| **Anthropic** | Anthropic Messages API | `claude-3-5-sonnet-20241022` |
| **DeepSeek** | OpenAI-compatible | `deepseek-v4-flash` |
| **Google Gemini** | Gemini API | `gemini-2.0-flash` |
| **Custom** | OpenAI-compatible | User-defined |

---

## Database Schema

```
┌─────────────────────────────────────────────────────────┐
│                        chats                             │
├─────────────────────────────────────────────────────────┤
│  id              INTEGER  PRIMARY KEY AUTOINCREMENT     │
│  title           TEXT     DEFAULT 'New Circular'         │
│  created_at      DATETIME DEFAULT CURRENT_TIMESTAMP      │
│  updated_at      DATETIME ON UPDATE CURRENT_TIMESTAMP    │
│  circular_path   TEXT     NULLABLE                       │
│  circular_text   TEXT     NULLABLE                       │
│  circular_summary TEXT   NULLABLE                        │
│  assigned_department TEXT NULLABLE                       │
│  objective       TEXT     NULLABLE                       │
│  status          TEXT     DEFAULT 'active'               │
│  is_favorite     BOOLEAN  DEFAULT FALSE                  │
├─────────────────────────────────────────────────────────┤
│  Relationships: has_many messages, mind_map_nodes,      │
│                 work_plans                               │
└───────────────────────┬─────────────────────────────────┘
                        │ 1
                        │
          ┌─────────────┼─────────────┐
          │             │             │
          ▼             ▼             ▼
┌──────────────┐ ┌──────────┐ ┌──────────────┐
│   messages    │ │mind_nodes│ │  work_plans   │
├──────────────┤ ├──────────┤ ├──────────────┤
│ id (PK)      │ │ id (PK)  │ │ id (PK)      │
│ chat_id (FK) │ │chat(FK)  │ │ chat_id (FK) │
│ role (text)  │ │parent(FK)│ │ title         │
│ content      │ │content   │ │ department    │
│ created_at   │ │node_type │ │ priority      │
│ metadata_json│ │ pos_x/y  │ │ status        │
└──────────────┘ │ color    │ │ created_at    │
                 │created_at│ └──────────────┘
                 └──────────┘

┌──────────────────────┐  ┌──────────────────────────┐
│      api_keys         │  │      app_settings         │
├──────────────────────┤  ├──────────────────────────┤
│ id (PK)              │  │ id (PK)                  │
│ provider (text)      │  │ key (UNIQUE)             │
│ key_value (text)     │  │ value (text)             │
│ base_url (text)      │  │ updated_at               │
│ model (text)         │  └──────────────────────────┘
│ is_active (boolean)  │
│ created_at           │
└──────────────────────┘
```

### Entity Relationships

- **Chat** → **Message**: One-to-many. Cascade delete. Messages ordered by `created_at`.
- **Chat** → **MindMapNode**: One-to-many. Cascade delete. Self-referential (parent_id).
- **Chat** → **WorkPlan**: One-to-many. Cascade delete via FK.

### 14 EOC Cells

| Cell | Purpose |
|---|---|
| SC/ST Cell | Policies for disadvantaged groups, scholarships, remedial coaching |
| OBC Cell | OBC reservation policies, scholarships, career guidance |
| Women's Cell | Gender equality, women empowerment, health & safety |
| Minority Cell | Support for minority communities, scholarships |
| Differently Abled Cell | Accessibility, PwD support, sensitization |
| International Students Cell | Foreign student support, visa assistance |
| Counselling and Mentoring Cell | Psychological support, academic mentoring |
| Gender Sensitization Cell | Gender awareness, anti-discrimination |
| Prevention of Sexual Harassment Cell (POSH) | POSH Act compliance, complaint handling |
| National Service Scheme (NSS) | Community service, blood donation, camps |
| Human Studies Cell | Ethics, human values, societal impact |
| Population Studies Cell | Demography, population awareness |
| Remedial Coaching Cell | Extra academic support, tutoring |
| Women's Study Cell | Research on women's issues, gender dynamics |

---

## API Reference

All endpoints return JSON. Base URL: `http://127.0.0.1:5000`

### Chats

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/chats` | List all chats (favorites first, then by updated) |
| `POST` | `/api/chats` | Create new chat |
| `GET` | `/api/chats/{id}` | Get chat details |
| `PUT` | `/api/chats/{id}` | Rename chat |
| `DELETE` | `/api/chats/{id}` | Delete chat and all associated data |
| `POST` | `/api/chats/{id}/favorite` | Toggle favorite status |

### Messages

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/chats/{id}/messages` | Get all messages for a chat |
| `POST` | `/api/chats/{id}/send` | Send message and stream AI response (SSE) |

**SSE Event Types:**

| Event | Data | Description |
|---|---|---|
| `think` | `{"t":"think"}` | AI is processing |
| `tok` | `{"t":"tok","c":"word"}` | Token streaming (word-by-word) |
| `resp` | `{"t":"resp","c":"..."}` | Full response (fallback) |
| `done` | `{"t":"done"}` | Streaming complete |
| `approve` | `{"t":"approve","desc":"..."}` | Agent action needs approval |
| `mmap` | `{"t":"mmap","nodes":[...]}` | Mind map update |
| `err` | `{"t":"err","c":"..."}` | Error occurred |

### Circulars & Files

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/chats/{id}/circular` | Upload circular (image/PDF) for full analysis |
| `POST` | `/api/chats/{id}/upload` | Upload any file type (extract text) |

### Settings

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/settings/keys` | List saved API keys |
| `POST` | `/api/settings/keys` | Save API key |
| `DELETE` | `/api/settings/keys/{id}` | Delete API key |
| `GET` | `/api/config` | Check if configured |

### Mind Map

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/chats/{id}/mindmap` | Get mind map nodes for a chat |

### Approval

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/approve` | Approve or reject agent action |

---

## Project Structure

```
EOC Assistant/
│
├── web_app.py                 # FastAPI server (entry point)
├── requirements.txt           # Python dependencies
├── run_web.bat                # Start server (Windows)
├── stop_web.bat               # Stop server (Windows)
├── README.md                  # This file
│
├── app/                       # Backend application
│   ├── __init__.py
│   ├── eoc_cells.md           # 14 EOC cell definitions
│   │
│   ├── database/              # Data layer
│   │   ├── database.py        # SQLite connection & session
│   │   ├── models.py          # ORM models (Chat, Message, etc.)
│   │   └── repository.py     # CRUD operations
│   │
│   ├── ai/                    # AI integration
│   │   ├── provider_manager.py # Multi-provider API handler
│   │   ├── agents.py          # Agentic controller (approval)
│   │   └── prompts.py         # System prompts for AI
│   │
│   ├── services/              # Business logic
│   │   ├── chat_service.py    # Chat orchestration
│   │   ├── circular_processor.py # Circular analysis pipeline
│   │   └── ocr_service.py     # Text extraction from images
│   │
│   └── utils/
│       └── helpers.py         # Path utilities
│
├── templates/
│   └── index.html             # Single-page frontend (Material You)
│
├── static/                    # Static assets (temp uploads)
│
├── data/
│   └── eoc_app.db             # SQLite database (persists)
│
├── tesseract/                 # Bundled Tesseract OCR engine
│   └── Tesseract-OCR/
│       ├── tesseract.exe
│       └── tessdata/eng.traineddata
│
└── .venv/                     # Python virtual environment
```

---

## Setup & Installation

### Prerequisites

- **Windows 10/11** (tested)
- **Python 3.10+** (3.14 recommended)
- **Chrome browser** (recommended for best experience)

### Quick Start (Windows)

```powershell
# Clone or download the project
cd EOC-Assistant

# Run the launcher — auto-installs everything
run_web.bat

# Open in browser
# → http://127.0.0.1:5000
```

### Manual Setup

```powershell
# Create virtual environment
python -m venv .venv

# Activate it
.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Start the server
python web_app.py 5000

# Open in browser
start http://127.0.0.1:5000
```

### First-Time Configuration

1. Open the app in Chrome
2. Click the **Settings** gear icon (top-right)
3. Add your AI provider API key:
   - Select **DeepSeek** (or your provider)
   - Paste your API key
   - Click **Save Key**
4. Create a new chat with **+ New Chat**
5. Upload a circular with **Upload Circular** or start typing

---

## Usage Guide

### Chat Management

| Action | How |
|---|---|
| **New chat** | Click **+ New Chat** in sidebar |
| **Select chat** | Click any chat in the sidebar |
| **Rename chat** | Hover → click ✏️ icon → type → Enter |
| **Favorite chat** | Hover → click ★ icon |
| **Delete chat** | Hover → click 🗑 icon → confirm |
| **Search chats** | Type in search box above chat list |

### Sending Messages

| Action | How |
|---|---|
| **Send text** | Type message → press **Enter** or click **Send** |
| **Multi-line** | **Shift+Enter** for new line, **Enter** to send |
| **Ctrl+Enter** | Also sends message |
| **Voice input** | Click 🎤 mic button → speak → text appears |

### Circular Analysis

| Step | Action |
|---|---|
| 1 | Click **Upload Circular** in top bar |
| 2 | Select an image (PNG/JPG) or PDF file |
| 3 | OCR extracts text automatically |
| 4 | AI analyzes and assigns to an EOC cell |
| 5 | Outcomes and action plan generated |
| 6 | Mind map nodes created for visualization |

### File Upload

| Step | Action |
|---|---|
| 1 | Click 📎 paperclip button next to chat input |
| 2 | Select any file (images, PDFs, .txt, .md, etc.) |
| 3 | Text extracted and added as system context |
| 4 | AI references it in subsequent responses |

### Settings

| Setting | Location |
|---|---|
| **API Keys** | Settings → API Keys tab |
| **Default Provider** | Settings → Preferences tab |
| **Font Size** | Settings → Font Size slider |
| **Dark Mode** | Top bar 🌙 icon |
| **Focus Mode** | Top bar 👁 icon (hides sidebar) |
| **Mind Map** | Top bar 🌳 icon (toggle) |

---

## Features

### Core

- **Circular OCR** — Upload scanned circulars; Tesseract extracts text
- **AI Comprehension** — Multiple AI providers understand circular context
- **EOC Cell Assignment** — Automatic routing to 1 of 14 specialized cells
- **Outcome Generation** — Actionable plans, timelines, best practices
- **File Upload** — Any file type: images, PDFs, markdown, text

### AI & Chat

- **Multi-Provider** — Bring your own API key (OpenAI, DeepSeek, Claude, Gemini)
- **Token Streaming** — Responses appear word-by-word in real-time
- **Chat History** — All conversations persisted in SQLite
- **Auto-Title** — Chat titles generated from first message
- **Agentic Control** — AI asks for approval before executing system actions
- **Mind Map** — Visual node graph of analysis decisions

### User Experience

- **Material You** — Google Material Design 3 UI with purple theme
- **Dark Mode** — Toggle with persistence (localStorage)
- **Font Size Slider** — Adjustable text size (12px–22px)
- **Voice Input** — Browser-native speech recognition
- **Search** — Real-time chat filtering
- **Print/Export** — Clean print layout for record-keeping
- **Focus Mode** — Distraction-free full-screen chat

### Data Management

- **Chat Management** — Create, rename, favorite, delete chats
- **Local Database** — All data persists in SQLite file
- **Portable** — No cloud dependency; runs entirely offline (except AI API calls)

---

## Browser Support

| Browser | Status | Notes |
|---|---|---|
| **Google Chrome** | ✅ Fully supported | Recommended; best voice support |
| **Microsoft Edge** | ✅ Fully supported | Chromium-based |
| **Mozilla Firefox** | ⚠️ Supported | Voice input requires Chrome |
| **Safari** | ⚠️ Limited | Not tested extensively |

---

## Performance

- **RAM usage**: ~30–50 MB (Python server) + ~50–100 MB (Chrome tab)
- **Database size**: Grows with chat history; ~100KB per 1000 messages
- **Response time**: Dependent on AI provider API speed

---

## License

Internal use — HKBK College of Engineering, Equal Opportunity Cell.

---

*Built with Python, FastAPI, SQLite, and Google Material Design 3.*
