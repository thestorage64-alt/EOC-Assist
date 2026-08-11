import sys, os

# Parse --data-dir BEFORE any DB imports so database.py picks up PA_DATA_DIR
for i, arg in enumerate(sys.argv):
    if arg == "--data-dir" and i + 1 < len(sys.argv):
        os.environ["PA_DATA_DIR"] = sys.argv[i + 1]
        break

import json, asyncio, uuid, time, shutil, hashlib, requests
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator
import uvicorn

from app.database.database import init_db, get_session
from app.database.models import Message
from app.services.chat_service import ChatService
from app.services.mom_service import MomService
from app.utils.docx_export import markdown_to_docx, mom_to_docx
from app.ai.provider_manager import (
    _get_provider, _get_key, _get_model,
    AVAILABLE_MODELS_OPENROUTER, AVAILABLE_MODELS_GEMINI
)

init_db()
session = get_session()
chat_service = ChatService(session)
repo = chat_service.repo
ai_provider = chat_service.ai
mom_service = MomService(repo, ai_provider)

# Increment launch counter on every startup
try:
    count = int(repo.get_setting("launch_count", "0")) + 1
    repo.set_setting("launch_count", str(count))
except Exception:
    pass


def cs():
    return chat_service


# ─── Lifecycle ──────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    session.close()


app = FastAPI(title="Plan Assist", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

templates_dir = Path(__file__).parent / "templates"
static_dir = Path(__file__).parent / "static"
_data_dir_override = os.environ.get("PA_DATA_DIR")
if _data_dir_override:
    mom_uploads_dir = Path(_data_dir_override) / "uploads"
else:
    mom_uploads_dir = Path(__file__).parent.parent / "MOM generator" / "uploads"

templates_dir.mkdir(exist_ok=True)
static_dir.mkdir(exist_ok=True)
mom_uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


# ─── Pydantic Models ────────────────────────────────────────────────

class SendBody(BaseModel):
    text: str

ALLOWED_STATUSES = {"draft", "finalized"}

class MomUpdateBody(BaseModel):
    title: str | None = None
    meeting_date: str | None = None
    venue: str | None = None
    chairperson: str | None = None
    attendees: str | None = None
    absentees: str | None = None
    agenda: str | None = None
    discussion_points: str | None = None
    key_decisions: str | None = None
    action_items: str | None = None
    next_meeting_date: str | None = None
    recorded_by: str | None = None
    notes: str | None = None
    raw_transcript: str | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v):
        if v is not None and v not in ALLOWED_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(ALLOWED_STATUSES)}")
        return v

class GenerateBody(BaseModel):
    transcript: str

    @field_validator("transcript")
    @classmethod
    def validate_transcript(cls, v):
        if len(v.strip()) < 10:
            raise ValueError("Transcript must be at least 10 characters")
        return v

class RegenerateBody(BaseModel):
    instructions: str = ""


# ─── Serve HTML ────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    html = (templates_dir / "index.html").read_text("utf-8")
    html = html.replace("</head>", '<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate"><meta http-equiv="Pragma" content="no-cache"><meta http-equiv="Expires" content="0"></head>')
    return html

@app.get("/mom", response_class=HTMLResponse)
async def mom_index():
    html = (templates_dir / "mom.html").read_text("utf-8")
    return html


# ─── App Version ────────────────────────────────────────────────────

VERSION = "2.1.0"

@app.get("/api/version")
async def get_version():
    return {
        "version": VERSION,
        "eula_accepted": repo.get_setting("eula_accepted", "false") == "true",
        "launch_count": int(repo.get_setting("launch_count", "0")),
    }

# ─── Favicon ────────────────────────────────────────────────────────

@app.get("/favicon.png")
async def favicon():
    candidates = [
        Path(__file__).parent / "WebView2 version" / "icon.png",
        Path(__file__).parent / "resources" / "icons" / "icon.png",
        Path(sys.executable).parent / "icon.png" if getattr(sys, 'frozen', False) else None,
    ]
    for c in candidates:
        if c and c.exists() and c.is_file():
            return FileResponse(str(c), media_type="image/png")
    raise HTTPException(status_code=404, detail="Favicon not found")

# ─── EULA ───────────────────────────────────────────────────────────

@app.get("/api/eula")
async def get_eula():
    eula_path = Path(__file__).parent / "EULA.txt"
    if not eula_path.exists():
        eula_path = Path(sys.executable).parent / "EULA.txt" if getattr(sys, 'frozen', False) else None
    if eula_path and eula_path.exists():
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

# ─── Auto-Update ───────────────────────────────────────────────────

VERSION_JSON_URL = "https://raw.githubusercontent.com/SilverClover49/EOC-Assist-Releases/main/version.json"

shutdown_requested = False

def _parse_version(v):
    return [int(x) for x in v.split(".")]

@app.post("/api/update/check")
async def check_update():
    try:
        resp = requests.get(VERSION_JSON_URL, timeout=10)
        resp.raise_for_status()
        remote = resp.json()
        local = _parse_version(VERSION)
        remote_v = _parse_version(remote["version"])
        min_v = _parse_version(remote.get("min_version", "0.0.0"))

        return {
            "update_available": remote_v > local,
            "forced": local < min_v,
            "current_version": VERSION,
            "remote_version": remote["version"],
            "download_url": remote.get("exe_url", remote.get("installer", "")),
            "sha256": remote.get("sha256", ""),
            "release_notes": remote.get("release_notes", ""),
            "release_date": remote.get("release_date", ""),
        }
    except Exception as e:
        return {"update_available": False, "error": str(e)}

@app.post("/api/update/download")
async def download_update(body: dict):
    url = body.get("url", "")
    if not url:
        raise HTTPException(400, "Download URL required")
    temp_dir = Path(os.environ.get("TEMP", os.environ.get("TMP", "/tmp"))) / "plan_assist_update"
    temp_dir.mkdir(parents=True, exist_ok=True)
    filename = url.rsplit("/", 1)[-1]
    dest = temp_dir / filename
    try:
        resp = requests.get(url, stream=True, timeout=300)
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return {"downloaded": True, "path": str(dest), "size": dest.stat().st_size}
    except Exception as e:
        raise HTTPException(502, f"Download failed: {e}")

@app.post("/api/update/verify")
async def verify_update(body: dict):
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
        return {"verified": actual == expected_hash, "actual_sha256": actual}
    except Exception as e:
        raise HTTPException(500, f"Verification failed: {e}")

