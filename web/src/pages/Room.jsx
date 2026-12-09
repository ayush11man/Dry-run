import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { baselineOf, judge } from "../lib/measures.js";
import { micMeter, openDevices, speak, startRecording, stopStream } from "../lib/media.js";
import { createTracker } from "../lib/tracker.js";

const CALIBRATION_MS = 3000;
const COUNTDOWN_MS = 3000;
const MAX_ANSWER_S = 120;
const FRAME_MS = 66; // ~15 measurements per second

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function Room() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();

  const [interview, setInterview] = useState(() => {
    if (location.state?.questions) return location.state;
    try { return JSON.parse(sessionStorage.getItem(`dryrun-${id}`)); } catch { return null; }
  });
  const [phase, setPhase] = useState("loading"); // loading calibrate ask countdown answer finishing error
  const [index, setIndex] = useState(0);
  const [message, setMessage] = useState("Getting the room ready…");
  const [notice, setNotice] = useState("");
  const [hints, setHints] = useState({});
  const [level, setLevel] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [countdown, setCountdown] = useState(3);
  const [tracking, setTracking] = useState(null); // { face, pose } once the models load

  const videoRef = useRef(null);
  const s = useRef({ stream: null, tracker: null, calib: [], frames: [], base: null, phase: "loading",
    t0: 0, stopRec: null, uploads: [], stopVoice: null, raf: 0, lastMeasure: 0, lastHint: 0, answered: 0 }).current;

  const go = useCallback((p) => { s.phase = p; setPhase(p); }, [s]);
  const questions = interview?.questions || [];

  // Load the interview if we arrived by URL
  useEffect(() => {
    if (interview) return;
    api.get(id).then((r) => {
      if (r.status !== "in_progress") navigate(`/report/${id}`, { replace: true });
      else setInterview({ id, questions: r.questions, meta: r.meta });
    }).catch((e) => { setMessage(e.message); go("error"); });
  }, [id, interview, navigate, go]);

  // ---- devices, tracking loop
  useEffect(() => {
    if (!interview) return undefined;
    let cancelled = false;
    let stopMeter = () => {};
    (async () => {
      try {
        s.stream = await openDevices();
      } catch (e) {
        setMessage(e.name === "NotAllowedError"
          ? "Camera and microphone are blocked. Allow them in the address bar, then reload this page."
          : `Couldn't open the camera or microphone: ${e.message}`);
        go("error");
        return;
      }
      if (cancelled) return;
      videoRef.current.srcObject = s.stream;
      await videoRef.current.play().catch(() => {});
      stopMeter = micMeter(s.stream, setLevel);
      setMessage("Loading face and posture tracking…");
      try {
        s.tracker = await createTracker();
        if (s.tracker.status.face) setTracking(s.tracker.status);
        if (!s.tracker.status.face) {
          setNotice("Face tracking couldn't start, so eye contact and body language won't be scored this time.");
        } else if (!s.tracker.status.pose) {
          setNotice("Posture tracking couldn't start; everything else works.");
        }
      } catch (e) {
        setNotice(`Face and posture tracking are off (${e.message}). Your answers will still be scored.`);
      }
      if (cancelled) return;
      s.calib = [];
      s.calibStart = performance.now();
      go("calibrate");
      loop();
    })();

    function loop() {
      s.raf = requestAnimationFrame(loop);
      const now = performance.now();
      if (!s.tracker || now - s.lastMeasure < FRAME_MS || !videoRef.current) return;
      s.lastMeasure = now;
      let o = null;
      try { o = s.tracker.measure(videoRef.current); } catch { o = null; }
      if (!o) return;
      if (s.phase === "calibrate") s.calib.push(o);
      if (s.phase === "answer") s.frames.push([+((now - s.t0) / 1000).toFixed(3), o]);
      if (now - s.lastHint > 250 && s.base) {
        s.lastHint = now;
        setHints(judge(o, s.base));
      }
    }
    return () => {
      cancelled = true;
      cancelAnimationFrame(s.raf);
      stopMeter();
      s.stopVoice?.();
      s.tracker?.close();
      stopStream(s.stream);
    };
  }, [interview, s, go]);

  // ---- calibration
  useEffect(() => {
    if (phase !== "calibrate") return undefined;
    setMessage("Sit upright and look at the camera");
    const timer = setTimeout(async function done() {
      const obs = s.calib.slice(Math.floor(s.calib.length / 3));
      const base = obs.length ? baselineOf(obs) : null;
      if (s.tracker?.status.face && (!base || !base.ok) && (s.calibTries = (s.calibTries || 0) + 1) < 3) {
        setMessage("Couldn't see your face clearly. Move so your head and shoulders are in the frame.");
        s.calib = [];
        setTimeout(done, CALIBRATION_MS);
        return;
      }
      s.base = base;
      if (obs.length) api.calibrate(id, obs).catch(() => {});
      go("ask");
    }, s.tracker ? CALIBRATION_MS : 300);
    return () => clearTimeout(timer);
  }, [phase, s, id, go]);

  // ---- ask: read the question aloud
  const askQuestion = useCallback(() => {
    s.stopVoice?.();
    go("ask");
    s.stopVoice = speak(questions[index]?.question || "", { onEnd: () => s.phase === "ask" && go("countdown") });
  }, [s, questions, index, go]);
  useEffect(() => {
    if (phase === "ask") askQuestion();
  }, [phase, index]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- countdown then record
  const beginAnswer = useCallback(() => {
    s.stopVoice?.();
    s.frames = [];
    s.t0 = performance.now();
    s.stopRec = startRecording(s.stream);
    setElapsed(0);
    go("answer");
  }, [s, go]);
  useEffect(() => {
    if (phase !== "countdown") return undefined;
    setCountdown(3);
    const start = performance.now();
    const t = setInterval(() => {
      const left = Math.ceil((COUNTDOWN_MS - (performance.now() - start)) / 1000);
      setCountdown(left);
      if (left <= 0) { clearInterval(t); beginAnswer(); }
    }, 100);
    return () => clearInterval(t);
  }, [phase, beginAnswer]);

  // ---- finish an answer
  const finishInterview = useCallback(async () => {
    go("finishing");
    setMessage("Uploading your last answer…");
    const results = await Promise.allSettled(s.uploads);
    const failed = results.filter((r) => r.status === "rejected").length;
    if (s.answered === 0 || failed === results.length) {
      setMessage(failed ? "Your answers couldn't be uploaded. Check that the server is running, then start again."
                        : "No answers were recorded.");
      go("error");
      return;
    }
    try {
      await api.finish(id);
      sessionStorage.removeItem(`dryrun-${id}`);
      navigate(`/report/${id}`, { replace: true });
    } catch (e) {
      setMessage(e.message);
      go("error");
    }
  }, [s, id, navigate, go]);

  const endAnswer = useCallback(async (finishAfter = false) => {
    if (s.phase !== "answer") return;
    const duration = (performance.now() - s.t0) / 1000;
    const frames = s.frames;
    go("saving");
    const blob = await s.stopRec();
    const i = index;
    s.answered += 1;
    s.uploads.push(api.upload(id, i, blob, frames, duration).catch((e) => {
      setNotice(`Answer ${i + 1} didn't upload: ${e.message}`);
      throw e;
    }));
    if (i + 1 < questions.length && finishAfter !== true) {
      setIndex(i + 1);
      go("ask");
    } else {
      finishInterview();
    }
  }, [s, index, id, questions.length, go, finishInterview]);

  const repeat = useCallback(() => (s.phase === "ask" ? askQuestion() : go("ask")), [s, askQuestion, go]);

  // timer + time limit
  useEffect(() => {
    if (phase !== "answer") return undefined;
    const t = setInterval(() => {
      const e = (performance.now() - s.t0) / 1000;
      setElapsed(e);
      if (e >= MAX_ANSWER_S) endAnswer();
    }, 250);
    return () => clearInterval(t);
  }, [phase, s, endAnswer]);

  const skip = useCallback(() => {
    s.stopVoice?.();
    if (index + 1 < questions.length) {
      setIndex(index + 1);
      go("ask");
    } else finishInterview();
  }, [s, index, questions.length, go, finishInterview]);

  const endEarly = useCallback(() => {
    if (s.phase === "answer") { endAnswer(true); return; }
    s.stopVoice?.();
    if (s.answered > 0) finishInterview();
    else navigate("/practice");
  }, [s, endAnswer, finishInterview, navigate]);

  // keyboard
  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest("input, textarea, button")) return;
      if (e.code === "Space") {
        e.preventDefault();
        if (s.phase === "answer") endAnswer();
        else if (s.phase === "countdown" || s.phase === "ask") beginAnswer();
      } else if (e.key === "r" && (s.phase === "ask" || s.phase === "countdown")) repeat();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [s, endAnswer, beginAnswer, repeat]);

  const q = questions[index];
  const showQuestion = ["ask", "countdown", "answer", "saving"].includes(phase);

  return (
    <div className="room">
      <div className="room-top">
        <Link to="/" className="wordmark" style={{ color: "#e8eef2" }}>dry run<span className="dot">.</span></Link>
        {questions.length > 0 && (
          <>
            <div className="progress" aria-hidden="true">
              {questions.map((_, i) => <i key={i} className={i < index ? "done" : i === index ? "now" : ""} />)}
            </div>
            <span>Question {Math.min(index + 1, questions.length)} of {questions.length}</span>
          </>
        )}
        <button type="button" className="btn quiet exit" onClick={endEarly}>End interview</button>
      </div>

      <div className="stage">
        <div>
          <p className="prompt" aria-live="polite">
            {showQuestion && q ? (
              <>
                <span className="who">{phase === "answer" ? "Your answer" : "The interviewer asks"}</span>
                {q.question}
              </>
            ) : <span className="who">{interview?.meta?.role ? `${interview.meta.role} interview` : ""}</span>}
          </p>
          {notice && <p className="notice" role="status">{notice}</p>}
          <div className="camera">
            <video ref={videoRef} muted playsInline aria-label="Your camera" />
            {phase === "answer" && (
              <div className="tally" role="status"><i />Recording {clock(elapsed)}</div>
            )}
            {phase === "calibrate" && <div className="frame-guide" aria-hidden="true" />}
            {["loading", "calibrate", "finishing", "error", "saving"].includes(phase) && (
              <div className="overlay" role="status">
                <div>
                  {message}
                  {phase === "error" && (
                    <p style={{ marginTop: "1rem" }}><Link className="btn" to="/practice">Back to setup</Link></p>
                  )}
                </div>
              </div>
            )}
            {phase === "countdown" && (
              <div className="overlay" role="status"><div><span className="count">{Math.max(countdown, 1)}</span>Get ready to answer</div></div>
            )}
          </div>
        </div>

        <aside className="side" aria-label="Live hints">
          <h2>While you answer</h2>
          {tracking ? (
            <>
              <div className={`hint ${hints.eyeContact == null ? "" : hints.eyeContact ? "good" : "off"}`}>
                <i />{hints.eyeContact === false ? "Look back at the camera" : "Looking at the camera"}
              </div>
              {tracking.pose && (
                <div className={`hint ${hints.postureOk == null ? "" : hints.postureOk ? "good" : "off"}`}>
                  <i />{hints.postureOk === false ? "Sit up a little" : "Sitting upright"}
                </div>
              )}
            </>
          ) : (
            <p>{phase === "loading" ? "Starting camera tracking…" : "Camera tracking is off for this interview."}</p>
          )}
          <div className="mic">
            Microphone
            <div className="meter" aria-hidden="true"><i style={{ width: `${Math.round(level * 100)}%` }} /></div>
          </div>
          <p>Answers stop by themselves after {MAX_ANSWER_S / 60} minutes. Aim for one to two.</p>
        </aside>
      </div>

      <div className="controls">
        {phase === "answer" && (
          <button type="button" className="btn" onClick={() => endAnswer()}>I'm done answering <kbd>Space</kbd></button>
        )}
        {(phase === "ask" || phase === "countdown") && (
          <>
            <button type="button" className="btn" onClick={beginAnswer}>Start answering now <kbd>Space</kbd></button>
            <button type="button" className="btn secondary" onClick={repeat}>Repeat the question <kbd>R</kbd></button>
            <button type="button" className="btn secondary" onClick={skip}>Skip this question</button>
          </>
        )}
      </div>
    </div>
  );
}
