"""Glue: turns recorded answers into a finished, scored, saved interview session.

Used by both the live interview (1_run_interview.py) and the video analyser
(2_analyze_video.py), and later by the website backend.
"""
import json
import time
import webbrowser

from . import config, llm, report, scoring


def delivery_summary(sp, vi):
    """One-line facts the LLM can use for its tips."""
    bits = []
    if sp.get("wpm"):
        bits.append(f"{sp['wpm']:.0f} wpm")
    if "fillers" in sp:
        bits.append(f"{sp['fillers']} fillers")
    if sp.get("long_pauses"):
        bits.append(f"{sp['long_pauses']} long pauses")
    if vi.get("eye_contact_pct") is not None:
        bits.append(f"eye contact {vi['eye_contact_pct']:.0f}%")
    if vi.get("posture_good_pct") is not None:
        bits.append(f"good posture {vi['posture_good_pct']:.0f}%")
    return ", ".join(bits)


def evaluate_answers(meta, answers, log=print):
    """answers: list of dicts with question, key_points, speech, vision."""
    items = [{"question": a["question"], "key_points": a.get("key_points", []),
              "keywords": a.get("keywords", []), "transcript": a["speech"]["transcript"],
              "delivery": delivery_summary(a["speech"]["metrics"], a["vision"])} for a in answers]
    evaluation = None
    if llm.available():
        try:
            evaluation = llm.evaluate(meta["role"], meta["interview_type"], meta["difficulty"], items)
        except llm.LLMError as e:
            log(f"AI evaluation failed, using offline estimate.\n{e}")
    if evaluation is None:
        evaluation = llm.offline_evaluate(items)
    for a, ev in zip(answers, evaluation["answers"]):
        a["evaluation"] = ev
        a["result"] = scoring.score_answer(ev, a["speech"]["metrics"], a["vision"])
    return evaluation


def finish(meta, answers, folder, log=print, open_report=True):
    evaluation = evaluate_answers(meta, answers, log)
    session = dict(meta)
    session["evaluation"] = {k: v for k, v in evaluation.items() if k != "answers"}
    session["answers"] = answers
    session["scores"] = scoring.score_session([a["result"] for a in answers])
    session["finished"] = time.strftime("%Y-%m-%d %H:%M")

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "session.json").write_text(json.dumps(session, indent=2, default=str), encoding="utf-8")
    path = folder / "report.html"
    path.write_text(report.build(session), encoding="utf-8")
    if open_report:
        webbrowser.open(path.resolve().as_uri())
    return session, path


def new_session_folder(tag="interview"):
    config.ensure_dirs()
    return config.SESSIONS_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{tag}"