@app.post("/api/update/apply")
async def apply_update(body: dict):
    exe_path = body.get("path", "")
    if not exe_path or not Path(exe_path).exists():
        raise HTTPException(400, "Update file not found")
    temp_dir = Path(exe_path).parent

    # Determine current exe location and bat path
    current_exe = Path(sys.executable).resolve()
    bat_path = current_exe.parent / "Plan Assist.bat"

    updater_content = f"""@echo off
title Plan Assist Updater
:wait
timeout /t 3 /nobreak >nul
tasklist /fi "IMAGENAME eq web_app.exe" 2>nul | find /i "web_app.exe" >nul
if not errorlevel 1 goto wait
copy /y "{exe_path}" "{current_exe}" >nul
if exist "{bat_path}" (
    start "" "{bat_path}"
) else (
    start "" "{current_exe}" 5042 127.0.0.1 warning
)
del "%~f0"
exit
"""
    updater_path = temp_dir / "updater.bat"
    updater_path.write_text(updater_content, encoding="ascii")
    return {"applied": True, "updater_path": str(updater_path)}

@app.post("/api/shutdown")
async def shutdown():
    global shutdown_requested
    shutdown_requested = True
    async def _shutdown():
        await asyncio.sleep(1)
        os._exit(0)
    asyncio.create_task(_shutdown())
    return {"shutdown": True}

# ─── Health ─────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "app": "Plan Assist",
        "version": VERSION,
        "uptime": time.time(),
        "ai_configured": True,
        "ai_provider": _get_active_provider_name(),
        "ai_model": _get_active_model(),
        "eoc_chat_count": len(cs().get_all_chats()),
        "mom_count": len(repo.get_all_moms()),
    }


def _get_active_provider_name():
    return _get_provider(repo).title()

def _get_active_model():
    p = _get_provider(repo)
    m = _get_model(p, repo)
    if not m:
        from app.ai.provider_manager import DEFAULT_MODEL, GEMINI_DEFAULT
        m = DEFAULT_MODEL if p == "openrouter" else GEMINI_DEFAULT
    return m

def _key_preview(provider):
    k = _get_key(provider, repo)
    if k and len(k) > 14:
        return k[:8] + "..." + k[-4:]
    return ""

# ═══════════════════════════════════════════════════════════════════
# EOC ASSISTANT ROUTES
# ═══════════════════════════════════════════════════════════════════

# ─── Search ─────────────────────────────────────────────────────────

@app.get("/api/search")
async def search(q: str = ""):
    if not q.strip():
        return []
    svc = cs()
    ql = q.lower()
    chats = svc.get_all_chats()
    matched = []
    needs_msg_check = []
    for c in chats:
        if (c.title and ql in c.title.lower()) or (c.circular_summary and ql in c.circular_summary.lower()) or (c.assigned_department and ql in c.assigned_department.lower()):
            matched.append(c)
        else:
            needs_msg_check.append(c)
    if needs_msg_check:
        chat_ids = [c.id for c in needs_msg_check]
        msgs = svc.repo.session.query(Message).filter(Message.chat_id.in_(chat_ids), Message.content.ilike(f"%{q}%")).all()
        msg_chat_ids = set(m.chat_id for m in msgs)
        matched.extend(c for c in needs_msg_check if c.id in msg_chat_ids)
    return [{"id": c.id, "title": (c.title or "Untitled")[:60], "department": c.assigned_department, "summary": (c.circular_summary or "")[:100], "updated": str(c.updated_at or "")[:19]} for c in matched[:20]]


# ─── Chats ─────────────────────────────────────────────────────────

@app.get("/api/chats")
async def list_chats():
    chats = cs().get_all_chats()
    return [{"id": c.id, "title": c.title, "department": c.assigned_department,
             "summary": (c.circular_summary or "")[:80], "updated": str(c.updated_at or "")[:19],
             "favorite": bool(c.is_favorite), "status": c.status or "active"} for c in chats]

@app.post("/api/chats")
async def create_chat():
    chat = cs().create_new_chat()
    return {"id": chat.id, "title": chat.title}

@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: int):
    svc = cs()
    svc.repo.delete_chat(chat_id)
    svc._doc_cache = {k: v for k, v in svc._doc_cache.items() if k[0] != chat_id}
    return {"deleted": True}

@app.put("/api/chats/{chat_id}")
async def rename_chat(chat_id: int, body: dict):
    svc = cs()
    title = body.get("title", "").strip()
    department = body.get("department", "").strip()
    if not title and not department:
        raise HTTPException(400, "title or department required")
    if title:
        svc.repo.update_chat(chat_id, title=title)
    if department:
        chat = svc.repo.get_chat(chat_id)
        if not chat:
            raise HTTPException(404)
        base = chat.title or "Circular"
        new_title = f"{department} - {base.split(' - ', 1)[-1] if ' - ' in base else base}"
        svc.repo.update_chat(chat_id, assigned_department=department, title=new_title)
    return {"updated": True}

@app.get("/api/chats/{chat_id}")
async def get_chat(chat_id: int):
    chat = cs().load_chat(chat_id)
    if not chat:
        raise HTTPException(404)
    return {"id": chat.id, "title": chat.title, "department": chat.assigned_department,
            "summary": chat.circular_summary, "objective": chat.objective}

@app.put("/api/chats/{chat_id}/status")
async def update_chat_status(chat_id: int, body: dict):
    cs().repo.update_chat(chat_id, status=body.get("status", "active"))
    return {"updated": True}

@app.post("/api/chats/{chat_id}/favorite")
async def toggle_favorite(chat_id: int, body: dict):
    cs().repo.update_chat(chat_id, is_favorite=body.get("favorite", False))
    return {"favorite": body.get("favorite", False)}

@app.get("/api/chats/{chat_id}/messages")
async def get_messages(chat_id: int):
    cs().load_chat(chat_id)
    msgs = cs().get_messages()
    return [{"id": m.id, "role": m.role, "content": m.content, "created": str(m.created_at)[:19], "metadata_json": m.metadata_json} for m in msgs]


# ─── Messages SSE ─────────────────────────────────────────────────

