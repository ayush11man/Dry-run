"""Analyse a pre-recorded answer video with the same AI pipeline.

    python 2_analyze_video.py my_answer.mp4 --question "Tell me about yourself."
    python 2_analyze_video.py clip.mp4 --question "Explain OOP" --role "Java Developer" --type technical

Useful for:
  * testing without doing a live interview
  * analysing interview practice videos recorded on a phone
  * building the evaluation set for Chapter 8 (record clips, rate them by
    hand, and compare with the system's scores)

The first few seconds are used as calibration, so start the video looking
at the camera and sitting upright.
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

from core import config, session, speech, vision
from core.audio import load_audio


def analyze_video_file(path, calib_sec=config.CALIBRATION_SEC, show=False):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, round(fps / 15))                 # analyse ~15 frames per second
    frames, calib, i = [], [], 0
    with vision.VisionAnalyzer(video=True) as va:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if i % step == 0:
                t = i / fps
                obs = va.analyze(frame, timestamp_ms=t * 1000)
                (calib if t < calib_sec else frames).append((t, obs))
                if show:
                    cv2.imshow("Analysing (Q to stop)", cv2.flip(frame, 1))
                    if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                        break
            i += 1
    cap.release()
    if show:
        cv2.destroyAllWindows()
    base = vision.calibrate([o for _, o in calib])
    if not base["ok"]:                             # fall back to the whole video as baseline
        base = vision.calibrate([o for _, o in calib + frames])
    return vision.summarize(calib + frames, base), base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--question", required=True)
    ap.add_argument("--role", default="Software Engineer")
    ap.add_argument("--type", default="hr")
    ap.add_argument("--difficulty", default="medium")
    ap.add_argument("--show", action="store_true", help="Show the video while analysing")
    ap.add_argument("--no-open", action="store_true", help="Don't open the report automatically")
    a = ap.parse_args()

    path = Path(a.video)
    print("Analysing video (face, eye contact, posture)...")
    vis, base = analyze_video_file(path, show=a.show)
    print("Transcribing and analysing speech...")
    try:
        audio = load_audio(path)
    except Exception as e:  # noqa: BLE001
        print(f"Could not read audio from the video ({e}) - analysing video only.")
        audio = np.zeros(0, np.float32)
    sp = speech.analyze(audio)
    print(f"Transcript: {sp['transcript'][:200]}{'...' if len(sp['transcript']) > 200 else ''}")

    meta = {"role": a.role, "interview_type": a.type, "difficulty": a.difficulty,
            "started": path.name, "question_source": "given", "calibration": base}
    answers = [{"question": a.question, "key_points": [], "speech": sp, "vision": vis,
                "duration_sec": vis.get("duration_sec")}]
    folder = session.new_session_folder("video_" + path.stem[:30])
    result, report = session.finish(meta, answers, folder, open_report=not a.no_open)
    print(f"\nOverall {result['scores']['overall']}/100  ->  {report}")


if __name__ == "__main__":
    main()
