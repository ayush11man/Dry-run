"""The interviewer's brain: question generation and answer evaluation (Gemini).

To save the free-tier daily quota, a whole interview uses only TWO API calls:
  1. generate all questions at the start
  2. evaluate all answers together at the end

If there is no API key, no internet, or the quota is used up, it falls back
to an offline question bank and a simple keyword-based evaluation, so the
demo never breaks. Reports clearly say which mode was used.
"""
import json
import random
import re
import time

from . import config

INTERVIEW_TYPES = {
    "hr": "HR / general (motivation, strengths, career goals, fit)",
    "behavioural": "Behavioural (past situations; expects STAR: Situation, Task, Action, Result)",
    "technical": "Technical (concepts and problem solving for the role)",
    "mixed": "Mixed (a balance of HR, behavioural and technical)",
}

QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "category": {"type": "string", "enum": ["hr", "behavioural", "technical"]},
                    "key_points": {"type": "array", "items": {"type": "string"},
                                   "description": "3-5 points a strong answer should cover"},
                },
                "required": ["question", "category", "key_points"],
            },
        }
    },
    "required": ["questions"],
}

SCORE = {"type": "integer", "minimum": 0, "maximum": 10}
EVAL_SCHEMA = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "relevance": SCORE, "correctness": SCORE, "structure": SCORE,
                    "depth": SCORE, "clarity": SCORE, "overall": SCORE,
                    "strengths": {"type": "array", "items": {"type": "string"}},
                    "improvements": {"type": "array", "items": {"type": "string"}},
                    "better_answer": {"type": "string",
                                      "description": "A concise model answer (4-6 sentences)"},
                },
                "required": ["relevance", "correctness", "structure", "depth", "clarity",
                             "overall", "strengths", "improvements", "better_answer"],
            },
        },
        "summary": {"type": "string"},
        "top_tips": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answers", "summary", "top_tips"],
}


class LLMError(RuntimeError):
    pass


def available():
    return bool(config.GEMINI_API_KEY)


