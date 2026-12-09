"""Builds a self-contained HTML feedback report (opens in any browser, prints to PDF)."""
import html
import re

from . import config
from .scoring import grade

COLOURS = {"Excellent": "#1a7f37", "Good": "#2f81f7", "Fair": "#bf8700", "Needs work": "#d1242f",
           "Poor": "#a40e26", "-": "#888"}
AREAS = [("content", "Content"), ("communication", "Communication"),
         ("confidence", "Confidence"), ("body_language", "Body language")]


def _e(x):
    return html.escape(str(x)) if x is not None else "-"


def _bar(score, width=220):
    if score is None:
        return '<span class="muted">not measured</span>'
    c = COLOURS[grade(score)]
    return (f'<svg width="{width}" height="12" role="img" aria-label="{score:.0f} out of 100">'
            f'<rect width="{width}" height="12" rx="6" fill="#eaeef2"/>'
            f'<rect width="{width * score / 100:.1f}" height="12" rx="6" fill="{c}"/></svg>')


def _timeline(values, width=520, height=60):
    pts = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(pts) < 2:
        return '<span class="muted">not enough data</span>'
    n = max(len(values) - 1, 1)
    xy = " ".join(f"{i / n * width:.1f},{height - v * (height - 6) - 3:.1f}" for i, v in pts)
    return (f'<svg width="{width}" height="{height + 16}" role="img" aria-label="Eye contact over time">'
            f'<rect width="{width}" height="{height}" fill="#f6f8fa" rx="4"/>'
            f'<polyline points="{xy}" fill="none" stroke="#2f81f7" stroke-width="2"/>'
            f'<text x="0" y="{height + 13}" font-size="11" fill="#57606a">0 s</text>'
            f'<text x="{width}" y="{height + 13}" font-size="11" fill="#57606a" text-anchor="end">'
            f'{len(values)} s</text></svg>')


def _highlight(text):
    t = _e(text)
    pat = r"\b(" + "|".join(sorted(config.FILLER_WORDS, key=len, reverse=True)) + r")\b"
    return re.sub(pat, r'<mark>\1</mark>', t, flags=re.I)


def _metric_rows(rows):
    out = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in rows if v is not None)
    return out or '<tr><td class="muted">Not measured</td></tr>'


