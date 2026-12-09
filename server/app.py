"""Dry Run - web server.

Serves the website (web/dist) and a small JSON API. The browser does the
face/posture tracking itself (MediaPipe in WebAssembly) and sends only the
measurements; audio of each answer is uploaded for speech-to-text.

Run locally:   python 3_run_web.py
Production:    uvicorn server.app:app --host 0.0.0.0 --port 8000
"""
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import config, llm, report, vision

from . import store, worker

ROOT = config.ROOT
WEB_DIST = ROOT / "web" / "dist"
MAX_PER_CLIENT_PER_DAY = int(os.environ.get("MAX_INTERVIEWS_PER_DAY", "15"))
MAX_GLOBAL_PER_DAY = int(os.environ.get("MAX_INTERVIEWS_GLOBAL_PER_DAY", "200"))
MAX_AUDIO_MB = 25
CLIENT_RE = re.compile(r"^[a-zA-Z0-9-]{8,64}$")
MODEL_FILES = {"face_landmarker.task": (config.FACE_MODEL, config.FACE_MODEL_URL),
               "pose_landmarker_lite.task": (config.POSE_MODEL, config.POSE_MODEL_URL)}

_model_lock = threading.Lock()
app = FastAPI(title="Dry Run", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.on_event("startup")
def _startup():
    store.init()
    worker.preload()


def _client(x_client_id):
    if not x_client_id or not CLIENT_RE.match(x_client_id):
        raise HTTPException(400, "Missing or invalid X-Client-Id header")
    return x_client_id


def _owned(interview_id, client):
    rec = store.get(interview_id)
    if rec is None or rec["client"] != client:
        raise HTTPException(404, "Interview not found")
    return rec


# ---------------------------------------------------------------- API
class NewInterview(BaseModel):
    role: str = Field(min_length=2, max_length=80)
    interview_type: str = "mixed"
    difficulty: str = "medium"
    count: int = Field(3, ge=1, le=8)
    background: str = Field("", max_length=400)


@app.get("/api/health")
def health():
    return {"ok": True, "gemini": llm.available(), "gemini_model": config.GEMINI_MODEL,
            "whisper_model": config.WHISPER_MODEL, "whisper_ready": worker.status["whisper_ready"],
            "whisper_error": worker.status["whisper_error"]}


@app.post("/api/interviews")
def create_interview(body: NewInterview, x_client_id: str = Header(None)):
    client = _client(x_client_id)
    day_ago = time.time() - 86400
    if store.count_since(client, day_ago) >= MAX_PER_CLIENT_PER_DAY:
        raise HTTPException(429, f"Daily limit reached ({MAX_PER_CLIENT_PER_DAY} practice interviews). "
                                 "Try again tomorrow.")
    if store.count_all_since(day_ago) >= MAX_GLOBAL_PER_DAY:
        raise HTTPException(429, "The server has reached today's interview limit. Try again tomorrow.")
    itype = body.interview_type if body.interview_type in llm.INTERVIEW_TYPES else "mixed"
    difficulty = body.difficulty if body.difficulty in ("easy", "medium", "hard") else "medium"
    role = " ".join(body.role.split())

    questions, source, note = None, "offline question bank", None
    if llm.available():
        try:
            questions = llm.generate_questions(role, itype, difficulty, body.count, body.background)
            source = "Gemini"
        except llm.LLMError as e:
            note = "The AI question writer is unavailable right now, so these come from the built-in question bank."
            print(e)
    if not questions:
        questions = llm.offline_questions(itype, body.count)
    for q in questions:
        q.pop("_model", None)

    id_ = uuid.uuid4().hex[:16]
    meta = {"role": role, "interview_type": itype, "difficulty": difficulty,
            "background": body.background, "question_source": source,
            "started": time.strftime("%Y-%m-%d %H:%M")}
    store.create(id_, client, meta, questions)
    return {"id": id_, "questions": [{"question": q["question"], "category": q.get("category")}
                                     for q in questions], "note": note, "meta": meta}


class Calibration(BaseModel):
    observations: list = Field(default_factory=list, max_length=600)


@app.post("/api/interviews/{interview_id}/calibration")
def calibrate(interview_id: str, body: Calibration, x_client_id: str = Header(None)):
    _owned(interview_id, _client(x_client_id))
    base = vision.calibrate([o for o in body.observations if isinstance(o, dict)])
    store.update(interview_id, baseline=base)
    return {"ok": base["ok"], "baseline": base}


@app.post("/api/interviews/{interview_id}/answers/{index}")
async def upload_answer(interview_id: str, index: int, audio: UploadFile = File(...),
                        vision_data: str = Form("{}"), duration: float = Form(0.0),
                        x_client_id: str = Header(None)):
    rec = _owned(interview_id, _client(x_client_id))
    if rec["status"] != "in_progress":
        raise HTTPException(409, "This interview is already finished")
    if not 0 <= index < len(rec["questions"]):
        raise HTTPException(400, "No such question")
    data = await audio.read(MAX_AUDIO_MB * 1024 * 1024 + 1)
    if len(data) > MAX_AUDIO_MB * 1024 * 1024:
        raise HTTPException(413, "Answer recording is too large")
    try:
        frames = json.loads(vision_data).get("frames", [])
        frames = [(float(t), o) for t, o in frames if isinstance(o, dict)][:5000]
    except (ValueError, TypeError, AttributeError):
        frames = []
    folder = worker.audio_dir(interview_id)
    folder.mkdir(parents=True, exist_ok=True)
    suffix = Path(audio.filename or "a.webm").suffix or ".webm"
    path = folder / f"q{index + 1}{suffix}"
    path.write_bytes(data)
    store.set_answer(interview_id, index, {"status": "queued"})
    worker.transcribe_pool.submit(worker.process_answer, interview_id, index, str(path), frames,
                                  float(duration))
    return JSONResponse({"status": "queued"}, status_code=202)


@app.post("/api/interviews/{interview_id}/finish")
def finish(interview_id: str, x_client_id: str = Header(None)):
    rec = _owned(interview_id, _client(x_client_id))
    if rec["status"] == "in_progress":
        if not any(a for a in rec["answers"]):
            store.update(interview_id, status="failed", error="No answers were recorded.")
        else:
            store.update(interview_id, status="evaluating")
            worker.evaluate_pool.submit(worker.finish, interview_id)
    return JSONResponse({"status": "evaluating"}, status_code=202)


def _public(rec):
    answers = rec["answers"] or []
    return {"id": rec["id"], "created": rec["created"], "meta": rec["meta"], "status": rec["status"],
            "error": rec["error"],
            "questions": [{"question": q["question"], "category": q.get("category")} for q in rec["questions"]],
            "progress": {"answered": sum(1 for a in answers if a),
                         "transcribed": sum(1 for a in answers if a and a.get("status") == "done")},
            "result": rec["result"]}


@app.get("/api/interviews/{interview_id}")
def get_interview(interview_id: str, x_client_id: str = Header(None)):
    return _public(_owned(interview_id, _client(x_client_id)))


@app.get("/api/interviews")
def list_interviews(x_client_id: str = Header(None)):
    return store.list_for(_client(x_client_id))


@app.delete("/api/interviews/{interview_id}")
def delete_interview(interview_id: str, x_client_id: str = Header(None)):
    _owned(interview_id, _client(x_client_id))
    store.delete(interview_id)
    return {"deleted": True}


@app.get("/api/interviews/{interview_id}/report.html", response_class=HTMLResponse)
def report_html(interview_id: str, client: str):
    rec = _owned(interview_id, _client(client))
    if rec["status"] != "done":
        raise HTTPException(409, "The report is not ready yet")
    s = dict(rec["meta"])
    s.update({"evaluation": rec["result"]["evaluation"], "answers": rec["result"]["answers"],
              "scores": rec["result"]["scores"]})
    return HTMLResponse(report.build(s))


# ---------------------------------------------------------------- models + website
@app.get("/models/{name}")
def model_file(name: str):
    if name not in MODEL_FILES:
        raise HTTPException(404)
    path, url = MODEL_FILES[name]
    try:
        with _model_lock:          # several browsers may ask at once; download only once
            vision.ensure_model(path, url)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Could not download {name}: {e}") from e
    return FileResponse(path, media_type="application/octet-stream",
                        headers={"Cache-Control": "public, max-age=604800"})


if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")
if (WEB_DIST / "mediapipe").exists():
    app.mount("/mediapipe", StaticFiles(directory=WEB_DIST / "mediapipe"), name="mediapipe")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str, request: Request):  # noqa: ARG001
    if path.startswith("api/"):
        raise HTTPException(404)
    f = WEB_DIST / path
    if path and f.is_file() and WEB_DIST in f.resolve().parents:
        return FileResponse(f)
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return HTMLResponse("<h1>Website not built</h1><p>Run <code>npm run build</code> in the web folder.</p>",
                        status_code=503)
