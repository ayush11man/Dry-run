"""Non-verbal analysis from the webcam: face (eye contact, expressions, blinks,
head movement, extra people) and body (posture, fidgeting).

Uses two MediaPipe models that run on the CPU in real time:
  * Face Landmarker - 478 face points, 52 expression scores ("blendshapes")
                      and the 3-D head rotation
  * Pose Landmarker - 33 body points (we use nose, shoulders, wrists)

Each frame produces raw measurements. Because webcams sit in different places
(above the screen, on the side...), a short CALIBRATION at the start records
how you look when sitting upright and facing the camera. All judgements
("looking at camera?", "slouching?") are made relative to that baseline.
"""
import math
import os
import time
import urllib.request

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np

from . import config

# OpenCV and MediaPipe are imported only where they are used, so the web
# server (which only needs calibrate/judge/summarize) runs without them.

# Face-mesh landmark indices
R_EYE = dict(outer=33, inner=133, top=159, bottom=145, iris=468)
L_EYE = dict(outer=263, inner=362, top=386, bottom=374, iris=473)
NOSE, CHEEK_R, CHEEK_L, MOUTH_R, MOUTH_L, LIP_TOP = 1, 234, 454, 61, 291, 13
# Pose landmark indices
P_NOSE, P_LSH, P_RSH, P_LWR, P_RWR = 0, 11, 12, 15, 16