def build(session):
    s = session
    sc = s["scores"]
    g = grade(sc.get("overall"))
    area_rows = "".join(
        f'<tr><td>{label}</td><td>{_bar(sc.get(k))}</td><td class="num">'
        f'{"-" if sc.get(k) is None else f"{sc[k]:.0f}"}</td><td>{grade(sc.get(k))}</td></tr>'
        for k, label in AREAS)
    tips = "".join(f"<li>{_e(t)}</li>" for t in s["evaluation"].get("top_tips", []))

    cards = []
    for i, a in enumerate(s["answers"], 1):
        ev, sp, vi, res = a["evaluation"], a["speech"]["metrics"], a["vision"], a["result"]
        def fmt(v):
            return "-" if v is None else f"{v:.0f}"
        ascores = "".join(f'<span class="chip">{label}: <b>{fmt(res["scores"].get(k))}</b></span>'
                          for k, label in AREAS)
        content_rows = _metric_rows([("Relevance", ev.get("relevance")), ("Correctness", ev.get("correctness")),
                                     ("Structure", ev.get("structure")), ("Depth", ev.get("depth")),
                                     ("Clarity", ev.get("clarity"))])
        speech_rows = _metric_rows([
            ("Speaking pace", f"{sp['wpm']:.0f} words/min" if sp.get("wpm") else None),
            ("Time to start answering", f"{sp['response_delay_sec']} s" if sp.get("response_delay_sec") is not None else None),
            ("Filler sounds", f"{sp['fillers']} ({sp['fillers_per_min']}/min)" if "fillers" in sp else None),
            ("Crutch words", ", ".join(f"{k} x{v}" for k, v in sp.get("crutch_words", {}).items()) or None),
            ("Pauses (> 1 s)", f"{sp['pauses']} (longest {sp['longest_pause_sec']} s)" if "pauses" in sp else None),
            ("Speech clarity", f"{sp['clarity']}%" if sp.get("clarity") else None),
            ("Voice variation", f"{sp['pitch_variation_st']} semitones" if sp.get("pitch_variation_st") else None),
        ])
        vision_rows = _metric_rows([
            ("Eye contact", f"{vi['eye_contact_pct']}%" if vi.get("eye_contact_pct") is not None else None),
            ("Look-away events (> 2 s)", vi.get("look_away_events")),
            ("Good posture", f"{vi['posture_good_pct']}%" if vi.get("posture_good_pct") is not None else None),
            ("Smiling", f"{vi['smile_pct']}%" if vi.get("smile_pct") is not None else None),
            ("Blink rate", f"{vi['blinks_per_min']}/min" if vi.get("blinks_per_min") is not None else None),
            ("Head movement", f"{vi['head_movement_deg']} deg" if vi.get("head_movement_deg") is not None else None),
            ("Fidgeting level", vi.get("fidget_level")),
            ("Face visible", f"{vi['face_visible_pct']}%" if vi.get("face_visible_pct") is not None else None),
        ])
        flags = "".join(f"<li>{_e(f)}</li>" for f in res["flags"]) or "<li>No issues detected</li>"
        strengths = "".join(f"<li>{_e(x)}</li>" for x in ev.get("strengths", [])) or "<li>-</li>"
        improve = "".join(f"<li>{_e(x)}</li>" for x in ev.get("improvements", [])) or "<li>-</li>"
        cards.append(f"""
<section class="card">
  <h2>Q{i}. {_e(a['question'])}</h2>
  <div class="chips"><span class="chip big">Score <b>{res['scores']['overall'] or 0:.0f}</b>/100</span>{ascores}</div>
  <h3>Your answer</h3>
  <p class="transcript">{_highlight(a['speech']['transcript']) or '<span class="muted">No speech detected</span>'}</p>
  <div class="grid">
    <div><h3>Strengths</h3><ul>{strengths}</ul></div>
    <div><h3>Improve</h3><ul>{improve}</ul></div>
  </div>
  <details><summary>A stronger answer</summary><p>{_e(ev.get('better_answer'))}</p></details>
  <div class="grid three">
    <div><h3>Content (0-10)</h3><table>{content_rows}</table></div>
    <div><h3>Voice and speech</h3><table>{speech_rows}</table></div>
    <div><h3>Body language</h3><table>{vision_rows}</table></div>
  </div>
  <h3>Eye contact over time</h3>{_timeline(vi.get('eye_contact_timeline') or [])}
  <h3>Notes</h3><ul class="flags">{flags}</ul>
</section>""")

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Interview report - {_e(s['role'])}</title>
<style>
 body{{font-family:Segoe UI,system-ui,Arial,sans-serif;color:#1f2328;background:#f6f8fa;margin:0}}
 main{{max-width:980px;margin:0 auto;padding:24px}}
 header{{background:#fff;border:1px solid #d0d7de;border-radius:12px;padding:24px;margin-bottom:16px}}
 h1{{margin:0 0 4px;font-size:26px}} h2{{font-size:19px;margin:0 0 10px}} h3{{font-size:14px;margin:16px 0 6px;color:#57606a;text-transform:uppercase;letter-spacing:.03em}}
 .muted{{color:#8c959f}} .num{{text-align:right;font-weight:600;width:40px}}
 .score{{display:flex;gap:28px;align-items:center;flex-wrap:wrap;margin-top:16px}}
 .big{{font-size:54px;font-weight:700;line-height:1}} .grade{{font-size:18px;font-weight:600;color:{COLOURS[g]}}}
 table{{border-collapse:collapse;width:100%}} td{{padding:5px 8px;border-bottom:1px solid #eaeef2;font-size:14px;vertical-align:middle}}
 .card{{background:#fff;border:1px solid #d0d7de;border-radius:12px;padding:22px;margin-bottom:16px;break-inside:avoid}}
 .chips{{display:flex;gap:8px;flex-wrap:wrap}} .chip{{background:#eaeef2;border-radius:20px;padding:4px 12px;font-size:13px}}
 .chip.big{{background:#ddf4ff}} .transcript{{background:#f6f8fa;padding:12px;border-radius:8px;line-height:1.6}}
 mark{{background:#fff8c5;padding:0 2px;border-radius:3px}}
 .grid{{display:grid;grid-template-columns:1fr 1fr;gap:16px}} .grid.three{{grid-template-columns:1fr 1fr 1fr}}
 @media(max-width:760px){{.grid,.grid.three{{grid-template-columns:1fr}}}}
 details{{margin-top:10px}} summary{{cursor:pointer;font-weight:600;color:#0969da}}
 .flags li{{margin:3px 0}} footer{{color:#8c959f;font-size:12px;text-align:center;margin:20px 0}}
</style></head><body><main>
<header>
  <h1>Interview feedback report</h1>
  <div class="muted">{_e(s['role'])} &middot; {_e(s['interview_type'].title())} interview &middot; {_e(s['difficulty'])} &middot; {_e(s['started'])}</div>
  <div class="score">
    <div><div class="big">{sc.get('overall') or 0:.0f}</div><div class="grade">{g}</div><div class="muted">overall / 100</div></div>
    <table style="max-width:560px">{area_rows}</table>
  </div>
  <h3>Summary</h3><p>{_e(s['evaluation'].get('summary'))}</p>
  <h3>Top tips</h3><ul>{tips}</ul>
</header>
{''.join(cards)}
<footer>Content evaluated by: {_e(s['evaluation'].get('mode'))} &middot; Speech: Whisper ({_e(config.WHISPER_MODEL)})
 &middot; Vision: MediaPipe Face + Pose Landmarker &middot; Overall = {', '.join(f'{int(w * 100)}% {k.replace("_", " ")}' for k, w in config.WEIGHTS.items())}</footer>
</main></body></html>"""