async def _stream(chat_id: int, text: str):
    svc = cs()
    svc.load_chat(chat_id)
    SLASH_COMMANDS = {"report", "letter", "circular", "email", "actionplan"}
    cmd_match = None
    cmd_text = text
    text_lower = text.lower().strip()
    for cmd in SLASH_COMMANDS:
        prefix = f"/{cmd} "
        if text_lower.startswith(prefix):
            cmd_match = cmd
            cmd_text = text[len(prefix):].strip()
            break
        if text_lower == f"/{cmd}":
            cmd_match = cmd
            cmd_text = ""
            break
    if cmd_match:
        yield f"data: {json.dumps({'t': 'user', 'c': text})}\n\n"
        yield f"data: {json.dumps({'t': 'think'})}\n\n"
        loop = asyncio.get_running_loop()
        gen = svc.generate_document_stream(cmd_text, cmd_match, chat_id)
        def _next():
            try: return next(gen)
            except StopIteration: return None
        try:
            while True:
                event = await loop.run_in_executor(None, _next)
                if event is None: break
                if event["type"] == "token":
                    yield f"data: {json.dumps({'t': 'tok', 'c': event['content']})}\n\n"
                elif event["type"] == "error":
                    yield f"data: {json.dumps({'t': 'err', 'c': event['content']})}\n\n"
                    return
            yield f"data: {json.dumps({'t': 'done'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'t': 'err', 'c': str(e)})}\n\n"
        return
    yield f"data: {json.dumps({'t': 'user', 'c': text})}\n\n"
    yield f"data: {json.dumps({'t': 'think'})}\n\n"
    loop = asyncio.get_running_loop()
    gen = svc.send_message_stream(text)
    def _next():
        try:
            return next(gen)
        except StopIteration:
            return None
    try:
        while True:
            event = await loop.run_in_executor(None, _next)
            if event is None:
                break
            if event["type"] == "token":
                yield f"data: {json.dumps({'t': 'tok', 'c': event['content']})}\n\n"
            elif event["type"] == "done":
                pass
            elif event["type"] == "error":
                yield f"data: {json.dumps({'t': 'err', 'c': event['content']})}\n\n"
                return
        yield f"data: {json.dumps({'t': 'done'})}\n\n"
    except Exception as e:
        yield f"data: {json.dumps({'t': 'err', 'c': str(e)})}\n\n"

@app.post("/api/chats/{chat_id}/send")
async def send_chat_message(chat_id: int, body: SendBody):
    if not body.text.strip():
        raise HTTPException(400, "text required")
    return StreamingResponse(_stream(chat_id, body.text.strip()), media_type="text/event-stream")


# ─── Circular & File Upload ──────────────────────────────────────

@app.post("/api/chats/{chat_id}/circular")
async def upload_circular(chat_id: int, file: UploadFile = File(...)):
    svc = cs()
    svc.load_chat(chat_id)
    ext = Path(file.filename).suffix or ".png"
    tmp = Path(str(static_dir) + f"/up_{uuid.uuid4().hex}{ext}")
    tmp.write_bytes(await file.read())
    try:
        result = svc.process_circular(str(tmp))
        chat = result["chat"]
        return {"department": chat.assigned_department, "summary": chat.circular_summary[:200], "analysis": result["analysis"]["analysis"]}
    except Exception as e:
        raise HTTPException(500, str(e))
    finally:
        tmp.unlink(missing_ok=True)

async def _stream_circular(chat_id: int, file: UploadFile):
    svc = cs()
    svc.load_chat(chat_id)
    ext = Path(file.filename).suffix or ".png"
    tmp = Path(str(static_dir) + f"/up_{uuid.uuid4().hex}{ext}")
    tmp.write_bytes(await file.read())
    loop = asyncio.get_running_loop()
    try:
        gen = svc.process_circular_stream(str(tmp))
        def _next():
            try: return next(gen)
            except StopIteration: return None
        while True:
            try:
                event = await loop.run_in_executor(None, _next)
            except Exception as e:
                yield f"data: {json.dumps({'stage': 'err', 'msg': str(e)})}\n\n"
                break
            if event is None: break
            yield f"data: {json.dumps(event)}\n\n"
            if event["stage"] == "done":
                break
    finally:
        tmp.unlink(missing_ok=True)

@app.post("/api/chats/{chat_id}/circular-stream")
async def upload_circular_stream(chat_id: int, file: UploadFile = File(...)):
    return StreamingResponse(_stream_circular(chat_id, file), media_type="text/event-stream")

@app.post("/api/chats/{chat_id}/upload")
async def upload_file(chat_id: int, file: UploadFile = File(...)):
    svc = cs()
    svc.load_chat(chat_id)
    ext = (Path(file.filename).suffix or ".txt").lower()
    content = await file.read()
    text = ""
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"):
        from app.services.ocr_service import extract_text_from_image
        tmp = Path(str(static_dir) + f"/up_{uuid.uuid4().hex}{ext}")
        tmp.write_bytes(content)
        try:
            text = extract_text_from_image(str(tmp))
        finally:
            tmp.unlink(missing_ok=True)
    elif ext == ".pdf":
        tmp = Path(str(static_dir) + f"/up_{uuid.uuid4().hex}{ext}")
        tmp.write_bytes(content)
        try:
            try:
                import PyPDF2
                reader = PyPDF2.PdfReader(str(tmp))
                text = "\n".join(page.extract_text() or "" for page in reader.pages)
            except ImportError:
                text = "[PDF text extraction requires PyPDF2]"
        finally:
            tmp.unlink(missing_ok=True)
    else:
        text = content.decode("utf-8", errors="replace")
    if not text.strip():
        text = "[No text could be extracted from this file]"
    svc.repo.add_message(chat_id, "system", f"Uploaded file: {file.filename}\n\n{text[:2000]}")
    return {"filename": file.filename, "text": text[:500], "truncated": len(text) > 500}


# ─── Document Generation ─────────────────────────────────────────

@app.post("/api/chats/{chat_id}/generate")
async def generate_document(chat_id: int, body: dict):
    doc_type = body.get("type", "report")
    svc = cs()
    chat = svc.load_chat(chat_id)
    cached = svc.get_cached_doc(chat_id, doc_type)
    if cached:
        return {"type": doc_type, "content": cached, "cached": True}
    actions = svc.get_work_plans()
    actions_text = "\n".join([f"- {a.title} ({a.status})" for a in actions]) if actions else "No action items."
    prompt_map = {
        "report": f"Write a comprehensive, detailed formal report covering this circular analysis thoroughly. Include: executive summary, background and context, detailed analysis of the circular's requirements, assigned EOC cell responsibilities, actionable recommendations with timelines, resource requirements, risk considerations, and a conclusion. Cover all aspects in full detail.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "letter": f"Write a comprehensive formal letter from the EOC Head to the assigned cell instructor about this circular. Include: a formal header, subject line, detailed body explaining the circular's requirements, assigned responsibilities with specific action items, deadlines, expectations for compliance reporting, and a professional closing. Cover all necessary details thoroughly.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "circular": f"Write a detailed circular document for official distribution about this matter. Include: a clear heading, subject line, preamble, key information summary, who it affects, specific instructions, deadlines, contact details for inquiries, and a formal closing.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}",
        "actionplan": f"Write a comprehensive action plan for implementing this circular. Include: a clear title, overall objective, detailed step-by-step action items with responsible persons/roles, priority levels (high/medium/low), deadlines for each step, required resources, expected outcomes, monitoring mechanisms, and a timeline table. Cover all aspects thoroughly.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}"
    }
    prompt = prompt_map.get(doc_type, prompt_map["report"])
    try:
        result = svc.ai.chat([{"role": "user", "content": f"Generate a detailed, comprehensive {doc_type}. {prompt}\n\nRespond in English only. Use markdown formatting with proper headings, sections, and structure. Generate as much content as needed to cover the topic fully."}])
        svc.cache_doc(chat_id, doc_type, result)
        return {"type": doc_type, "content": result, "cached": False}
    except Exception as e:
        raise HTTPException(500, str(e))


