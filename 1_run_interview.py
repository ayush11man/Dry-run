"""Run a full AI video mock interview.

    python 1_run_interview.py
    python 1_run_interview.py --role "Software Engineer" --type technical --questions 5
    python 1_run_interview.py --role "Data Analyst" --type mixed --difficulty hard

Flow:
  1. The AI writes questions for your role (Gemini, or offline question bank)
  2. Calibration: sit upright and look at the camera for 3 seconds
  3. For each question: the interviewer reads it aloud -> you answer on camera
     (press SPACE when you finish; it also stops at the time limit)
  4. Speech is transcribed and analysed in the background while you continue
  5. At the end, all answers are evaluated and a report opens in your browser

Keys:  SPACE = done answering / skip countdown    R = repeat question
       N = skip question    Q / ESC = end interview early
"""
import argparse
import concurrent.futures as cf
import textwrap
import time

import cv2
import numpy as np

from core import config, llm, session, speech, tts, vision
from core.audio import Recorder, save_wav

WIN = "AI Mock Interviewer"


def ask(prompt, default):
    v = input(f"{prompt} [{default}]: ").strip()
    return v or default


def open_camera(index):
    import sys
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(index)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        raise SystemExit(f"Could not open webcam {index}. Close other apps using it or try --camera 1")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    return cap


def panel(img, y0, y1, alpha=0.65):
    over = img.copy()
    cv2.rectangle(over, (0, y0), (img.shape[1], y1), (25, 25, 25), -1)
    cv2.addWeighted(over, alpha, img, 1 - alpha, 0, img)


def put(img, text, xy, scale=0.8, colour=(255, 255, 255), thick=2):
    cv2.putText(img, text, xy, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick, cv2.LINE_AA)


def draw_question(img, label, question):
    w = img.shape[1]
    lines = textwrap.wrap(question, width=max(30, int(w / 17)))[:4]
    panel(img, 0, 50 + 36 * len(lines))
    put(img, label, (20, 32), 0.7, (120, 200, 255))
    for i, line in enumerate(lines):
        put(img, line, (20, 70 + 36 * i), 0.9)


def draw_status(img, text, colour=(200, 200, 200)):
    h = img.shape[0]
    panel(img, h - 44, h)
    put(img, text, (20, h - 15), 0.65, colour, 2)


def draw_live(img, j, mic_level, elapsed, limit):
    """Small live indicators while answering."""
    h, w = img.shape[:2]
    cv2.circle(img, (w - 30, 30 + 0), 10, (0, 0, 255), -1)
    put(img, f"{int(elapsed // 60)}:{int(elapsed % 60):02d} / {limit // 60}:{limit % 60:02d}",
        (w - 210, 38), 0.7)
    y = 80
    for name, ok in (("Eye contact", j.get("eye_contact")), ("Posture", j.get("posture_ok"))):
        if ok is None:
            continue
        colour = (0, 200, 0) if ok else (0, 140, 255)
        cv2.circle(img, (w - 200, y - 6), 7, colour, -1)
        put(img, name, (w - 185, y), 0.6, colour)
        y += 28
    cv2.rectangle(img, (w - 200, y), (w - 40, y + 10), (80, 80, 80), -1)
    cv2.rectangle(img, (w - 200, y), (w - 200 + int(160 * mic_level), y + 10), (0, 200, 0), -1)
    put(img, "mic", (w - 235, y + 10), 0.45, (200, 200, 200), 1)


