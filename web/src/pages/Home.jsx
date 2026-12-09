import { Link } from "react-router-dom";
import { buildMarkup, Legend, Transcript } from "../components/Markup.jsx";

// A real-looking answer, timed word by word, marked up by the same code as the report.
const SAMPLE = (() => {
  const text = "So um I'm a final year computer science student and uh over the last year I built a sign language "
    + "translator with my team. Basically I I handled the computer vision part, and like, the part I'm proudest "
    + "of is that it runs live on a normal laptop webcam.";
  const pauses = { 9: 1.8, 27: 2.4 };
  let t = 0.8;
  return text.split(" ").map((word, i) => {
    t += pauses[i] || 0.07;
    const w = { word, start: +t.toFixed(2), end: +(t + 0.26).toFixed(2), prob: 0.9 };
    t += 0.26;
    return w;
  });
})();
const SAMPLE_TIMELINE = [1, 1, 1, 1, 1, 0.2, 0, 0.1, 1, 1, 1, 1, 1];

export default function Home() {
  const { tokens, notes } = buildMarkup(SAMPLE, { timeline: SAMPLE_TIMELINE });
  return (
    <>
      <section className="hero">
        <div>
          <h1>Rehearse the interview before the interview.</h1>
          <p className="lede">
            Answer real interview questions on camera. Dry Run listens, watches, and hands your answer back
            marked up the way a speaking coach would.
          </p>
          <div className="actions">
            <Link className="btn" to="/practice">Start a practice interview</Link>
            <Link className="btn quiet" to="/history">See your log</Link>
          </div>
          <p className="aside">Takes about ten minutes. Works in Chrome or Edge with a webcam and microphone.</p>
        </div>

        <figure className="specimen" aria-label="Example of a marked-up answer">
          <p className="q">Tell me about yourself.</p>
          <Transcript tokens={tokens} />
          <div className="margin-notes pen" aria-hidden="true">
            {notes.map((n, i) => <p key={i}><span className="ref">{i + 1}</span>{n}</p>)}
            <p>good example, now say what it achieved</p>
          </div>
          <Legend />
          <figcaption className="caption">An answer as it comes back from Dry Run.</figcaption>
        </figure>
      </section>

      <section className="how" aria-labelledby="how-title">
        <h2 id="how-title" className="visually-hidden">How a session works</h2>
        <ol>
          <li>
            <h3>Pick the job</h3>
            <p>Tell it the role you're applying for. The questions are written for that role: HR, behavioural,
              technical, or a mix.</p>
          </li>
          <li>
            <h3>Answer on camera</h3>
            <p>The interviewer reads each question aloud. You answer as you would in the real thing, then press
              Done.</p>
          </li>
          <li>
            <h3>Read the markup</h3>
            <p>Every answer comes back as text with your fillers, pauses and look-aways marked, plus a stronger
              version of what you could have said.</p>
          </li>
        </ol>
      </section>

      <section className="measures" aria-labelledby="measures-title">
        <h2 id="measures-title">What it pays attention to</h2>
        <dl>
          <dt>What you said</dt>
          <dd>Whether you answered the question, got the facts right, gave an example and kept a clear order.</dd>
          <dt>How you said it</dt>
          <dd>Speaking pace, filler sounds, long pauses, crutch words and how flat your voice sounds.</dd>
          <dt>How you came across</dt>
          <dd>Eye contact with the camera, posture, fidgeting, smiling, and how often you looked away.</dd>
        </dl>
      </section>

      <section className="privacy" aria-labelledby="privacy-title">
        <h2 id="privacy-title">Where your video goes</h2>
        <p>
          Nowhere. Face and posture tracking runs inside your browser, and only the resulting numbers are sent.
          Your voice is uploaded so it can be transcribed, then deleted once the transcript is made. The
          transcript is sent to Google's Gemini to grade the content of your answers.
        </p>
      </section>
    </>
  );
}
