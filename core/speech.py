"""Verbal analysis: what was said (Whisper speech-to-text) and how it was said
(pace, pauses, filler words, voice variation, clarity).

Whisper normally "cleans up" speech and drops um/uh. Giving it an initial
prompt that itself contains fillers makes it write them down, which is
exactly what we need to count them.
"""
import re

import numpy as np

from . import config

_model = None
FILLER_PROMPT = "Umm, let me think like, hmm... Okay, so, uh, here's what I, like, think."


def get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


def transcribe(audio):
    """audio: float32 mono 16 kHz. Returns (text, words) with word timings in seconds."""
    if audio is None or len(audio) < config.SAMPLE_RATE * 0.5:
        return "", []
    segments, _ = get_model().transcribe(
        audio, language="en", word_timestamps=True, vad_filter=True,
        initial_prompt=FILLER_PROMPT, condition_on_previous_text=False, beam_size=5)
    words = []
    for seg in segments:
        for w in seg.words or []:
            words.append({"word": w.word.strip(), "start": round(w.start, 2),
                          "end": round(w.end, 2), "prob": round(w.probability, 3)})
    text = " ".join(w["word"] for w in words).strip()
    return text, words


def _norm(w):
    return re.sub(r"[^a-z']", "", w.lower())


def _pitch_track(audio, sr, frame=0.04, hop=0.02, fmin=70, fmax=400):
    """Simple autocorrelation pitch tracker. Returns (pitches_hz, rms_db_per_frame)."""
    n, h = int(frame * sr), int(hop * sr)
    pitches, levels = [], []
    lag_min, lag_max = int(sr / fmax), int(sr / fmin)
    for i in range(0, max(len(audio) - n, 0), h):
        x = audio[i:i + n].astype(np.float64)
        rms = np.sqrt(np.mean(x ** 2)) + 1e-9
        levels.append(20 * np.log10(rms))
        x = x - x.mean()
        ac = np.correlate(x, x, mode="full")[n - 1:]
        if ac[0] <= 0 or lag_max >= len(ac):
            pitches.append(None)
            continue
        seg = ac[lag_min:lag_max]
        k = int(np.argmax(seg)) + lag_min
        pitches.append(sr / k if ac[k] / ac[0] > 0.45 else None)
    return pitches, np.array(levels)


def analyze_voice(audio, sr=config.SAMPLE_RATE):
    if audio is None or len(audio) < sr:
        return {}
    pitches, levels = _pitch_track(audio, sr)
    noise = np.percentile(levels, 10)
    voiced = levels > noise + 10                      # frames clearly above background noise
    f0 = np.array([p for p, v in zip(pitches, voiced) if v and p])
    out = {"volume_db": round(float(np.mean(levels[voiced])), 1) if voiced.any() else None,
           "volume_variation_db": round(float(np.std(levels[voiced])), 1) if voiced.any() else None}
    if len(f0) > 10:
        semis = 12 * np.log2(f0 / np.median(f0))
        out["pitch_hz"] = round(float(np.median(f0)), 1)
        out["pitch_variation_st"] = round(float(np.std(semis)), 2)   # < 1.5 semitones is flagged as monotone (see scoring.flags)
    return out


def analyze_speech(words, audio_duration):
    """Delivery metrics from Whisper's word timings."""
    m = {"audio_sec": round(audio_duration, 1), "word_count": 0}
    if not words:
        m["no_speech"] = True
        return m
    tokens = [_norm(w["word"]) for w in words]
    spoken = [t for t in tokens if t and t not in config.FILLER_WORDS]
    start, end = words[0]["start"], words[-1]["end"]
    speak_sec = max(end - start, 1e-6)

    gaps = [words[i + 1]["start"] - words[i]["end"] for i in range(len(words) - 1)]
    pauses = [g for g in gaps if g >= config.PAUSE_SEC]
    fillers = [t for t in tokens if t in config.FILLER_WORDS]
    text = " " + " ".join(tokens) + " "
    crutch = {p: text.count(f" {p} ") for p in config.CRUTCH_PHRASES}
    crutch = {p: c for p, c in crutch.items() if c}
    repeats = sum(1 for a, b in zip(tokens, tokens[1:]) if a and a == b and a not in config.FILLER_WORDS)
    minutes = speak_sec / 60

    m.update({
        "word_count": len(spoken),
        "speaking_sec": round(speak_sec, 1),
        "response_delay_sec": round(start, 1),
        "wpm": round(len(spoken) / minutes, 1),
        "pauses": len(pauses),
        "long_pauses": sum(1 for g in pauses if g >= config.LONG_PAUSE_SEC),
        "longest_pause_sec": round(max(gaps), 1) if gaps else 0.0,
        "pauses_per_min": round(len(pauses) / minutes, 1),
        "fillers": len(fillers),
        "fillers_per_min": round(len(fillers) / minutes, 1),
        "filler_list": sorted(set(fillers)),
        "crutch_words": crutch,
        "crutch_per_min": round(sum(crutch.values()) / minutes, 1),
        "repetitions": repeats,
        "clarity": round(float(np.mean([w["prob"] for w in words])) * 100, 1),
    })
    return m


def analyze(audio, sr=config.SAMPLE_RATE):
    """Full verbal analysis of one answer."""
    text, words = transcribe(audio)
    metrics = analyze_speech(words, len(audio) / sr if audio is not None else 0)
    metrics.update(analyze_voice(audio, sr))
    return {"transcript": text, "words": words, "metrics": metrics}