# ─── Streaming Document Generation (SSE) ───────────────────────

async def _stream_doc(chat_id: int, doc_type: str, custom_prompt: str = ""):
    svc = cs()
    chat = svc.load_chat(chat_id)
    cache_key = custom_prompt if custom_prompt else doc_type
    cached = svc.get_cached_doc(chat_id, cache_key)
    if cached:
        yield f"data: {json.dumps({'t': 'tok', 'c': cached})}\n\n"
        yield f"data: {json.dumps({'t': 'done'})}\n\n"
        return
    actions = svc.get_work_plans()
    actions_text = "\n".join([f"- {a.title} ({a.status})" for a in actions]) if actions else "No action items."
    msgs = svc.get_messages()
    chat_msgs = [m for m in msgs if m.role in ("user", "assistant")]
    chat_history = "\n".join([f"{m.role}: {m.content[:500]}" for m in chat_msgs]) if chat_msgs else ""
    prompt_map = {
        "report": f"Write a comprehensive, detailed formal report covering this circular analysis thoroughly. Include: executive summary, background and context, detailed analysis of the circular's requirements, assigned EOC cell responsibilities, actionable recommendations with timelines, resource requirements, risk considerations, and a conclusion. Cover all aspects in full detail.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "letter": f"Write a comprehensive formal letter from the EOC Head to the assigned cell instructor about this circular. Include: a formal header, subject line, detailed body explaining the circular's requirements, assigned responsibilities with specific action items, deadlines, expectations for compliance reporting, and a professional closing. Cover all necessary details thoroughly.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "circular": f"Write a detailed circular document for official distribution about this matter. Include: a clear heading, subject line, preamble, key information summary, who it affects, specific instructions, deadlines, contact details for inquiries, and a formal closing.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "email": f"Write a comprehensive professional email from the EOC Head to a recipient about this circular. Include: a clear subject line, formal greeting, detailed body explaining the circular and its implications, specific requests or instructions, timelines, and a professional signature block with contact information.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}",
        "actionplan": f"Write a comprehensive action plan for implementing this circular. Include: a clear title, overall objective, detailed step-by-step action items with responsible persons/roles, priority levels (high/medium/low), deadlines for each step, required resources, expected outcomes, monitoring mechanisms, and a timeline table. Cover all aspects thoroughly.\n\nCircular: {chat.circular_summary or 'N/A'}\nCell: {chat.assigned_department or 'N/A'}\nActions:\n{actions_text}"
    }
    base_instruction = prompt_map.get(doc_type, prompt_map["report"])
    if chat_history:
        user_content = f"Generate a detailed, comprehensive {doc_type}. {base_instruction}\n\nChat conversation for context:\n{chat_history}\n\nRespond in English only. Use markdown formatting with proper headings, sections, and structure. Generate as much content as needed to cover the topic fully."
        system_msg = f"You are an expert drafting a professional {doc_type} for the Equal Opportunity Cell. Be thorough, precise, and comprehensive. Cover all relevant aspects in full detail."
    else:
        user_content = f"Generate a detailed, comprehensive {doc_type}. {base_instruction}\n\nRespond in English only. Use markdown formatting with proper headings, sections, and structure. Generate as much content as needed to cover the topic fully."
        system_msg = f"You are an expert drafting a professional {doc_type} for the Equal Opportunity Cell."
    if custom_prompt:
        ctx = f"\n\nChat conversation:\n{chat_history}" if chat_history else ""
        user_content = f"{custom_prompt}\n\nContext - {doc_type}: {base_instruction}{ctx}\n\nRespond in English only."
    messages = [{"role": "system", "content": system_msg}, {"role": "user", "content": user_content}]
    collected = []
    loop = asyncio.get_running_loop()
    gen = svc.ai.chat_stream(messages)
    def _next():
        try: return next(gen)
        except StopIteration: return None
    try:
        while True:
            token = await loop.run_in_executor(None, _next)
            if token is None: break
            collected.append(token)
            yield f"data: {json.dumps({'t': 'tok', 'c': token})}\n\n"
    except Exception as e:
        yield f"data: {json.dumps({'t': 'err', 'c': str(e)})}\n\n"
        return
    full = "".join(collected)
    svc.cache_doc(chat_id, cache_key, full)
    if not custom_prompt:
        svc.cache_doc(chat_id, doc_type, full)
    yield f"data: {json.dumps({'t': 'done'})}\n\n"

@app.post("/api/chats/{chat_id}/generate-stream")
async def generate_document_stream(chat_id: int, body: dict):
    doc_type = body.get("type", "report")
    custom_prompt = body.get("custom_prompt", "")
    return StreamingResponse(_stream_doc(chat_id, doc_type, custom_prompt), media_type="text/event-stream")


# ─── DOCX Export ────────────────────────────────────────────────