def ensure_model(path, url):
    if path.exists() and path.stat().st_size > 100_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {path.name} ...")
    tmp = path.with_suffix(".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(path)
    return path


def _rotation_angles(matrix):
    """Head yaw / pitch / roll in degrees from MediaPipe's 4x4 face transform."""
    r = np.asarray(matrix)[:3, :3]
    yaw = math.degrees(math.asin(float(np.clip(r[0, 2], -1, 1))))
    pitch = math.degrees(math.asin(float(np.clip(-r[1, 2], -1, 1))))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll


class VisionAnalyzer:
    def __init__(self, video=True):
        from mediapipe.tasks.python import vision as mpv
        from mediapipe.tasks.python.core.base_options import BaseOptions
        mode = mpv.RunningMode.VIDEO if video else mpv.RunningMode.IMAGE
        self.video = video
        face_buf = ensure_model(config.FACE_MODEL, config.FACE_MODEL_URL).read_bytes()
        pose_buf = ensure_model(config.POSE_MODEL, config.POSE_MODEL_URL).read_bytes()
        # Best option first; older/partial model files lack the expression model
        # or the 3-D head geometry, so fall back step by step.
        self.face, self.has_blendshapes, self.has_head_pose = None, False, False
        for blend, matrix in ((True, True), (False, True), (False, False)):
            try:
                self.face = mpv.FaceLandmarker.create_from_options(mpv.FaceLandmarkerOptions(
                    base_options=BaseOptions(model_asset_buffer=face_buf), running_mode=mode,
                    num_faces=2, output_face_blendshapes=blend,
                    output_facial_transformation_matrixes=matrix))
                self.has_blendshapes, self.has_head_pose = blend, matrix
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if self.face is None:
            raise RuntimeError(f"Could not load the face model: {last}")
        try:
            self.pose = mpv.PoseLandmarker.create_from_options(mpv.PoseLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=pose_buf), running_mode=mode,
                num_poses=1))
        except Exception as e:  # noqa: BLE001  keep going without posture analysis
            print(f"[posture analysis disabled: could not load pose model: {str(e)[:120]}]")
            self.pose = None
        self._last_ts = -1
        self._prev_pose = None

    def close(self):
        self.face.close()
        if self.pose:
            self.pose.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    def analyze(self, frame_bgr, timestamp_ms=None):
        """Raw measurements for one frame (a dict; None values = not measurable)."""
        import cv2
        import mediapipe as mp
        h0, w0 = frame_bgr.shape[:2]
        if w0 > config.VISION_WIDTH:
            frame_bgr = cv2.resize(frame_bgr, (config.VISION_WIDTH, int(h0 * config.VISION_WIDTH / w0)))
        h, w = frame_bgr.shape[:2]
        rgb = np.ascontiguousarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        if self.video:
            ts = int(time.monotonic() * 1000) if timestamp_ms is None else int(timestamp_ms)
            ts = max(ts, self._last_ts + 1)
            self._last_ts = ts
            fr = self.face.detect_for_video(image, ts)
            pr = self.pose.detect_for_video(image, ts) if self.pose else None
        else:
            fr = self.face.detect(image)
            pr = self.pose.detect(image) if self.pose else None

        obs = {"faces": len(fr.face_landmarks)}
        if fr.face_landmarks:
            obs.update(self._face_measures(fr, w, h))
        obs.update(self._pose_measures(pr, w, h))
        obs["_draw"] = {"w": w, "h": h,
                        "face": [(p.x, p.y) for p in fr.face_landmarks[0]] if fr.face_landmarks else None,
                        "pose": [(p.x, p.y, p.visibility) for p in pr.pose_landmarks[0]]
                        if pr is not None and pr.pose_landmarks else None}
        return obs

    def _face_measures(self, fr, w, h):
        lm = fr.face_landmarks[0]
        pts = np.array([[p.x * w, p.y * h] for p in lm])
        out = {}
        # Head rotation
        if fr.facial_transformation_matrixes:
            out["yaw"], out["pitch"], out["roll"] = _rotation_angles(fr.facial_transformation_matrixes[0])
        else:   # rough geometric estimate
            face_w = np.linalg.norm(pts[CHEEK_L] - pts[CHEEK_R]) + 1e-6
            mid = (pts[CHEEK_L] + pts[CHEEK_R]) / 2
            out["yaw"] = math.degrees(math.asin(float(np.clip(2 * (pts[NOSE][0] - mid[0]) / face_w, -1, 1))))
            eye_y = (pts[R_EYE["outer"]][1] + pts[L_EYE["outer"]][1]) / 2
            ratio = (pts[NOSE][1] - eye_y) / (pts[LIP_TOP][1] - eye_y + 1e-6)
            out["pitch"] = (ratio - 0.6) * 100
            out["roll"] = 0.0

        # Eye openness (eye aspect ratio) - used if blendshapes are missing
        def ear(e):
            return (np.linalg.norm(pts[e["top"]] - pts[e["bottom"]]) /
                    (np.linalg.norm(pts[e["outer"]] - pts[e["inner"]]) + 1e-6))
        out["ear"] = float((ear(R_EYE) + ear(L_EYE)) / 2)

        # Horizontal iris position inside the eye: 0.5 = centred
        if len(pts) > 473:
            def iris_pos(e):
                a, b = pts[e["outer"]][0], pts[e["inner"]][0]
                return (pts[e["iris"]][0] - min(a, b)) / (abs(b - a) + 1e-6)
            out["iris_x"] = float((iris_pos(R_EYE) + iris_pos(L_EYE)) / 2)

        face_w = np.linalg.norm(pts[CHEEK_L] - pts[CHEEK_R]) + 1e-6
        out["mouth_w"] = float(np.linalg.norm(pts[MOUTH_L] - pts[MOUTH_R]) / face_w)

        if fr.face_blendshapes:
            bs = {c.category_name: c.score for c in fr.face_blendshapes[0]}
            look = [bs.get(f"eyeLook{d}{s}", 0.0) for d in ("In", "Out", "Up", "Down") for s in ("Left", "Right")]
            out["gaze_away"] = float(max(look))
            out["gaze_down"] = float((bs.get("eyeLookDownLeft", 0) + bs.get("eyeLookDownRight", 0)) / 2)
            out["blink"] = float((bs.get("eyeBlinkLeft", 0) + bs.get("eyeBlinkRight", 0)) / 2)
            out["smile"] = float((bs.get("mouthSmileLeft", 0) + bs.get("mouthSmileRight", 0)) / 2)
            out["brow_down"] = float((bs.get("browDownLeft", 0) + bs.get("browDownRight", 0)) / 2)
        return out

    def _pose_measures(self, pr, w, h):
        if pr is None or not pr.pose_landmarks:
            self._prev_pose = None
            return {}
        lm = pr.pose_landmarks[0]
        if min(lm[P_LSH].visibility, lm[P_RSH].visibility) < 0.5:
            self._prev_pose = None
            return {}
        p = {i: np.array([lm[i].x * w, lm[i].y * h]) for i in (P_NOSE, P_LSH, P_RSH, P_LWR, P_RWR)}
        sw = np.linalg.norm(p[P_LSH] - p[P_RSH]) + 1e-6
        dx, dy = p[P_LSH] - p[P_RSH]
        tilt = abs(math.degrees(math.atan2(dy, dx)))
        tilt = min(tilt, 180 - tilt)
        mid = (p[P_LSH] + p[P_RSH]) / 2
        out = {"shoulder_tilt": float(tilt),
               "neck_ratio": float((mid[1] - p[P_NOSE][1]) / sw),
               "shoulder_w": float(sw / w)}
        # Movement between frames (pixels), scaled by shoulder width so distance
        # from the camera doesn't matter
        tracked = [i for i in (P_NOSE, P_LSH, P_RSH, P_LWR, P_RWR) if lm[i].visibility > 0.5]
        cur = {i: p[i] for i in tracked}
        if self._prev_pose:
            common = [i for i in cur if i in self._prev_pose]
            if common:
                out["motion"] = float(np.mean([np.linalg.norm(cur[i] - self._prev_pose[i])
                                               for i in common]) / sw)
        self._prev_pose = cur
        return out


