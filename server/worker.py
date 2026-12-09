"""Background jobs: transcribe each answer as it arrives, then evaluate the interview.

Speech-to-text is CPU heavy, so answers go through a small queue
(TRANSCRIBE_WORKERS threads, default 1). Evaluation runs in its own pool so a
finished interview never waits behind someone else's transcription.
"""
import concurrent.futures as cf
import os
import shutil
import time
import traceback

from core import config, scoring, session, speech, vision
from core.audio import load_audio

from . import store

TRANSCRIBE_WORKERS = int(os.environ.get("TRANSCRIBE_WORKERS", "1"))
KEEP_AUDIO = os.environ.get("KEEP_AUDIO", "0") == "1"

transcribe_pool = cf.ThreadPoolExecutor(max_workers=TRANSCRIBE_WORKERS, thread_name_prefix="stt")
evaluate_pool = cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix="eval")
status = {"whisper_ready": False, "whisper_error": None}


def preload():
    def run():
        try:
            speech.get_model()
            status["whisper_ready"] = True
        except Exception as e:  # noqa: BLE001
            status["whisper_error"] = str(e)[:300]
    transcribe_pool.submit(run)


def audio_dir(interview_id):
    return config.SESSIONS_DIR / "web" / interview_id


def process_answer(interview_id, index, audio_path, frames, duration):
    """Runs in the transcription pool."""
    rec = store.get(interview_id)
    if rec is None:
        return
    base = rec.get("baseline") or {}
    q = rec["questions"][index]
    answer = {"question": q["question"], "category": q.get("category"),
              "key_points": q.get("key_points", []), "keywords": q.get("keywords", []),
              "duration_sec": round(duration, 1), "status": "processing"}
    try:
        answer["vision"] = vision.summarize(frames, base) if frames else {"frames": 0}
    except Exception as e:  # noqa: BLE001
        answer["vision"] = {"frames": 0, "error": str(e)[:200]}
    try:
        audio = load_audio(audio_path)
        sp = speech.analyze(audio)
        sp.pop("words_raw", None)
        answer["speech"] = sp
        answer["status"] = "done"
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        answer["speech"] = {"transcript": "", "words": [],
                            "metrics": {"audio_sec": round(duration, 1), "word_count": 0, "no_speech": True}}
        answer["status"] = "done"
        answer["speech_error"] = f"Speech analysis failed: {str(e)[:200]}"
    finally:
        if not KEEP_AUDIO:
            try:
                os.remove(audio_path)
            except OSError:
                pass
    store.set_answer(interview_id, index, answer)


def finish(interview_id, timeout=900):
    """Runs in the evaluation pool: wait for transcriptions, then evaluate and score."""
    try:
        t0 = time.time()
        while True:
            rec = store.get(interview_id)
            pending = [a for a in rec["answers"] if a is not None and a.get("status") != "done"]
            if not pending:
                break
            if time.time() - t0 > timeout:
                raise TimeoutError("Transcription took too long")
            time.sleep(1.0)
        answers = [a for a in rec["answers"] if a is not None]
        if not answers:
            store.update(interview_id, status="failed", error="No answers were recorded.")
            return
        meta = rec["meta"]
        evaluation = session.evaluate_answers(meta, answers, log=lambda m: print(f"[{interview_id}] {m}"))
        result = {"evaluation": {k: v for k, v in evaluation.items() if k != "answers"},
                  "answers": answers,
                  "scores": scoring.score_session([a["result"] for a in answers]),
                  "finished": time.time()}
        store.update(interview_id, status="done", result=result)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        store.update(interview_id, status="failed", error=str(e)[:500])
    finally:
        if not KEEP_AUDIO:
            shutil.rmtree(audio_dir(interview_id), ignore_errors=True)