def _parse_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _call(prompt, schema):
    if not available():
        raise LLMError("No GEMINI_API_KEY in .env")
    from google import genai
    client = genai.Client(api_key=config.GEMINI_API_KEY)
    errors = []
    for model in dict.fromkeys([config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL]):
        for cfg in ({"response_mime_type": "application/json", "response_json_schema": schema,
                     "temperature": 0.4},
                    {"response_mime_type": "application/json", "temperature": 0.4}):
            for attempt in range(2):
                try:
                    r = client.models.generate_content(model=model, contents=prompt, config=cfg)
                    data = _parse_json(r.text)
                    data["_model"] = model
                    return data
                except Exception as e:  # noqa: BLE001
                    msg = str(e)
                    errors.append(f"{model}: {msg[:160]}")
                    busy = any(k in msg for k in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                    if busy and attempt == 0:
                        time.sleep(4)
                        continue
                    break
            if errors and any(k in errors[-1] for k in ("404", "NOT_FOUND", "429", "RESOURCE_EXHAUSTED")):
                break   # model missing or out of quota -> try the fallback model
    raise LLMError("Gemini failed:\n  " + "\n  ".join(errors[-4:]))


# ----------------------------------------------------------------------
def generate_questions(role, interview_type, difficulty, n, background=""):
    prompt = f"""You are an experienced interviewer at a top company, interviewing a candidate
for the role of "{role}". Interview type: {INTERVIEW_TYPES.get(interview_type, interview_type)}.
Difficulty: {difficulty}. {('Candidate background: ' + background) if background else ''}

Write exactly {n} interview questions to be ASKED ALOUD in a video interview:
- one clear question each (no multi-part lists), answerable in 1-2 minutes of speaking
- no coding-on-paper questions; technical questions should be explainable verbally
- start with an easier opener, then increase difficulty
- for each, list 3-5 key points a strong answer should cover
Return JSON only."""
    data = _call(prompt, QUESTION_SCHEMA)
    qs = [q for q in data.get("questions", []) if q.get("question")]
    if not qs:
        raise LLMError("Gemini returned no questions")
    return qs[:n]


def evaluate(role, interview_type, difficulty, items):
    """items: list of {question, key_points, transcript, delivery} -> evaluation dict."""
    blocks = []
    for i, it in enumerate(items, 1):
        blocks.append(
            f"Q{i}: {it['question']}\nKey points expected: {'; '.join(it.get('key_points', []))}\n"
            f"Candidate's spoken answer (speech-to-text, may contain small transcription errors):\n"
            f"\"\"\"{it['transcript'] or '[no answer / silence]'}\"\"\"\n"
            f"Delivery facts: {it.get('delivery', '')}")
    prompt = f"""You are a strict but fair interview coach. Role: "{role}".
Interview type: {INTERVIEW_TYPES.get(interview_type, interview_type)}. Difficulty: {difficulty}.

Evaluate each answer on the CONTENT only (0-10 integers):
relevance (answers the question asked), correctness (facts/technical accuracy),
structure (logical order; STAR for behavioural), depth (examples, specifics),
clarity (easy to follow), overall (your holistic content score).
Scoring guide: 0-2 no/irrelevant answer, 3-4 weak, 5-6 acceptable, 7-8 good, 9-10 excellent.
Ignore filler words and transcription glitches when judging content.
Give 1-3 specific strengths and 1-3 specific improvements per answer, and a concise
better answer the candidate could have given. Then a 3-4 sentence overall summary and
3 top tips (you may use the delivery facts for the tips). Answers must be in the same order.

{chr(10).join(blocks)}

Return JSON only."""
    data = _call(prompt, EVAL_SCHEMA)
    if len(data.get("answers", [])) != len(items):
        raise LLMError("Gemini returned a different number of evaluations than answers")
    data["mode"] = f"Gemini ({data.pop('_model', config.GEMINI_MODEL)})"
    return data


# ----------------------------------------------------------------------
# Offline fallback
# ----------------------------------------------------------------------
def _bank():
    return json.loads(config.QUESTION_BANK.read_text(encoding="utf-8"))


def offline_questions(interview_type, n, seed=None):
    bank = _bank()
    rng = random.Random(seed)
    cats = ["hr", "behavioural", "technical"] if interview_type == "mixed" else [interview_type]
    pools = {c: rng.sample(bank[c], len(bank[c])) for c in cats}
    out, i = [], 0
    while len(out) < n and any(pools.values()):
        c = cats[i % len(cats)]
        if pools[c]:
            q = pools[c].pop()
            out.append({"question": q["question"], "category": c, "key_points": q["key_points"],
                        "keywords": q.get("keywords", [])})
        i += 1
    return out


def offline_evaluate(items):
    """Rough content estimate: coverage of expected keywords + answer length."""
    answers = []
    for it in items:
        text = (it.get("transcript") or "").lower()
        words = len(text.split())
        kws = it.get("keywords") or [w for kp in it.get("key_points", []) for w in kp.lower().split()
                                     if len(w) > 5]
        kws = list(dict.fromkeys(kws))
        hit = [k for k in kws if k.lower() in text]
        coverage = len(hit) / len(kws) if kws else 0.5
        length = min(words / 120, 1.0)
        base = 0 if words < 8 else round(2 + 5 * coverage + 3 * length)
        base = max(0, min(10, base))
        missing = [k for k in kws if k not in hit][:3]
        answers.append({
            "relevance": base, "correctness": base, "structure": max(0, base - 1),
            "depth": round(base * (0.6 + 0.4 * length)), "clarity": base, "overall": base,
            "strengths": [f"Mentioned: {', '.join(hit[:3])}"] if hit else [],
            "improvements": ([f"Consider covering: {', '.join(missing)}"] if missing else []) +
                            (["Give a longer answer with a concrete example"] if words < 60 else []),
            "better_answer": "A strong answer would cover: " + "; ".join(it.get("key_points", [])),
        })
    return {"answers": answers, "mode": "offline estimate (keyword coverage, no AI evaluation)",
            "summary": "Evaluated offline by keyword coverage and answer length. Add a Gemini API "
                       "key for real AI feedback.",
            "top_tips": ["Cover the key points listed for each question",
                         "Use a concrete example from a project or internship",
                         "Aim for 60-120 seconds per answer"]}