# ----------------------------------------------------------------------
# Calibration and judgements
# ----------------------------------------------------------------------
def _median(obs, key):
    vals = [o[key] for o in obs if o.get(key) is not None]
    return float(np.median(vals)) if vals else None


def calibrate(observations):
    """Baseline from the calibration frames (sitting upright, facing the camera)."""
    keys = ("yaw", "pitch", "iris_x", "neck_ratio", "mouth_w", "ear")
    base = {k: _median(observations, k) for k in keys}
    has_pose = any(o.get("neck_ratio") is not None for o in observations)
    base["ok"] = base["yaw"] is not None and (base["neck_ratio"] is not None or not has_pose)
    return base


def judge(o, base):
    """Turn raw measurements into yes/no judgements for one frame."""
    j = {"face": o.get("faces", 0) >= 1, "multiple_faces": o.get("faces", 0) >= 2}
    if j["face"] and o.get("yaw") is not None:
        by, bp = (base.get("yaw") or 0.0), (base.get("pitch") or 0.0)
        head_ok = abs(o["yaw"] - by) < config.EYE_YAW_LIMIT and abs(o["pitch"] - bp) < config.EYE_PITCH_LIMIT
        if o.get("blink") is not None:
            closed = o["blink"] > config.BLINK_LIMIT
            eyes_ok = o.get("gaze_away", 0) < config.GAZE_AWAY_LIMIT or closed
            j["smile"] = o.get("smile", 0) > config.SMILE_LIMIT
        else:
            closed = base.get("ear") is not None and o["ear"] < 0.6 * base["ear"]
            ix, bx = o.get("iris_x"), base.get("iris_x")
            eyes_ok = ix is None or bx is None or abs(ix - bx) < 0.12 or closed
            j["smile"] = base.get("mouth_w") is not None and o["mouth_w"] > 1.12 * base["mouth_w"]
        j["eyes_closed"] = bool(closed)
        j["eye_contact"] = bool(head_ok and eyes_ok)
    if o.get("neck_ratio") is not None:
        upright = base.get("neck_ratio") is None or o["neck_ratio"] >= config.SLOUCH_RATIO * base["neck_ratio"]
        j["posture_ok"] = bool(upright and o["shoulder_tilt"] < config.SHOULDER_TILT_LIMIT)
    return j