@app.post("/api/chats/{chat_id}/export-docx")
async def export_docx(chat_id: int, body: dict):
    content = body.get("content", "")
    doc_type = body.get("doc_type", "document")
    buf = markdown_to_docx(content, doc_type)
    filename = f"{doc_type}-{chat_id}.docx"
    return StreamingResponse(iter([buf.getvalue()]), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ─── Monthly Report ─────────────────────────────────────────────

@app.get("/api/reports/monthly")
async def monthly_report(year: int = 0, month: int = 0):
    from datetime import datetime
    now = datetime.now()
    y = year or now.year
    m = month or now.month
    svc = cs()
    chats = svc.get_all_chats()
    filtered = [c for c in chats if c.created_at and c.created_at.year == y and c.created_at.month == m]
    from app.database.models import DEPARTMENTS, WorkPlan
    chat_ids = [c.id for c in filtered]
    plans_by_chat = {}
    if chat_ids:
        all_plans = svc.repo.session.query(WorkPlan).filter(WorkPlan.chat_id.in_(chat_ids)).all()
        for p in all_plans:
            plans_by_chat.setdefault(p.chat_id, []).append(p)
    cell_map = {name: {"name": name, "circulars": 0, "actions_done": 0, "actions_total": 0} for name in DEPARTMENTS}
    for c in filtered:
        dept = c.assigned_department
        if dept not in cell_map:
            continue
        cell_map[dept]["circulars"] += 1
        for p in plans_by_chat.get(c.id, []):
            cell_map[dept]["actions_total"] += 1
            if p.status == "completed":
                cell_map[dept]["actions_done"] += 1
    cells = [v for v in cell_map.values() if v["circulars"] > 0]
    return {"year": y, "month": m, "month_name": now.replace(month=m).strftime("%B"), "total_circulars": len(filtered), "cells": cells, "total_actions_done": sum(c["actions_done"] for c in cells), "total_actions": sum(c["actions_total"] for c in cells)}


# ─── Settings ──────────────────────────────────────────────────────

@app.get("/api/config")
async def config():
    p = _get_active_provider_name()
    has_key = bool(ai_provider.is_configured())
    return {"configured": has_key, "provider": p, "model": _get_active_model(), "key_preview": _key_preview(_get_provider(repo))}

@app.get("/api/settings/provider")
async def get_provider():
    p = _get_provider(repo)
    return {
        "provider": p,
        "configured": bool(_get_key(p, repo)),
        "key_preview": _key_preview(p),
        "model": _get_active_model(),
    }

@app.post("/api/settings/provider")
async def save_provider(body: dict):
    provider = body.get("provider", "").strip().lower()
    if provider not in ("openrouter", "gemini"):
        raise HTTPException(400, "Provider must be 'openrouter' or 'gemini'")
    key = body.get("key", "").strip()
    model = body.get("model", "").strip()
    if not key:
        raise HTTPException(400, "API key is required")
    repo.set_setting("pa_provider", provider)
    repo.set_setting(f"{provider}_key", key)
    if model:
        repo.set_setting(f"{provider}_model", model)
    ai_provider.load_providers()
    return {"saved": True, "provider": provider}

@app.get("/api/settings/openrouter-key")
async def get_openrouter_key():
    k = repo.get_setting("openrouter_key", "")
    preview = (k[:8] + "..." + k[-4:]) if k and len(k) > 14 else ""
    return {"configured": bool(k), "key_preview": preview}

@app.post("/api/settings/openrouter-key")
async def save_openrouter_key(body: dict):
    key = body.get("key", "").strip()
    if not key:
        raise HTTPException(400, "API key is required")
    repo.set_setting("openrouter_key", key)
    ai_provider.load_providers()
    return {"saved": True}


# ─── Dashboard ─────────────────────────────────────────────────────

@app.get("/api/dashboard")
async def get_dashboard():
    from app.database.models import DEPARTMENTS
    svc = cs()
    chats = svc.get_all_chats()
    cell_map = {name: {"name": name, "circulars": 0, "pending": 0, "completed": 0} for name in DEPARTMENTS}
    for c in chats:
        dept = c.assigned_department or "Unassigned"
        if dept not in cell_map:
            cell_map[dept] = {"name": dept, "circulars": 0, "pending": 0, "completed": 0}
        cell_map[dept]["circulars"] += 1
        if c.status == "active":
            cell_map[dept]["pending"] += 1
        elif c.status == "completed":
            cell_map[dept]["completed"] += 1
    cells = [cell_map[d] for d in DEPARTMENTS]
    recent = [{"id": c.id, "title": c.title, "cell": c.assigned_department, "updated": str(c.updated_at or "")[:19]} for c in chats[:10]]
    total_all = sum(c["circulars"] for c in cells)
    return {"cells": cells, "recent": recent, "total": total_all, "cells_with_data": sum(1 for c in cells if c["circulars"] > 0)}


# ─── Action Items (Work Plans) ────────────────────────────────────

@app.get("/api/chats/{chat_id}/actions")
async def get_actions(chat_id: int):
    svc = cs()
    plans = svc.get_work_plans(chat_id)
    return [{"id": p.id, "title": p.title, "department": p.department, "priority": p.priority,
             "status": p.status, "assigned_role": p.assigned_role,
             "deadline": str(p.deadline)[:19] if p.deadline else None,
             "created": str(p.created_at)[:19]} for p in plans]

@app.put("/api/actions/{action_id}")
async def update_action(action_id: int, body: dict):
    svc = cs()
    status = body.get("status", "pending")
    svc.repo.update_work_plan(action_id, status=status)
    return {"updated": True}


# ═══════════════════════════════════════════════════════════════════
# MOM GENERATOR ROUTES
# ═══════════════════════════════════════════════════════════════════

# ─── MOM: AI Provider Config (stubs — system uses OpenRouter) ───

@app.get("/api/config/providers")
async def mom_list_providers():
    return []

@app.post("/api/config/provider")
async def mom_save_provider(body: dict):
    return {"saved": True, "note": "System uses OpenRouter with MoE models"}

@app.delete("/api/config/providers/{provider_id}")
async def mom_delete_provider(provider_id: int):
    return {"deleted": True}

# ─── MoM CRUD ─────────────────────────────────────────────────────

@app.get("/api/mom")
async def list_moms(search: str = ""):
    moms = repo.search_moms(search) if search.strip() else mom_service.get_all()
    return [
        {
            "id": m.id,
            "title": m.title or "Untitled Meeting",
            "meeting_date": str(m.meeting_date)[:19] if m.meeting_date else "",
            "status": m.status or "draft",
            "favorite": bool(m.is_favorite),
            "updated": str(m.updated_at)[:19] if m.updated_at else "",
            "attendees": (m.attendees or "")[:60],
            "agenda": (m.agenda or "")[:80],
        }
        for m in moms
    ]

@app.post("/api/mom")
async def create_mom():
    m = mom_service.create()
    return {"id": m.id, "title": m.title}

@app.get("/api/mom/{mom_id}")
async def get_mom(mom_id: int):
    m = mom_service.load(mom_id)
    if not m:
        raise HTTPException(404, "Meeting not found")
    return {
        "id": m.id,
        "title": m.title,
        "meeting_date": str(m.meeting_date)[:19] if m.meeting_date else "",
        "venue": m.venue or "",
        "chairperson": m.chairperson or "",
        "attendees": m.attendees or "",
        "absentees": m.absentees or "",
        "agenda": m.agenda or "",
        "discussion_points": m.discussion_points or "",
        "key_decisions": m.key_decisions or "",
        "action_items": m.action_items or "",
        "next_meeting_date": str(m.next_meeting_date)[:19] if m.next_meeting_date else "",
        "recorded_by": m.recorded_by or "",
        "notes": m.notes or "",
        "raw_transcript": m.raw_transcript or "",
        "status": m.status or "draft",
        "favorite": bool(m.is_favorite),
        "created": str(m.created_at)[:19] if m.created_at else "",
        "updated": str(m.updated_at)[:19] if m.updated_at else "",
    }

@app.put("/api/mom/{mom_id}")
async def update_mom(mom_id: int, body: MomUpdateBody):
    data = {k: v for k, v in body.model_dump(exclude_none=True).items()}
    if not data:
        raise HTTPException(400, "No fields to update")

    for date_field in ("meeting_date", "next_meeting_date"):
        if date_field in data and data[date_field]:
            try:
                data[date_field] = datetime.fromisoformat(data[date_field].replace("Z", "+00:00"))
            except (ValueError, TypeError):
                raise HTTPException(400, f"Invalid date format for {date_field}. Use ISO format (YYYY-MM-DDTHH:MM)")

    m = mom_service.update(mom_id, data)
    if not m:
        raise HTTPException(404, "Meeting not found")
    return {"updated": True}

@app.delete("/api/mom/{mom_id}")
async def delete_mom(mom_id: int):
    m = repo.get_mom(mom_id)
    if not m:
        raise HTTPException(404, "Meeting not found")
    if m.audio_filename:
        audio_path = mom_uploads_dir / m.audio_filename
        if audio_path.exists():
            audio_path.unlink(missing_ok=True)
    mom_service.delete(mom_id)
    return {"deleted": True}

@app.post("/api/mom/{mom_id}/favorite")
async def toggle_mom_favorite(mom_id: int, body: dict):
    fav = body.get("favorite")
    m = mom_service.toggle_fav(mom_id, fav)
    if not m:
        raise HTTPException(404, "Meeting not found")
    return {"favorite": bool(m.is_favorite)}


# ─── Audio Upload ─────────────────────────────────────────────────

ALLOWED_AUDIO = {".mp3", ".wav", ".ogg", ".m4a", ".webm", ".flac", ".aac", ".wma", ".opus"}
MAX_AUDIO_SIZE = 50 * 1024 * 1024

@app.post("/api/mom/{mom_id}/audio")
async def upload_audio(mom_id: int, file: UploadFile = File(...)):
    m = repo.get_mom(mom_id)
    if not m:
        raise HTTPException(404, "Meeting not found")

    ext = (Path(file.filename).suffix or ".webm").lower()
    if ext not in ALLOWED_AUDIO:
        raise HTTPException(400, f"Unsupported audio format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO))}")

    content = await file.read()
    if len(content) > MAX_AUDIO_SIZE:
        raise HTTPException(413, "File too large. Maximum is 50MB")

    safe_name = f"audio_{mom_id}_{uuid.uuid4().hex}{ext}"
    filepath = mom_uploads_dir / safe_name
    filepath.write_bytes(content)

    if m.audio_filename:
        old = mom_uploads_dir / m.audio_filename
        if old.exists():
            old.unlink(missing_ok=True)

    repo.update_mom(mom_id, audio_filename=safe_name)
    return {"filename": safe_name, "size": len(content)}


# ─── Generate / Regenerate MoM ────────────────────────────────────

@app.post("/api/mom/{mom_id}/generate")
async def generate_mom(mom_id: int, body: GenerateBody):
    try:
        result = mom_service.generate_mom_from_transcript(body.transcript, mom_id)
        return {"id": result.id, "status": "generated"}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        raise HTTPException(500, "AI generation failed. Check server logs.")

@app.post("/api/mom/{mom_id}/regenerate")
async def regenerate_mom(mom_id: int, body: RegenerateBody):
    try:
        result = mom_service.regenerate_mom(mom_id, body.instructions)
        return {"id": result.id, "status": "regenerated"}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        raise HTTPException(500, "Regeneration failed.")


# ─── Streaming Generation ─────────────────────────────────────────

async def _stream_generate(mom_id: int, transcript: str):
    m = repo.get_mom(mom_id)
    if not m:
        yield f"data: {json.dumps({'t': 'err', 'c': 'Meeting not found'})}\n\n"
        return

    yield f"data: {json.dumps({'t': 'think'})}\n\n"

    system_prompt = """You are an expert Minutes of Meeting generator. Given a raw meeting transcript or notes, extract and structure the following sections in valid JSON. Be thorough and precise.

Output ONLY valid JSON with this exact structure:
{
  "title": "Meeting title",
  "meeting_date": "YYYY-MM-DDTHH:MM or inferred date",
  "venue": "venue or inferred location",
  "chairperson": "chairperson name if mentioned",
  "attendees": "comma-separated list of attendees",
  "absentees": "comma-separated list or empty string",
  "agenda": "clear agenda summary",
  "discussion_points": "bullet-point summary of all discussion points",
  "key_decisions": "bullet-point summary of decisions made",
  "action_items": "JSON array of {task, assignee, deadline, status} objects",
  "next_meeting_date": "YYYY-MM-DD or inferred or empty",
  "recorded_by": "person who recorded if mentioned",
  "notes": "any additional notes"
}"""
    user_prompt = f"Generate structured Minutes of Meeting from this transcript:\n\n{transcript}\n\nRespond with valid JSON only."

    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
    collected = []
    loop = asyncio.get_running_loop()

    def _next(gen):
        try:
            return next(gen)
        except StopIteration:
            return None

    try:
        gen = ai_provider.chat_stream(messages)
        while True:
            token = await loop.run_in_executor(None, _next, gen)
            if token is None:
                break
            collected.append(token)
            yield f"data: {json.dumps({'t': 'tok', 'c': token})}\n\n"
    except RuntimeError as e:
        yield f"data: {json.dumps({'t': 'err', 'c': str(e)})}\n\n"
        return
    except Exception as e:
        yield f"data: {json.dumps({'t': 'err', 'c': 'Generation failed unexpectedly'})}\n\n"
        return

    full = "".join(collected)
    try:
        mom_service.generate_mom_from_transcript(transcript, mom_id)
    except Exception:
        pass

    yield f"data: {json.dumps({'t': 'done'})}\n\n"

@app.post("/api/mom/{mom_id}/generate-stream")
async def generate_mom_stream(mom_id: int, body: GenerateBody):
    return StreamingResponse(_stream_generate(mom_id, body.transcript), media_type="text/event-stream")


# ─── Export DOCX ──────────────────────────────────────────────────

@app.post("/api/mom/{mom_id}/export-docx")
async def export_mom_docx(mom_id: int):
    m = repo.get_mom(mom_id)
    if not m:
        raise HTTPException(404, "Meeting not found")
    mom_data = {
        "title": m.title or "Minutes of Meeting",
        "meeting_date": str(m.meeting_date)[:19] if m.meeting_date else "",
        "venue": m.venue or "",
        "chairperson": m.chairperson or "",
        "attendees": m.attendees or "",
        "absentees": m.absentees or "",
        "agenda": m.agenda or "",
        "discussion_points": m.discussion_points or "",
        "key_decisions": m.key_decisions or "",
        "action_items": m.action_items or "[]",
        "next_meeting_date": str(m.next_meeting_date)[:19] if m.next_meeting_date else "",
        "recorded_by": m.recorded_by or "",
        "notes": m.notes or "",
        "status": m.status or "draft",
    }
    buf = mom_to_docx(mom_data)
    safe = "".join(c for c in (m.title or "MoM") if c.isalnum() or c in " _-").strip() or "MoM"
    filename = f"{safe}.docx"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ═══════════════════════════════════════════════════════════════════
# PREMIUM FEATURES
# ═══════════════════════════════════════════════════════════════════

# ─── Themes ──────────────────────────────────────────────────────────

THEMES = {
    "ocean": {"name": "Ocean", "accent": "#007AFF", "bg": "#f0f5ff", "surface": "#fff", "text": "#1d1d1f"},
    "midnight": {"name": "Midnight", "accent": "#6C5CE7", "bg": "#f5f3ff", "surface": "#fff", "text": "#1d1d1f"},
    "emerald": {"name": "Emerald", "accent": "#00B894", "bg": "#f0faf8", "surface": "#fff", "text": "#1d1d1f"},
    "rose": {"name": "Rose", "accent": "#E84393", "bg": "#fef0f7", "surface": "#fff", "text": "#1d1d1f"},
    "amber": {"name": "Amber", "accent": "#F39C12", "bg": "#fffaf0", "surface": "#fff", "text": "#1d1d1f"},
    "lavender": {"name": "Lavender", "accent": "#A29BFE", "bg": "#f8f7ff", "surface": "#fff", "text": "#1d1d1f"},
    "graphite": {"name": "Graphite", "accent": "#636366", "bg": "#f5f5f7", "surface": "#fff", "text": "#1d1d1f"},
    "cherry": {"name": "Cherry", "accent": "#FF6B6B", "bg": "#fff5f5", "surface": "#fff", "text": "#1d1d1f"},
}

@app.get("/api/themes")
async def list_themes():
    return THEMES

@app.get("/api/activity")
async def get_activity():
    svc = cs()
    items = []
    chats = svc.get_all_chats()[:10]
    for c in chats:
        items.append({
            "type": "circular",
            "id": c.id,
            "title": c.title or "Untitled",
            "subtitle": c.assigned_department or "Unassigned",
            "status": c.status,
            "updated": str(c.updated_at)[:19] if c.updated_at else "",
            "url": f"/?chat={c.id}",
        })
    moms = repo.get_all_moms()[:10]
    for m in moms:
        items.append({
            "type": "mom",
            "id": m.id,
            "title": m.title or "Untitled Meeting",
            "subtitle": f"{m.attendees or 'No attendees'}"[:60],
            "status": m.status or "draft",
            "updated": str(m.updated_at)[:19] if m.updated_at else "",
            "url": f"/mom#mom-{m.id}",
        })
    items.sort(key=lambda x: x["updated"], reverse=True)
    return items[:20]

# ─── Unified Smart Search ───────────────────────────────────────────

@app.get("/api/search/unified")
async def unified_search(q: str = ""):
    if not q.strip():
        return []
    svc = cs()
    ql = q.lower()
    results = []
    # EOC chats
    for c in svc.get_all_chats():
        score = 0
        if c.title and ql in c.title.lower(): score += 3
        if c.circular_summary and ql in c.circular_summary.lower(): score += 2
        if c.assigned_department and ql in c.assigned_department.lower(): score += 2
        if c.objective and ql in c.objective.lower(): score += 1
        if score > 0:
            results.append({"type": "circular", "id": c.id, "title": (c.title or "Untitled")[:60], "subtitle": c.assigned_department or "", "score": score, "url": f"/?chat={c.id}"})
    # MOM meetings
    for m in repo.get_all_moms():
        score = 0
        if m.title and ql in m.title.lower(): score += 3
        if m.attendees and ql in m.attendees.lower(): score += 2
        if m.agenda and ql in m.agenda.lower(): score += 2
        if m.discussion_points and ql in m.discussion_points.lower(): score += 1
        if score > 0:
            results.append({"type": "mom", "id": m.id, "title": (m.title or "Untitled Meeting")[:60], "subtitle": m.status or "draft", "score": score, "url": f"/mom#mom-{m.id}"})
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:10]

