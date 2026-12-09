"""Fusion of all AI signals into four scores (0-100) plus an overall score.

  Content        <- LLM evaluation of the transcript
  Communication  <- pace, fillers, pauses, clarity, voice variety
  Confidence     <- eye contact, response delay, fillers, steadiness, look-aways
  Body language  <- posture, eye contact, fidgeting, smiling

Every sub-score is a simple, explainable curve (e.g. pace is ideal at
120-160 words/min and falls off outside that range). The thresholds are a
starting point; Phase 4 tunes them against human ratings.
"""
from . import config


def _up(x, bad, good):
    """0 at/below `bad`, 100 at/above `good`."""
    if x is None:
        return None
    return max(0.0, min(100.0, (x - bad) / (good - bad) * 100))


def _down(x, good, bad):
    """100 at/below `good`, 0 at/above `bad`."""
    if x is None:
        return None
    return max(0.0, min(100.0, (bad - x) / (bad - good) * 100))


def _band(x, lo, hi, zero_lo, zero_hi):
    """100 inside [lo, hi], falling to 0 at zero_lo / zero_hi."""
    if x is None:
        return None
    if x < lo:
        return _up(x, zero_lo, lo)
    if x > hi:
        return _down(x, hi, zero_hi)
    return 100.0


def _combine(parts):
    """Weighted average of the parts that could be measured."""
    got = [(s, w) for s, w in parts.values() if s is not None]
    if not got:
        return None
    return round(sum(s * w for s, w in got) / sum(w for _, w in got), 1)


def score_answer(evaluation, speech, vision):
    sp, vi = speech or {}, vision or {}
    no_speech = sp.get("no_speech") or sp.get("word_count", 0) < 5
    look_rate = None
    if vi.get("duration_sec"):
        look_rate = vi.get("look_away_events", 0) / (vi["duration_sec"] / 60)

    comm = {
        "pace": (_band(sp.get("wpm"), *config.IDEAL_WPM, 60, 220), 0.25),
        "fillers": (_down(sp.get("fillers_per_min"), 2, 12), 0.25),
        "pauses": (_down(sp.get("pauses_per_min"), 4, 15), 0.15),
        "clarity": (_up(sp.get("clarity"), 55, 85), 0.15),
        "voice_variety": (_band(sp.get("pitch_variation_st"), 2, 6, 0.5, 10), 0.10),
        "crutch_words": (_down(sp.get("crutch_per_min"), 2, 10), 0.10),
    }
    conf = {
        "eye_contact": (_up(vi.get("eye_contact_pct"), 30, 80), 0.35),
        "response_delay": (_down(sp.get("response_delay_sec"), 2, 8), 0.15),
        "fillers": (_down(sp.get("fillers_per_min"), 2, 12), 0.15),
        "look_aways": (_down(look_rate, 1, 6), 0.15),
        "head_steadiness": (_down(vi.get("head_movement_deg"), 4, 15), 0.10),
        "voice_steadiness": (_down(sp.get("volume_variation_db"), 6, 14), 0.10),
    }
    body = {
        "posture": (_up(vi.get("posture_good_pct"), 40, 90), 0.40),
        "eye_contact": (_up(vi.get("eye_contact_pct"), 30, 80), 0.25),
        "stillness": (_down(vi.get("fidget_level"), 1.0, 4.0), 0.20),
        "smile": (_up(vi.get("smile_pct"), 0, 20), 0.15),
    }
    scores = {
        "content": round((evaluation or {}).get("overall", 0) * 10, 1),
        "communication": 0.0 if no_speech else _combine(comm),
        "confidence": _combine(conf) if not no_speech else round((_combine(conf) or 0) * 0.5, 1),
        "body_language": _combine(body),
    }
    scores["overall"] = overall(scores)
    breakdown = {name: {k: (round(s, 1) if s is not None else None) for k, (s, _) in grp.items()}
                 for name, grp in (("communication", comm), ("confidence", conf), ("body_language", body))}
    return {"scores": scores, "breakdown": breakdown, "flags": flags(sp, vi)}


def overall(scores):
    got = [(scores[k], w) for k, w in config.WEIGHTS.items() if scores.get(k) is not None]
    return round(sum(s * w for s, w in got) / sum(w for _, w in got), 1) if got else None


def flags(sp, vi):
    f = []
    if sp.get("no_speech") or sp.get("word_count", 0) < 5:
        f.append("No clear answer was heard - check your microphone or speak louder")
    wpm = sp.get("wpm")
    if wpm and wpm > 180:
        f.append(f"Speaking fast ({wpm:.0f} words/min) - slow down a little")
    elif wpm and wpm < 100 and sp.get("word_count", 0) >= 5:
        f.append(f"Speaking slowly ({wpm:.0f} words/min)")
    if (sp.get("fillers_per_min") or 0) > 6:
        f.append(f"Many filler sounds ({sp['fillers']}x: {', '.join(sp.get('filler_list', []))})")
    if (sp.get("long_pauses") or 0) >= 2:
        f.append(f"{sp['long_pauses']} long pauses (over {config.LONG_PAUSE_SEC:.1f} s)")
    if (sp.get("pitch_variation_st") or 99) < 1.5:
        f.append("Voice sounds monotone - vary your tone to sound engaged")
    if vi.get("face_visible_pct") is not None and vi["face_visible_pct"] < 80:
        f.append(f"Face not visible for {100 - vi['face_visible_pct']:.0f}% of the answer")
    if (vi.get("multiple_faces_pct") or 0) > 5:
        f.append("Another person appeared in the frame")
    if vi.get("eye_contact_pct") is not None and vi["eye_contact_pct"] < 40:
        f.append(f"Low eye contact ({vi['eye_contact_pct']:.0f}%) - look at the camera more")
    if (vi.get("looking_down_pct") or 0) > 30:
        f.append("Often looking down (reading notes?)")
    if (vi.get("blinks_per_min") or 0) > 35:
        f.append(f"High blink rate ({vi['blinks_per_min']:.0f}/min) - can signal nervousness")
    if vi.get("posture_good_pct") is not None and vi["posture_good_pct"] < 50:
        f.append("Posture: slouching or leaning for much of the answer")
    if (vi.get("fidget_level") or 0) > 4:
        f.append("A lot of body movement / fidgeting")
    return f


def score_session(answer_results):
    """Average the per-answer area scores into session scores."""
    keys = ("content", "communication", "confidence", "body_language")
    out = {}
    for k in keys:
        vals = [a["scores"][k] for a in answer_results if a["scores"].get(k) is not None]
        out[k] = round(sum(vals) / len(vals), 1) if vals else None
    out["overall"] = overall(out)
    return out


def grade(score):
    if score is None:
        return "-"
    for limit, label in ((85, "Excellent"), (70, "Good"), (55, "Fair"), (40, "Needs work")):
        if score >= limit:
            return label
    return "Poor"