def summarize(frames, base):
    """frames: list of (t_seconds, raw_obs). Returns per-answer non-verbal metrics."""
    if not frames:
        return {"frames": 0}
    t0, t1 = frames[0][0], frames[-1][0]
    dur = max(t1 - t0, 1e-6)
    js = [(t, judge(o, base), o) for t, o in frames]
    face = [j for _, j, _ in js if j["face"]]
    with_eye = [(t, j) for t, j, _ in js if "eye_contact" in j]
    with_pose = [j for _, j, _ in js if "posture_ok" in j]

    def pct(items, key):
        return round(100 * sum(1 for j in items if j.get(key)) / len(items), 1) if items else None

    # blinks = closed->open transitions; look-away events = continuous runs > threshold
    blinks, was_closed = 0, False
    events, away_start = 0, None
    for t, j in with_eye:
        c = j.get("eyes_closed", False)
        if c and not was_closed:
            blinks += 1
        was_closed = c
        if not j["eye_contact"]:
            away_start = t if away_start is None else away_start
        else:
            if away_start is not None and t - away_start >= config.LOOK_AWAY_EVENT_SEC:
                events += 1
            away_start = None
    if away_start is not None and with_eye and with_eye[-1][0] - away_start >= config.LOOK_AWAY_EVENT_SEC:
        events += 1

    yaws = [o["yaw"] for _, _, o in js if o.get("yaw") is not None]
    pitches = [o["pitch"] for _, _, o in js if o.get("pitch") is not None]
    motion = [o["motion"] for _, _, o in js if o.get("motion") is not None]
    gaze_down = [o["gaze_down"] for _, j, o in js if o.get("gaze_down") is not None and not j.get("eyes_closed")]

    # Eye contact per second (for the report timeline)
    timeline = []
    for s in range(int(math.ceil(dur))):
        sec = [j["eye_contact"] for t, j in with_eye if s <= t - t0 < s + 1]
        timeline.append(round(sum(sec) / len(sec), 2) if sec else None)

    return {
        "frames": len(frames),
        "duration_sec": round(dur, 1),
        "fps": round(len(frames) / dur, 1),
        "face_visible_pct": round(100 * len(face) / len(js), 1),
        "multiple_faces_pct": pct([j for _, j, _ in js], "multiple_faces"),
        "eye_contact_pct": pct([j for _, j in with_eye], "eye_contact"),
        "look_away_events": events,
        "looking_down_pct": round(100 * float(np.mean(np.array(gaze_down) > 0.5)), 1) if gaze_down else None,
        "blinks_per_min": round(blinks / dur * 60, 1) if with_eye else None,
        "smile_pct": pct(face, "smile"),
        "head_movement_deg": round(float(np.std(yaws) + np.std(pitches)) / 2, 1) if len(yaws) > 2 else None,
        "posture_good_pct": pct(with_pose, "posture_ok"),
        "fidget_level": round(float(np.mean(motion)) * 100, 2) if motion else None,
        "eye_contact_timeline": timeline,
        "expressions_available": any(o.get("blink") is not None for _, _, o in js),
    }


# ----------------------------------------------------------------------
def draw_overlay(frame, obs, j, compact=True):
    """Small live indicators on the (un-mirrored) frame."""
    import cv2
    d = obs.get("_draw") or {}
    h, w = frame.shape[:2]
    sx, sy = w / max(d.get("w", w), 1), h / max(d.get("h", h), 1)
    if d.get("pose"):
        pose = d["pose"]
        for a, b in ((P_LSH, P_RSH), (P_NOSE, P_LSH), (P_NOSE, P_RSH)):
            if pose[a][2] > 0.5 and pose[b][2] > 0.5:
                pa = (int(pose[a][0] * d["w"] * sx), int(pose[a][1] * d["h"] * sy))
                pb = (int(pose[b][0] * d["w"] * sx), int(pose[b][1] * d["h"] * sy))
                colour = (0, 200, 0) if j.get("posture_ok", True) else (0, 0, 255)
                cv2.line(frame, pa, pb, colour, 2)
    if d.get("face") and not compact:
        for x, y in d["face"][::6]:
            cv2.circle(frame, (int(x * d["w"] * sx), int(y * d["h"] * sy)), 1, (255, 255, 0), -1)
    return frame
