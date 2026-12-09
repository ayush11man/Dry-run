"""STEP 0 - Check everything works before your first interview.

    python 0_check_setup.py
    python 0_check_setup.py --skip-gemini     # don't spend an API request

Checks, in order:
  1. Gemini API key (one tiny request)
  2. Microphone + Whisper speech-to-text (say a sentence when asked)
  3. Webcam + face/posture analysis (live window, press Q to finish)
The first run downloads the Whisper and MediaPipe models (a few minutes).
"""
import argparse
import time

import cv2

from core import config, llm, speech, vision


def check_gemini():
    print("\n[1/3] Gemini API")
    if not llm.available():
        print("  No GEMINI_API_KEY in .env -> interviews will use the OFFLINE question bank.")
        print("  Get a free key at https://aistudio.google.com/apikey and put it in .env")
        return
    try:
        q = llm.generate_questions("Software Engineer", "hr", "easy", 1)
        print(f"  OK ({config.GEMINI_MODEL}). Sample question: {q[0]['question']}")
    except llm.LLMError as e:
        print(f"  FAILED:\n  {e}\n  Check the key and GEMINI_MODEL in .env (model names change - "
              f"copy one from https://aistudio.google.com).")


def check_mic():
    print("\n[2/3] Microphone + speech-to-text")
    from core.audio import Recorder
    print(f"  Loading Whisper '{config.WHISPER_MODEL}' (downloads on first run)...")
    speech.get_model()
    rec = Recorder()
    input("  Press Enter, then say: 'Hello, I am ready for my mock interview' ...")
    rec.start()
    for i in range(5, 0, -1):
        print(f"  recording... {i}  level {'#' * int(rec.level * 30):<30}", end="\r")
        time.sleep(1)
    audio = rec.stop()
    rec.close()
    print()
    result = speech.analyze(audio)
    m = result["metrics"]
    print(f"  Heard: \"{result['transcript']}\"")
    print(f"  words={m.get('word_count')} pace={m.get('wpm')} wpm volume={m.get('volume_db')} dB "
          f"pitch={m.get('pitch_hz')} Hz")
    if not result["transcript"]:
        print("  Nothing heard - check Windows sound settings -> Input device, and mic permission.")


def check_camera():
    print("\n[3/3] Webcam + face and posture analysis")
    import sys
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(0)
    if not cap.isOpened():
        print("  Could not open the webcam.")
        return
    print("  Sit upright and look at the camera for calibration, then move around to test.")
    print("  Press Q in the window to finish.")
    calib, base, t0 = [], None, time.time()
    with vision.VisionAnalyzer() as va:
        print(f"  Expression model (blendshapes): {'yes' if va.has_blendshapes else 'NO - using fallback'}")
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            obs = va.analyze(frame)
            if base is None:
                calib.append(obs)
                if time.time() - t0 > config.CALIBRATION_SEC:
                    base = vision.calibrate(calib)
                    if not base["ok"]:
                        calib, base, t0 = [], None, time.time()
            j = vision.judge(obs, base) if base else {}
            vision.draw_overlay(frame, obs, j, compact=False)
            view = cv2.flip(frame, 1)
            if base is None:
                cv2.putText(view, "Calibrating: sit upright, look at the camera", (20, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 200, 255), 2)
            else:
                lines = [f"faces: {obs.get('faces')}",
                         f"eye contact: {j.get('eye_contact')}",
                         f"posture ok: {j.get('posture_ok')}",
                         f"smiling: {j.get('smile')}   eyes closed: {j.get('eyes_closed')}",
                         f"yaw {obs.get('yaw', 0):.0f}  pitch {obs.get('pitch', 0):.0f}  "
                         f"tilt {obs.get('shoulder_tilt', 0):.0f}"]
                for i, t in enumerate(lines):
                    cv2.putText(view, t, (20, 40 + 32 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow("Setup check - press Q", view)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
    cap.release()
    cv2.destroyAllWindows()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-gemini", action="store_true")
    ap.add_argument("--skip-mic", action="store_true")
    ap.add_argument("--skip-camera", action="store_true")
    a = ap.parse_args()
    config.ensure_dirs()
    if not a.skip_gemini:
        check_gemini()
    if not a.skip_mic:
        check_mic()
    if not a.skip_camera:
        check_camera()
    print("\nSetup check finished.")


if __name__ == "__main__":
    main()