# ─── Audio Transcription for MoM ─────────────────────────────────────

@app.post("/api/mom/{mom_id}/transcribe")
async def transcribe_audio(mom_id: int, file: UploadFile = File(...)):
    m = repo.get_mom(mom_id)
    if not m:
        raise HTTPException(404, "Meeting not found")
    ext = (Path(file.filename).suffix or ".wav").lower()
    allowed = {".mp3", ".wav", ".ogg", ".m4a", ".webm", ".flac", ".aac", ".wma", ".opus"}
    if ext not in allowed:
        raise HTTPException(400, f"Unsupported format '{ext}'")
    content = await file.read()
    if len(content) > 100 * 1024 * 1024:
        raise HTTPException(413, "File too large. Maximum 100MB")
    tmp_wav = mom_uploads_dir / f"transcribe_{uuid.uuid4().hex}.wav"
    tmp_in = mom_uploads_dir / f"transcribe_{uuid.uuid4().hex}{ext}"
    try:
        tmp_in.write_bytes(content)
        if ext != ".wav":
            from pydub import AudioSegment
            audio = AudioSegment.from_file(str(tmp_in))
            audio.export(str(tmp_wav), format="wav")
        else:
            import shutil
            shutil.copy(str(tmp_in), str(tmp_wav))
        import speech_recognition as sr
        recognizer = sr.Recognizer()
        with sr.AudioFile(str(tmp_wav)) as source:
            audio_data = recognizer.record(source)
            try:
                text = recognizer.recognize_google(audio_data)
            except sr.UnknownValueError:
                text = "[Speech recognition could not understand the audio]"
            except sr.RequestError:
                text = "[Speech recognition service unavailable. Check internet connection.]"
        if text and text != "[...]":
            repo.update_mom(mom_id, raw_transcript=text)
        return {"text": text, "meeting_id": mom_id}
    except Exception as e:
        raise HTTPException(500, f"Transcription failed: {e}")
    finally:
        for p in [tmp_wav, tmp_in]:
            if p.exists(): p.unlink(missing_ok=True)

