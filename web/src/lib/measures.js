// Raw face/posture measurements for one video frame.
// This is a line-by-line port of core/vision.py (_face_measures, _pose_measures)
// so the browser produces exactly the numbers the Python scoring expects.

const R_EYE = { outer: 33, inner: 133, top: 159, bottom: 145, iris: 468 };
const L_EYE = { outer: 263, inner: 362, top: 386, bottom: 374, iris: 473 };
const NOSE = 1, CHEEK_R = 234, CHEEK_L = 454, MOUTH_R = 61, MOUTH_L = 291, LIP_TOP = 13;
const P_NOSE = 0, P_LSH = 11, P_RSH = 12, P_LWR = 15, P_RWR = 16;

const deg = (r) => (r * 180) / Math.PI;
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

// MediaPipe stores matrices column-major: element (row r, col c) = data[c*4 + r]
export function rotationAngles(data) {
  const m = (r, c) => data[c * 4 + r];
  return {
    yaw: deg(Math.asin(clamp(m(0, 2), -1, 1))),
    pitch: deg(Math.asin(clamp(-m(1, 2), -1, 1))),
    roll: deg(Math.atan2(m(1, 0), m(0, 0))),
  };
}

export function faceMeasures(landmarks, blendshapes, matrix, w, h) {
  const pts = landmarks.map((p) => [p.x * w, p.y * h]);
  const out = {};
  if (matrix && matrix.data && matrix.data.length === 16) {
    Object.assign(out, rotationAngles(matrix.data));
  } else {
    const faceW = dist(pts[CHEEK_L], pts[CHEEK_R]) + 1e-6;
    const midX = (pts[CHEEK_L][0] + pts[CHEEK_R][0]) / 2;
    out.yaw = deg(Math.asin(clamp((2 * (pts[NOSE][0] - midX)) / faceW, -1, 1)));
    const eyeY = (pts[R_EYE.outer][1] + pts[L_EYE.outer][1]) / 2;
    const ratio = (pts[NOSE][1] - eyeY) / (pts[LIP_TOP][1] - eyeY + 1e-6);
    out.pitch = (ratio - 0.6) * 100;
    out.roll = 0;
  }
  const ear = (e) => dist(pts[e.top], pts[e.bottom]) / (dist(pts[e.outer], pts[e.inner]) + 1e-6);
  out.ear = (ear(R_EYE) + ear(L_EYE)) / 2;
  if (pts.length > 473) {
    const irisPos = (e) => {
      const a = pts[e.outer][0], b = pts[e.inner][0];
      return (pts[e.iris][0] - Math.min(a, b)) / (Math.abs(b - a) + 1e-6);
    };
    out.iris_x = (irisPos(R_EYE) + irisPos(L_EYE)) / 2;
  }
  const faceW = dist(pts[CHEEK_L], pts[CHEEK_R]) + 1e-6;
  out.mouth_w = dist(pts[MOUTH_L], pts[MOUTH_R]) / faceW;

  if (blendshapes && blendshapes.length) {
    const bs = {};
    for (const c of blendshapes) bs[c.categoryName] = c.score;
    const look = [];
    for (const d of ["In", "Out", "Up", "Down"]) for (const s of ["Left", "Right"]) look.push(bs[`eyeLook${d}${s}`] || 0);
    out.gaze_away = Math.max(...look);
    out.gaze_down = ((bs.eyeLookDownLeft || 0) + (bs.eyeLookDownRight || 0)) / 2;
    out.blink = ((bs.eyeBlinkLeft || 0) + (bs.eyeBlinkRight || 0)) / 2;
    out.smile = ((bs.mouthSmileLeft || 0) + (bs.mouthSmileRight || 0)) / 2;
    out.brow_down = ((bs.browDownLeft || 0) + (bs.browDownRight || 0)) / 2;
  }
  return out;
}

export function poseMeasures(lm, w, h, prev) {
  // returns { measures, prev } ; prev holds last frame's pixel points for motion
  if (!lm || Math.min(lm[P_LSH].visibility ?? 0, lm[P_RSH].visibility ?? 0) < 0.5) {
    return { measures: {}, prev: null };
  }
  const idx = [P_NOSE, P_LSH, P_RSH, P_LWR, P_RWR];
  const p = {};
  for (const i of idx) p[i] = [lm[i].x * w, lm[i].y * h];
  const sw = dist(p[P_LSH], p[P_RSH]) + 1e-6;
  const dx = p[P_LSH][0] - p[P_RSH][0], dy = p[P_LSH][1] - p[P_RSH][1];
  let tilt = Math.abs(deg(Math.atan2(dy, dx)));
  tilt = Math.min(tilt, 180 - tilt);
  const midY = (p[P_LSH][1] + p[P_RSH][1]) / 2;
  const measures = { shoulder_tilt: tilt, neck_ratio: (midY - p[P_NOSE][1]) / sw, shoulder_w: sw / w };
  const cur = {};
  for (const i of idx) if ((lm[i].visibility ?? 0) > 0.5) cur[i] = p[i];
  if (prev) {
    const common = Object.keys(cur).filter((k) => prev[k]);
    if (common.length) {
      measures.motion = common.reduce((s, k) => s + dist(cur[k], prev[k]), 0) / common.length / sw;
    }
  }
  return { measures, prev: cur };
}

// ---- live judgement (same thresholds as core/config.py) for on-screen hints only.
// The real scoring happens on the server with the Python code.
export const LIMITS = { yaw: 15, pitch: 12, gaze: 0.45, blink: 0.5, slouch: 0.85, tilt: 8 };

const median = (xs) => {
  const v = xs.filter((x) => x != null && !Number.isNaN(x)).sort((a, b) => a - b);
  return v.length ? v[Math.floor(v.length / 2)] : null;
};

export function baselineOf(observations) {
  const keys = ["yaw", "pitch", "iris_x", "neck_ratio", "mouth_w", "ear"];
  const b = {};
  for (const k of keys) b[k] = median(observations.map((o) => o[k]));
  const hasPose = observations.some((o) => o.neck_ratio != null);
  b.ok = b.yaw != null && (b.neck_ratio != null || !hasPose);
  return b;
}

export function judge(o, b) {
  const j = { face: (o.faces || 0) >= 1 };
  if (j.face && o.yaw != null && b) {
    const headOk = Math.abs(o.yaw - (b.yaw || 0)) < LIMITS.yaw && Math.abs(o.pitch - (b.pitch || 0)) < LIMITS.pitch;
    let eyesOk = true;
    if (o.blink != null) {
      eyesOk = (o.gaze_away || 0) < LIMITS.gaze || o.blink > LIMITS.blink;
    } else if (o.iris_x != null && b.iris_x != null) {
      eyesOk = Math.abs(o.iris_x - b.iris_x) < 0.12;
    }
    j.eyeContact = headOk && eyesOk;
  }
  if (o.neck_ratio != null && b) {
    const upright = b.neck_ratio == null || o.neck_ratio >= LIMITS.slouch * b.neck_ratio;
    j.postureOk = upright && o.shoulder_tilt < LIMITS.tilt;
  }
  return j;
}
