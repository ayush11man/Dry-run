# Dry Run: AI Video Mock Interviewer
### with Real-Time Verbal and Non-Verbal Behaviour Analysis

AI Mini Project, Dept. of CSE, Sir MVIT (2026-27).

**Website (Phase 3):** after the setup below, run `python 3_run_web.py` and the site opens at http://localhost:8000. Pick a role, answer on camera, and get your answers back marked up in red pen. See **DEPLOY.md** for putting it online.

**Desktop version (Phase 1):** the same AI core as a desktop window (`1_run_interview.py`).

An AI interviewer asks questions out loud. You answer on webcam, and four AI components analyse **what** you said and **how** you said it. At the end you get a scored feedback report.

```
             ┌─────────────── during each answer ───────────────┐
 Webcam ───► │ FACE  (MediaPipe Face Landmarker)                │
             │   eye contact, look-aways, blinks, smile,        │
             │   head movement, extra person in frame           │
             │ BODY  (MediaPipe Pose Landmarker)                │──┐
             │   posture / slouching, fidgeting                 │  │
 Mic ──────► │ SPEECH (Whisper speech-to-text + signal analysis)│  │   SCORING ENGINE      REPORT
             │   transcript, pace, pauses, fillers, clarity,    │  ├──► Content        ──► HTML report
             │   voice variation                                │  │    Communication       + session.json
             └──────────────────────────────────────────────────┘  │    Confidence
 LLM (Gemini) ─ writes the questions; evaluates the transcripts ────┘    Body language
```

Privacy: video and audio are analysed **on your laptop**. Only the question text and the answer transcripts are sent to Gemini.

## Folder structure

```
AI Mock Interviewer/
├── 0_check_setup.py      Step 0: test Gemini, microphone + Whisper, webcam + face/posture
├── 1_run_interview.py    Run a full video interview -> report
├── 2_analyze_video.py    Analyse a recorded answer video with the same pipeline
├── 3_run_web.py          Start the website (FastAPI server + built React site)
├── server/               web API: interviews, answer uploads, background transcription, SQLite
├── web/                  React website source (web/dist is the built site, already included)
│   └── src/lib/measures.js   browser port of the face/posture measurements (matches core/vision.py)
├── Dockerfile, DEPLOY.md deployment
├── core/                 the AI core (the website in Phase 3 will reuse it)
│   ├── config.py         settings, thresholds, score weights
│   ├── vision.py         face + body analysis, calibration, per-answer summary
│   ├── speech.py         Whisper transcription, pace/pauses/fillers, pitch tracking
│   ├── audio.py          microphone recording, audio decoding
│   ├── llm.py            Gemini question generation + evaluation, offline fallback
│   ├── scoring.py        combines everything into 4 scores + overall, feedback notes
│   ├── report.py         HTML report
│   ├── session.py        glue: answers -> evaluation -> scores -> saved session
│   └── tts.py            interviewer voice
├── data/question_bank.json   offline questions (HR, behavioural, technical)
├── models/               MediaPipe models (downloaded automatically)
└── sessions/             one folder per interview: report.html, session.json, answer videos + audio
```

## 1. Setup (once)

In a terminal opened in this folder:

```powershell
pip install -r requirements.txt
copy .env.example .env
notepad .env
```

In `.env`, paste your free Gemini API key from https://aistudio.google.com/apikey after `GEMINI_API_KEY=`, then save. Without a key, everything still works, but questions come from the offline bank and answers get a simple keyword-based content score instead of AI feedback.

> **Free-tier limits are small**, only a few dozen requests per day. Each interview uses just **2 requests** (one to write questions, one to evaluate all answers), so you can do several practice runs a day.

Then run the setup check:

```powershell
python 0_check_setup.py
```

1. **Gemini:** sends one tiny request. If it says the model isn't found, copy a current Flash model ID from AI Studio into `GEMINI_MODEL` in `.env`.
2. **Mic + Whisper:** the first run downloads the speech model (about 150 MB for `base.en`). Press Enter and say a sentence. It prints what it heard.
3. **Webcam:** sit upright and look at the camera for 3 seconds (calibration). Then look away, slouch and smile to see the live judgements change. Press **Q** to finish.

## 2. Run an interview

```powershell
python 1_run_interview.py
```

It asks for the role, the type (`hr`, `behavioural`, `technical`, `mixed`), the difficulty and the number of questions. Or pass them directly:

```powershell
python 1_run_interview.py --role "Software Engineer" --type technical --difficulty medium --questions 4
python 1_run_interview.py --role "Data Analyst" --type mixed --background "Python, SQL, Power BI internship"
```

1. **Calibration (3 s):** sit upright, look at the camera, and keep your head and shoulders in view.
2. Each question is shown and read aloud. Answering starts after a 3-2-1 countdown (press SPACE to start sooner).
3. Answer naturally. Press **SPACE** when you're done. The limit is 2 minutes (`--max-answer 90` to change it).
4. After the last answer, transcription and AI evaluation run, and the **report opens in your browser**.

Keys: **SPACE** done or start now · **R** repeat question · **N** skip question · **Q** end early (answered questions are still evaluated).
Options: `--no-voice`, `--no-live-feedback` (hides the live eye-contact and posture hints), `--no-video-save`, `--camera 1`.

## 3. Analyse a recorded video

```powershell
python 2_analyze_video.py my_answer.mp4 --question "Tell me about yourself."
```

This works with phone recordings too. Start the video looking at the camera, because the first 3 seconds are used for calibration.

## How scoring works

| Area | Signals (each turned into 0–100 by a simple curve) |
|---|---|
| **Content** (45%) | Gemini scores relevance, correctness, structure (STAR for behavioural), depth and clarity |
| **Communication** (20%) | pace (ideal 120–160 words/min), filler sounds/min, pauses/min, speech clarity (Whisper confidence), voice pitch variation, crutch words |
| **Confidence** (20%) | eye contact %, time to start answering, fillers, look-away events, head steadiness, voice steadiness |
| **Body language** (15%) | good posture %, eye contact %, stillness (low fidgeting), smiling |

All thresholds and weights are in `core/config.py` and `core/scoring.py`. **Calibration** makes the judgements fair for any webcam position: "looking at the camera" and "upright" are measured relative to *your* starting position.

Whisper normally deletes "um" and "uh", which would make filler counting impossible. The project gives it a special prompt that makes it keep them (`core/speech.py`).

## What's next

- **Phase 2:** test with the team, tune thresholds, fix anything that feels off
- **Phase 3 (done):** the website. Face and posture tracking runs in the browser (MediaPipe WebAssembly), audio is transcribed on the server, and the report shows a red-pen transcript. Editing the site needs Node.js: `cd web`, `npm install`, `npm run dev` (with `python 3_run_web.py` running), then `npm run build`.
- **Phase 4:** accuracy evaluation for Chapter 8: label clips by hand (eye contact yes/no, filler counts, human scores) and measure the system against them

## Limitations (mention in the report)
- Eye contact is estimated from head direction and eye-gaze expression scores, not a true eye tracker, so glasses and poor lighting reduce accuracy.
- Whisper `base.en` can mishear technical terms and some accents. Use `WHISPER_MODEL=small.en` for better accuracy if your laptop is fast enough.
- Score thresholds are starting values. Phase 4 tunes them against human ratings.