# ═══════════════════════════════════════════════════════════════════
# PROFESSIONAL FEATURES
# ═══════════════════════════════════════════════════════════════════

# ─── Bundle Export ──────────────────────────────────────────────────

@app.post("/api/chats/{chat_id}/export-bundle")
async def export_bundle(chat_id: int):
    svc = cs()
    chat = svc.load_chat(chat_id)
    if not chat:
        raise HTTPException(404, "Chat not found")
    msgs = svc.get_messages()
    actions = svc.get_work_plans()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    html_parts = [f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<title>Report - {chat.title}</title><style>
body{{font-family:Inter,Calibri,sans-serif;max-width:900px;margin:0 auto;padding:40px;color:#1d1d1f;line-height:1.6}}
h1{{font-size:24px;border-bottom:2px solid #007AFF;padding-bottom:8px}}
h2{{font-size:18px;color:#007AFF;margin-top:24px}}
.meta{{color:#6e6e73;font-size:13px;margin-bottom:20px}}
.msg{{background:#f5f5f7;border-radius:8px;padding:12px 16px;margin:8px 0;white-space:pre-wrap}}
.msg.user{{border-left:3px solid #007AFF}}
.msg.system{{border-left:3px solid #30d158;font-size:12px}}
.action{{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #eee}}
.footer{{margin-top:40px;padding-top:16px;border-top:1px solid #eee;font-size:11px;color:#aeaeb2}}
</style></head><body>
<h1>EOC Circular Report</h1>
<div class="meta">Generated: {now}<br>Cell: {chat.assigned_department or 'N/A'}<br>Circular: {chat.circular_summary or 'N/A'}</div>
"""]

    for m in msgs:
        role_class = m.role if m.role in ("user", "assistant", "system") else "system"
        html_parts.append(f'<div class="msg {role_class}"><strong>{m.role.title()}:</strong><br>{m.content}</div>')

    if actions:
        html_parts.append('<h2>Action Items</h2>')
        for a in actions:
            html_parts.append(f'<div class="action"><span>{a.title}</span><span style="font-size:12px;color:#6e6e73">{a.status} · {a.department}</span></div>')

    html_parts.append(f'<div class="footer">Plan Assist · Generated by AI · {now}</div></body></html>')

    content = "".join(html_parts)
    safe = "".join(c for c in (chat.title or "Report") if c.isalnum() or c in " _-").strip() or "Report"
    return StreamingResponse(
        iter([content.encode("utf-8")]),
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="{safe}-Report.html"'},
    )

# ─── Circular Archive ───────────────────────────────────────────────

@app.get("/api/circulars/archive")
async def circular_archive(cell: str = "", status: str = "", search: str = "", year: int = 0):
    svc = cs()
    chats = svc.get_all_chats()
    filtered = []
    for c in chats:
        if cell and (c.assigned_department or "") != cell:
            continue
        if status and (c.status or "") != status:
            continue
        if search and search.lower() not in (c.title or "").lower() and search.lower() not in (c.circular_summary or "").lower():
            continue
        if year and c.created_at and c.created_at.year != year:
            continue
        filtered.append(c)
    return [
        {
            "id": c.id, "title": c.title or "Untitled",
            "department": c.assigned_department or "Unassigned",
            "summary": (c.circular_summary or "")[:150],
            "status": c.status or "active",
            "updated": str(c.updated_at)[:19] if c.updated_at else "",
            "created": str(c.created_at)[:19] if c.created_at else "",
        }
        for c in filtered
    ]

# ─── Smart Suggestions ──────────────────────────────────────────────

@app.get("/api/chats/{chat_id}/suggestions")
async def get_suggestions(chat_id: int):
    svc = cs()
    chat = svc.load_chat(chat_id)
    if not chat or not chat.assigned_department:
        return []
    dept = chat.assigned_department
    all_chats = svc.get_all_chats()
    similar = [c for c in all_chats if c.id != chat_id and c.assigned_department == dept]
    similar.sort(key=lambda c: c.updated_at or datetime.min, reverse=True)
    return [
        {
            "id": c.id, "title": c.title or "Untitled",
            "summary": (c.circular_summary or "")[:120],
            "updated": str(c.updated_at)[:19] if c.updated_at else "",
        }
        for c in similar[:5]
    ]

# ─── Data Backup ────────────────────────────────────────────────────

@app.get("/api/admin/backup")
async def download_backup():
    import zipfile
    from io import BytesIO
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        db_path = Path(__file__).parent.parent / "data" / "eoc_app.db"
        if db_path.exists():
            zf.write(str(db_path), "eoc_app.db")
        upload_dir = Path(__file__).parent.parent / "MOM generator" / "uploads"
        if upload_dir.exists():
            for f in upload_dir.iterdir():
                if f.is_file():
                    zf.write(str(f), f"uploads/{f.name}")
    buf.seek(0)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="PlanAssist-Backup-{date_str}.zip"'},
    )

# ─── Available MoE Models ───────────────────────────────────────────

@app.get("/api/settings/models")
async def list_models(provider: str = ""):
    p = provider.lower() if provider else _get_provider(repo)
    if p == "gemini":
        return AVAILABLE_MODELS_GEMINI
    return AVAILABLE_MODELS_OPENROUTER

@app.post("/api/settings/model")
async def save_model(body: dict):
    model = body.get("model", "").strip()
    if not model:
        raise HTTPException(400, "Model ID is required")
    p = _get_provider(repo)
    repo.set_setting(f"{p}_model", model)
    return {"saved": True, "model": model}

@app.get("/api/settings/model")
async def get_model():
    p = _get_provider(repo)
    model = _get_model(p, repo)
    if not model:
        from app.ai.provider_manager import DEFAULT_MODEL, GEMINI_DEFAULT
        model = DEFAULT_MODEL if p == "openrouter" else GEMINI_DEFAULT
    return {"model": model}

# ─── Entry ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Redirect stdout/stderr to null when running as GUI exe (no console)
    if getattr(sys, 'frozen', False) and not sys.stdout:
        sys.stdout = open(os.devnull, 'w')
        sys.stderr = open(os.devnull, 'w')

    # Parse CLI args: [port] [host] [log_level] (--data-dir parsed at top)
    args = sys.argv[1:]
    clean_args = []
    i = 0
    while i < len(args):
        if args[i] == "--data-dir" and i + 1 < len(args):
            i += 2
        else:
            clean_args.append(args[i])
            i += 1

    port = int(clean_args[0]) if len(clean_args) > 0 else 5000
    host = clean_args[1] if len(clean_args) > 1 else "127.0.0.1"
    log_level = clean_args[2] if len(clean_args) > 2 else "info"

    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=log_level,
        reload=False,
        workers=1,
        loop="auto",
    )
