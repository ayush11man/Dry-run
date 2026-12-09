// Runs MediaPipe Face + Pose Landmarker on the webcam video, inside the browser.
// Video never leaves the computer; only the numbers from measures.js are sent.
import { FilesetResolver, FaceLandmarker, PoseLandmarker } from "@mediapipe/tasks-vision";
import { faceMeasures, poseMeasures } from "./measures.js";

async function make(Kind, fileset, options) {
  try {
    return await Kind.createFromOptions(fileset, { ...options, baseOptions: { ...options.baseOptions, delegate: "GPU" } });
  } catch {
    return await Kind.createFromOptions(fileset, { ...options, baseOptions: { ...options.baseOptions, delegate: "CPU" } });
  }
}

export async function createTracker() {
  const fileset = await FilesetResolver.forVisionTasks("/mediapipe/wasm");
  const status = { face: false, pose: false, problems: [] };
  let face = null, pose = null;
  try {
    face = await make(FaceLandmarker, fileset, {
      baseOptions: { modelAssetPath: "/models/face_landmarker.task" },
      runningMode: "VIDEO", numFaces: 2,
      outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true,
    });
    status.face = true;
  } catch (e) {
    status.problems.push(`face model: ${e.message || e}`);
  }
  try {
    pose = await make(PoseLandmarker, fileset, {
      baseOptions: { modelAssetPath: "/models/pose_landmarker_lite.task" },
      runningMode: "VIDEO", numPoses: 1,
    });
    status.pose = true;
  } catch (e) {
    status.problems.push(`posture model: ${e.message || e}`);
  }

  let prevPose = null, lastTs = -1;
  return {
    status,
    measure(video) {
      const w = video.videoWidth, h = video.videoHeight;
      if (!w || !h || !face) return null; // without the face model there is nothing worth sending
      let ts = Math.round(performance.now());
      if (ts <= lastTs) ts = lastTs + 1;
      lastTs = ts;
      const o = { faces: 0 };
      if (face) {
        const r = face.detectForVideo(video, ts);
        o.faces = r.faceLandmarks.length;
        if (r.faceLandmarks.length) {
          Object.assign(o, faceMeasures(r.faceLandmarks[0], r.faceBlendshapes?.[0]?.categories,
                                        r.facialTransformationMatrixes?.[0], w, h));
        }
      }
      if (pose) {
        const r = pose.detectForVideo(video, ts);
        const { measures, prev } = poseMeasures(r.landmarks?.[0], w, h, prevPose);
        prevPose = prev;
        Object.assign(o, measures);
      }
      for (const k of Object.keys(o)) if (typeof o[k] === "number") o[k] = Math.round(o[k] * 1e4) / 1e4;
      return o;
    },
    close() {
      face?.close();
      pose?.close();
    },
  };
}
