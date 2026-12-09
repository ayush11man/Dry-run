import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { micMeter, openDevices, stopStream } from "../lib/media.js";

const TYPES = [
  ["mixed", "Mixed", "A bit of everything, like most campus interviews"],
  ["hr", "HR", "About you, your goals and why this job"],
  ["behavioural", "Behavioural", "Times you led, failed or handled conflict"],
  ["technical", "Technical", "Concepts for the role, explained out loud"],
];
const ROLES = ["Software Engineer", "Data Analyst", "Frontend Developer", "Java Developer",
  "Machine Learning Engineer", "Business Analyst", "Graduate Engineer Trainee", "Product Manager"];

function DeviceCheck() {
  const [stream, setStream] = useState(null);
  const [error, setError] = useState("");
  const [level, setLevel] = useState(0);
  const [health, setHealth] = useState(null);
  const video = useRef(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ ok: false }));
  }, []);
  useEffect(() => {
    if (!stream) return undefined;
    if (video.current) video.current.srcObject = stream;
    const stop = micMeter(stream, setLevel);
    return () => { stop(); stopStream(stream); };
  }, [stream]);

  async function start() {
    setError("");
    try {
      setStream(await openDevices());
    } catch (e) {
      setError(e.name === "NotAllowedError"
        ? "The browser blocked the camera or microphone. Click the camera icon in the address bar, allow both, then try again."
        : `Couldn't open the camera or microphone (${e.message}). Close other apps that might be using them.`);
    }
  }

  const heard = level > 0.08;
  return (
    <aside className="check" aria-labelledby="check-title">
      <h2 id="check-title">Check your camera and mic</h2>
      <div className="preview">
        {stream ? <video ref={video} autoPlay muted playsInline /> : (
          <p>Sit where your head and shoulders are in the frame, with light in front of you rather than behind.</p>
        )}
      </div>
      {stream ? (
        <>
          <div>Say something to test the microphone</div>
          <div className="meter" aria-hidden="true"><i style={{ width: `${Math.round(level * 100)}%` }} /></div>
        </>
      ) : (
        <button type="button" className="btn secondary" onClick={start} style={{ marginBottom: "1rem" }}>
          Turn on camera and mic
        </button>
      )}
      {error && <p className="notice error" role="alert">{error}</p>}
      <ul className="status-list">
        <li>
          <span className={`mark ${stream ? "ok" : "warn"}`}>{stream ? "✓" : "–"}</span>
          {stream ? "Camera is on" : "Camera not checked yet"}
        </li>
        <li>
          <span className={`mark ${heard ? "ok" : "warn"}`}>{heard ? "✓" : "–"}</span>
          {heard ? "Microphone is picking up your voice" : stream ? "Waiting to hear you" : "Microphone not checked yet"}
        </li>
        {health && (
          <li>
            <span className={`mark ${health.gemini ? "ok" : "warn"}`}>{health.gemini ? "✓" : "!"}</span>
            {health.gemini ? "AI feedback is on" : "AI feedback is off: questions come from the built-in bank and content is marked by keywords"}
          </li>
        )}
        {health && health.whisper_error && (
          <li><span className="mark bad">!</span>The speech model failed to load, so answers can't be transcribed. Check the server window.</li>
        )}
      </ul>
    </aside>
  );
}

export default function Setup() {
  const navigate = useNavigate();
  const [role, setRole] = useState("Software Engineer");
  const [type, setType] = useState("mixed");
  const [difficulty, setDifficulty] = useState("medium");
  const [count, setCount] = useState(3);
  const [background, setBackground] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api.create({ role, interview_type: type, difficulty, count, background });
      sessionStorage.setItem(`dryrun-${res.id}`, JSON.stringify(res));
      navigate(`/interview/${res.id}`, { state: res });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="setup">
      <form onSubmit={submit} aria-labelledby="setup-title">
        <h1 id="setup-title">Set up your interview</h1>
        <p className="intro">
          The questions are written for the role you enter. Answer each one out loud; you'll get the markup once
          you finish the last one.
        </p>
        <label className="field">
          <span>Role you're preparing for</span>
          <input type="text" list="roles" value={role} onChange={(e) => setRole(e.target.value)}
                 required minLength={2} maxLength={80} />
          <datalist id="roles">{ROLES.map((r) => <option key={r} value={r} />)}</datalist>
        </label>

        <fieldset>
          <legend>Kind of interview</legend>
          <div className="choices">
            {TYPES.map(([value, label, desc]) => (
              <label className="choice" key={value}>
                <input type="radio" name="type" value={value} checked={type === value} onChange={() => setType(value)} />
                <span><b>{label}</b><em>{desc}</em></span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend>Difficulty</legend>
          <div className="segmented">
            {["easy", "medium", "hard"].map((d) => (
              <label key={d}>
                <input type="radio" name="difficulty" value={d} checked={difficulty === d} onChange={() => setDifficulty(d)} />
                <span>{d[0].toUpperCase() + d.slice(1)}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend>Number of questions</legend>
          <div className="stepper">
            <button type="button" aria-label="Fewer questions" onClick={() => setCount((c) => Math.max(1, c - 1))}>−</button>
            <output aria-live="polite">{count}</output>
            <button type="button" aria-label="More questions" onClick={() => setCount((c) => Math.min(8, c + 1))}>+</button>
            <span style={{ color: "var(--ink-2)" }}>about {count * 2 + 2} minutes</span>
          </div>
        </fieldset>

        <label className="field">
          <span>About you <span style={{ fontWeight: 400, color: "var(--ink-2)" }}>(optional)</span></span>
          <textarea value={background} onChange={(e) => setBackground(e.target.value)} maxLength={400}
                    placeholder="e.g. Final-year CSE, built a sign language translator, interned at a fintech startup" />
          <small>Helps the interviewer ask about your own projects.</small>
        </label>

        {error && <p className="notice error" role="alert">{error}</p>}
        <button className="btn" type="submit" disabled={busy || role.trim().length < 2}>
          {busy ? "Writing your questions…" : "Start interview"}
        </button>
      </form>
      <DeviceCheck />
    </div>
  );
}
