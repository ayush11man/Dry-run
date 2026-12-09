"""All settings in one place: paths, model files, thresholds and score weights."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
SESSIONS_DIR = ROOT / "sessions"
DATA_DIR = ROOT / "data"
QUESTION_BANK = DATA_DIR / "question_bank.json"


def _load_env():
    """Read KEY=VALUE lines from .env (simple, no extra library needed)."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

# ---------------- LLM (Gemini) ----------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_FALLBACK_MODEL = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

# ---------------- Speech-to-text (Whisper) ----------------
# tiny.en / base.en / small.en  (bigger = more accurate, slower). small.en handles
# Indian English accents noticeably better if your laptop is fast enough.
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base.en")
SAMPLE_RATE = 16000

# ---------------- Vision models (MediaPipe, auto-downloaded) ----------------
FACE_MODEL = MODELS_DIR / "face_landmarker.task"
FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/latest/face_landmarker.task")
POSE_MODEL = MODELS_DIR / "pose_landmarker_lite.task"
POSE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
                  "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
VISION_WIDTH = 640            # frames are resized to this width for analysis (speed)

# ---------------- Behaviour thresholds ----------------
EYE_YAW_LIMIT = 15.0          # degrees left/right from your calibrated "looking at camera"
EYE_PITCH_LIMIT = 12.0        # degrees up/down
GAZE_AWAY_LIMIT = 0.45        # eye-direction blendshape level that counts as looking away
BLINK_LIMIT = 0.5             # eye-closed blendshape level
SMILE_LIMIT = 0.35
SHOULDER_TILT_LIMIT = 8.0     # degrees
SLOUCH_RATIO = 0.85           # neck height must stay >= 85% of calibrated upright posture
LOOK_AWAY_EVENT_SEC = 2.0     # looking away longer than this = one "look-away event"

PAUSE_SEC = 1.0               # gap between words counted as a pause
LONG_PAUSE_SEC = 2.5
IDEAL_WPM = (120, 160)        # comfortable interview speaking pace
FILLER_WORDS = {"um", "umm", "uh", "uhh", "uhm", "er", "erm", "ah", "ahh", "hmm", "mm", "mhm"}
CRUTCH_PHRASES = ["you know", "i mean", "basically", "actually", "kind of", "sort of", "like"]

# ---------------- Score weights (overall = weighted sum of the four areas) ----------------
WEIGHTS = {"content": 0.45, "communication": 0.20, "confidence": 0.20, "body_language": 0.15}

# ---------------- Interview flow ----------------
MAX_ANSWER_SEC = 120
CALIBRATION_SEC = 3.0


def ensure_dirs():
    for d in (MODELS_DIR, SESSIONS_DIR, DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)