def main():
    ap = argparse.ArgumentParser(description="AI video mock interview")
    ap.add_argument("--role")
    ap.add_argument("--type", choices=list(llm.INTERVIEW_TYPES))
    ap.add_argument("--difficulty", choices=["easy", "medium", "hard"])
    ap.add_argument("--questions", type=int)
    ap.add_argument("--background", default="", help="Optional: a line about your skills/projects")
    ap.add_argument("--max-answer", type=int, default=config.MAX_ANSWER_SEC, help="Seconds per answer")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--no-voice", action="store_true", help="Don't read questions aloud")
    ap.add_argument("--no-live-feedback", action="store_true", help="Hide live eye-contact/posture hints")
    ap.add_argument("--no-video-save", action="store_true", help="Don't save answer videos")
    args = ap.parse_args()

    print("\n=== AI Video Mock Interviewer ===\n")
    role = args.role or ask("Job role", "Software Engineer")
    itype = args.type or ask("Interview type (hr / behavioural / technical / mixed)", "mixed")
    if itype not in llm.INTERVIEW_TYPES:
        itype = "mixed"
    difficulty = args.difficulty or ask("Difficulty (easy / medium / hard)", "medium")
    n = args.questions or int(ask("Number of questions", "3"))

    pool = cf.ThreadPoolExecutor(max_workers=1)        # background speech analysis
    pool.submit(speech.get_model)                      # start loading Whisper now

    print("\nPreparing questions...")
    questions, mode = None, "offline question bank"
    if llm.available():
        try:
            questions = llm.generate_questions(role, itype, difficulty, n, args.background)
            mode = "Gemini"
        except llm.LLMError as e:
            print(f"Gemini unavailable, using the offline question bank.\n{e}")
    else:
        print("No GEMINI_API_KEY in .env - using the offline question bank.")
    if not questions:
        questions = llm.offline_questions(itype, n)
    print(f"{len(questions)} questions ready ({mode}).")

    folder = session.new_session_folder(role.lower().replace(" ", "_")[:30])
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"role": role, "interview_type": itype, "difficulty": difficulty,
            "started": time.strftime("%Y-%m-%d %H:%M"), "question_source": mode}

    cap = open_camera(args.camera)
    rec = Recorder()
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 1280, 720)
    analyzer = vision.VisionAnalyzer(video=True)

    answers, futures = [], []
    state, t_state = "calibrate", time.time()
    calib_obs, base = [], None
    qi, voice, frames, writer, t_answer = 0, None, [], None, 0.0
    asked = False
    quit_early = False

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Webcam stopped sending frames.")
                break
            now = time.time()
            obs = analyzer.analyze(frame)
            j = vision.judge(obs, base) if base else {}
            if state == "answer":
                frames.append((now - t_answer, obs))
                if writer is not None:
                    writer.write(frame)
            vision.draw_overlay(frame, obs, j)
            view = cv2.flip(frame, 1)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                quit_early = True
                break

            # ---------------- state machine ----------------
            if state == "calibrate":
                left = config.CALIBRATION_SEC - (now - t_state)
                calib_obs.append(obs)
                panel(view, 0, 90)
                put(view, "Calibration: sit upright, look at the camera", (20, 38), 0.9, (120, 200, 255))
                put(view, f"Keep your head and shoulders in view...  {max(left, 0):.0f}", (20, 75), 0.75)
                if left <= 0:
                    base = vision.calibrate(calib_obs[len(calib_obs) // 3:])
                    if base["ok"]:
                        meta["calibration"] = base
                        state, t_state = "ask", now
                    else:
                        calib_obs, t_state = [], now
                        print("Couldn't see your face and shoulders clearly - calibrating again.")

            elif state == "ask":
                q = questions[qi]["question"]
                if not asked:
                    voice = tts.speak_async(q) if not args.no_voice else None
                    asked, t_state = True, now
                draw_question(view, f"Question {qi + 1} of {len(questions)}", q)
                draw_status(view, "Listen to the question...   R: repeat   N: skip")
                speaking = voice is not None and voice.is_alive()
                if not speaking and (now - t_state > 2 or not args.no_voice):
                    state, t_state = "countdown", now

            elif state == "countdown":
                q = questions[qi]["question"]
                draw_question(view, f"Question {qi + 1} of {len(questions)}", q)
                left = 3 - (now - t_state)
                draw_status(view, f"Get ready... answering starts in {max(left, 0):.0f}   (SPACE: start now)",
                            (120, 200, 255))
                if left <= 0 or key == ord(" "):
                    frames, t_answer = [], now
                    rec.start()
                    if not args.no_video_save:
                        h, w = frame.shape[:2]
                        writer = cv2.VideoWriter(str(folder / f"q{qi + 1}.mp4"),
                                                 cv2.VideoWriter_fourcc(*"mp4v"), 20, (w, h))
                    state, key = "answer", 255

            elif state == "answer":
                elapsed = now - t_answer
                draw_question(view, f"Question {qi + 1} of {len(questions)}  -  answering",
                              questions[qi]["question"])
                if not args.no_live_feedback:
                    draw_live(view, j, rec.level, elapsed, args.max_answer)
                draw_status(view, "Answering...  press SPACE when you finish", (0, 200, 255))
                if key == ord(" ") or elapsed >= args.max_answer:
                    audio = rec.stop()
                    if writer is not None:
                        writer.release()
                        writer = None
                    save_wav(folder / f"q{qi + 1}.wav", audio)
                    q = questions[qi]
                    answers.append({"question": q["question"], "category": q.get("category"),
                                    "key_points": q.get("key_points", []), "keywords": q.get("keywords", []),
                                    "vision": vision.summarize(frames, base), "duration_sec": round(elapsed, 1)})
                    futures.append(pool.submit(speech.analyze, audio))
                    qi += 1
                    voice, asked = None, False
                    state, t_state = ("ask" if qi < len(questions) else "done"), now

            elif state == "done":
                break

            # keys that work while a question is shown
            if state in ("ask", "countdown") and key == ord("r") and not args.no_voice:
                if hasattr(voice, "stop"):
                    voice.stop()
                voice = tts.speak_async(questions[qi]["question"])
                state = "ask"
            if state in ("ask", "countdown") and key == ord("n"):
                if hasattr(voice, "stop"):
                    voice.stop()
                qi += 1
                voice, asked = None, False
                state, t_state = ("ask" if qi < len(questions) else "done"), now
                if state == "done":
                    break
            cv2.imshow(WIN, view)

        # ---------------- wrap up ----------------
        if writer is not None:
            writer.release()
        if state == "answer":                         # quit in the middle of an answer
            rec.stop()
        if not answers:
            print("No answers recorded - nothing to evaluate.")
            return

        for msg in ("Transcribing your answers...", "Evaluating with AI..."):
            screen = np.full((720, 1280, 3), 30, np.uint8)
            put(screen, msg, (60, 340), 1.3, (120, 200, 255), 3)
            put(screen, "Your report will open in the browser.", (60, 400), 0.9)
            cv2.imshow(WIN, screen)
            cv2.waitKey(1)
            if msg.startswith("Transcribing"):
                print(f"\n{msg}")
                for a, fut in zip(answers, futures):
                    a["speech"] = fut.result()
            else:
                print(msg)
                result, path = session.finish(meta, answers, folder)
        print(f"\nOverall score: {result['scores']['overall']}/100")
        for k in ("content", "communication", "confidence", "body_language"):
            print(f"  {k.replace('_', ' ').title():<15} {result['scores'][k]}")
        print(f"\nReport: {path}")
        if quit_early:
            print("(Interview was ended early - only answered questions were evaluated.)")
    finally:
        try:
            rec.close()
        except Exception:  # noqa: BLE001
            pass
        analyzer.close()
        cap.release()
        cv2.destroyAllWindows()
        pool.shutdown(wait=False)


if __name__ == "__main__":
    main()
