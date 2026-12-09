import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { buildMarkup, Legend, MarginNotes, Transcript } from "../components/Markup.jsx";
import { AreaRows, EyeStrip, ScoreCircle } from "../components/Marks.jsx";

const TYPE_NAMES = { hr: "HR", behavioural: "behavioural", technical: "technical", mixed: "mixed" };

function Waiting({ rec }) {
  const total = rec.questions.length;
  const { answered, transcribed } = rec.progress;
  const evaluating = rec.status === "evaluating" && transcribed >= answered;
  const steps = [
    [`Transcribing your answers (${transcribed} of ${answered})`, transcribed >= answered && answered > 0],
    ["Grading what you said", false],
    ["Marking up the transcripts", false],
  ];
  const active = evaluating ? 1 : 0;
  return (
    <div className="waiting" role="status" aria-live="polite">
      <h1>Marking your interview</h1>
      <p>This usually takes under a minute for {total} {total === 1 ? "answer" : "answers"}. You can leave this page; the
        report will be in <Link to="/history">your log</Link>.</p>
      <ul className="steps">
        {steps.map(([label, done], i) => (
          <li key={label} className={done ? "done" : i === active ? "active" : ""}>
            <span aria-hidden="true">{done ? "✓" : i === active ? "…" : "·"}</span>{label}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fact({ label, value }) {
  if (value == null || value === "") return null;
  return <div className="row"><dt>{label}</dt><dd>{value}</dd></div>;
}

function Answer({ a, n }) {
  const sp = a.speech?.metrics || {};
  const vi = a.vision || {};
  const ev = a.evaluation || {};
  const score = a.result?.scores?.overall;
  const { tokens, notes } = buildMarkup(a.speech?.words || [],
    { timeline: vi.eye_contact_timeline, delay: sp.response_delay_sec });
  const pct = (v) => (v == null ? null : `${Math.round(v)}%`);
  const hasCamera = vi.frames > 0;
  return (
    <section className="answer" aria-labelledby={`q${n}`}>
      <div className="answer-q">
        <span className="qn">Q{n}</span>
        <h2 id={`q${n}`}>{a.question}</h2>
        <span className="qscore" aria-label={`Score ${Math.round(score ?? 0)} out of 100`}>{Math.round(score ?? 0)}</span>
      </div>

      <div className="answer-body">
        <div>
          <Transcript tokens={tokens} />
          {n === 1 && tokens.length > 0 && <Legend />}
          {a.speech_error && <p className="notice error">{a.speech_error}</p>}
        </div>
        <MarginNotes notes={notes} />
      </div>

      <div className="coach">
        <div>
          <h3>What worked</h3>
          {ev.strengths?.length ? <ul>{ev.strengths.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="none">Nothing stood out yet.</p>}
        </div>
        <div>
          <h3>What to change</h3>
          <ul>
            {(ev.improvements || []).map((x) => <li key={x}>{x}</li>)}
            {(a.result?.flags || []).map((x) => <li key={x}>{x}</li>)}
          </ul>
        </div>
      </div>

      {ev.better_answer && (
        <details className="better">
          <summary>Read a stronger answer</summary>
          <p>{ev.better_answer}</p>
        </details>
      )}

      <div className="facts">
        <div>
          <h3>Content, out of 10</h3>
          <dl>
            <Fact label="Answered the question" value={ev.relevance} />
            <Fact label="Correct" value={ev.correctness} />
            <Fact label="Well organised" value={ev.structure} />
            <Fact label="Depth and examples" value={ev.depth} />
            <Fact label="Easy to follow" value={ev.clarity} />
          </dl>
        </div>
        <div>
          <h3>Delivery</h3>
          {sp.word_count ? (
            <dl>
              <Fact label="Pace" value={sp.wpm && `${Math.round(sp.wpm)} words/min`} />
              <Fact label="Filler sounds" value={sp.fillers != null && `${sp.fillers}`} />
              <Fact label="Pauses over 1 s" value={sp.pauses != null && `${sp.pauses}`} />
              <Fact label="Longest pause" value={sp.longest_pause_sec != null && `${sp.longest_pause_sec} s`} />
              <Fact label="Time to first word" value={sp.response_delay_sec != null && `${sp.response_delay_sec} s`} />
              <Fact label="Voice variation" value={sp.pitch_variation_st != null && `${sp.pitch_variation_st} semitones`} />
            </dl>
          ) : <p className="none">No speech to measure.</p>}
        </div>
        <div>
          <h3>On camera</h3>
          {hasCamera ? (
            <dl>
              <Fact label="Eye contact" value={pct(vi.eye_contact_pct)} />
              <Fact label="Looked away (2 s+)" value={vi.look_away_events != null && `${vi.look_away_events} ${vi.look_away_events === 1 ? "time" : "times"}`} />
              <Fact label="Sitting upright" value={pct(vi.posture_good_pct)} />
              <Fact label="Smiling" value={pct(vi.smile_pct)} />
              <Fact label="Blinks" value={vi.blinks_per_min != null && `${Math.round(vi.blinks_per_min)}/min`} />
              <Fact label="In frame" value={pct(vi.face_visible_pct)} />
            </dl>
          ) : <p className="none">Camera tracking was off for this answer.</p>}
        </div>
      </div>
      <EyeStrip timeline={vi.eye_contact_timeline} />
    </section>
  );
}

export default function Report() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [rec, setRec] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let timer;
    let stop = false;
    const load = () => api.get(id).then((r) => {
      if (stop) return;
      setRec(r);
      if (r.status === "evaluating" || r.status === "in_progress") timer = setTimeout(load, 2000);
    }).catch((e) => !stop && setError(e.message));
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [id]);

  async function remove() {
    if (!window.confirm("Delete this interview and its report? This can't be undone.")) return;
    await api.remove(id);
    navigate("/history");
  }

  if (error) return <div className="empty-state"><h2>Couldn't open this report</h2><p>{error}</p><Link to="/history">Go to your log</Link></div>;
  if (!rec) return <div className="waiting" role="status">Opening the report…</div>;
  if (rec.status === "failed") {
    return (
      <div className="empty-state">
        <h2>This interview couldn't be marked</h2>
        <p>{rec.error || "Something went wrong while processing your answers."}</p>
        <Link className="btn" to="/practice">Start a new interview</Link>
      </div>
    );
  }
  if (rec.status !== "done") return <Waiting rec={rec} />;

  const { meta } = rec;
  const { scores, evaluation, answers } = rec.result;
  const date = new Date(rec.created * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
  const offline = !String(evaluation.mode || "").toLowerCase().startsWith("gemini");
  return (
    <article className="report">
      <header className="report-head">
        <div className="who">
          <h1>{meta.role}</h1>
          <p className="sub">
            {TYPE_NAMES[meta.interview_type] ? `${TYPE_NAMES[meta.interview_type][0].toUpperCase()}${TYPE_NAMES[meta.interview_type].slice(1)}` : ""} interview,
            {" "}{meta.difficulty} difficulty, {answers.length} {answers.length === 1 ? "question" : "questions"}. Taken on {date}.
          </p>
        </div>
        <ScoreCircle score={scores.overall} />
        <AreaRows scores={scores} />
      </header>

      <section className="summary">
        <div>
          <h2>Overall</h2>
          <p>{evaluation.summary}</p>
          <p className="mode">
            {offline ? "AI grading was unavailable, so content was marked by matching key points. Add a Gemini key on the server for full feedback."
                     : `Content graded by ${evaluation.mode}. Delivery and camera measured on your own recording.`}
          </p>
        </div>
        <div>
          <h2>Work on these next</h2>
          <ul>{(evaluation.top_tips || []).map((t) => <li key={t}>{t}</li>)}</ul>
        </div>
      </section>

      {answers.map((a, i) => <Answer a={a} n={i + 1} key={i} />)}

      <div className="report-actions">
        <Link className="btn" to="/practice">Practise again</Link>
        <button type="button" className="btn secondary" onClick={() => window.print()}>Print or save as PDF</button>
        <a className="btn secondary" href={api.reportUrl(id)} download={`dry-run-${id}.html`}>Download report file</a>
        <button type="button" className="btn quiet" onClick={remove}>Delete this interview</button>
      </div>
    </article>
  );
}
