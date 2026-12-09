// The red-pen transcript: your answer as text, marked up the way a speaking
// coach would - fillers circled, pauses written in, crutch words underlined,
// repeated words struck out, and numbered margin notes for moments on camera.

const FILLERS = new Set(["um", "umm", "uh", "uhh", "uhm", "er", "erm", "ah", "ahh", "hmm", "mm", "mhm"]);
const CRUTCH = new Set(["basically", "actually", "literally"]);
const CRUTCH_PAIRS = new Set(["you know", "i mean", "kind of", "sort of"]);
const PAUSE = 1.0;

const norm = (w) => w.toLowerCase().replace(/[^a-z']/g, "");
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function lookAways(timeline) {
  const runs = [];
  let start = null;
  (timeline || []).forEach((v, i) => {
    const away = v != null && v < 0.5;
    if (away && start === null) start = i;
    if (!away && start !== null) {
      if (i - start >= 2) runs.push([start, i]);
      start = null;
    }
  });
  if (start !== null && timeline.length - start >= 2) runs.push([start, timeline.length]);
  return runs;
}

export function buildMarkup(words, { timeline, delay } = {}) {
  const notes = [];
  const anchors = new Map(); // word index -> note numbers
  const pin = (index, text) => {
    notes.push(text);
    const list = anchors.get(index) || [];
    list.push(notes.length);
    anchors.set(index, list);
  };
  if (delay != null && delay >= 3 && words.length) pin(0, `slow start, ${delay.toFixed(0)} s before the first word`);
  for (const [a, b] of lookAways(timeline)) {
    const idx = words.findIndex((w) => w.start >= a);
    pin(idx === -1 ? words.length : idx, `looked away ${clock(a)}–${clock(b)}`);
  }

  const tokens = [];
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const prev = words[i - 1];
    if (prev && w.start - prev.end >= PAUSE) tokens.push({ kind: "pause", sec: w.start - prev.end });
    (anchors.get(i) || []).forEach((n) => tokens.push({ kind: "ref", n }));
    const n = norm(w.word);
    const pair = prev ? `${norm(prev.word)} ${n}` : "";
    let cls = "";
    if (FILLERS.has(n)) cls = "filler";
    else if (CRUTCH.has(n) || CRUTCH_PAIRS.has(pair) || (n === "like" && /,$/.test(w.word))) cls = "crutch";
    else if (prev && n && n === norm(prev.word)) cls = "repeat";
    else if (w.prob != null && w.prob < 0.45) cls = "lowconf";
    if (cls === "crutch" && CRUTCH_PAIRS.has(pair) && tokens.length) {
      const last = tokens[tokens.length - 1];
      if (last.kind === "word") last.cls = "crutch";
    }
    tokens.push({ kind: "word", text: w.word, cls });
  }
  (anchors.get(words.length) || []).forEach((n) => tokens.push({ kind: "ref", n }));
  return { tokens, notes };
}

export function Transcript({ tokens }) {
  if (!tokens.length) return <p className="notebook"><span className="empty">No speech was picked up for this answer.</span></p>;
  return (
    <p className="notebook">
      {tokens.map((t, i) => {
        if (t.kind === "pause") {
          return (
            <span key={i} className="pause" title={`Pause of ${t.sec.toFixed(1)} seconds`}>
              <b>//</b>{t.sec.toFixed(1)}s
            </span>
          );
        }
        if (t.kind === "ref") return <sup key={i} className="ref">{t.n}</sup>;
        return (
          <span key={i}>
            {i > 0 ? " " : ""}
            <span className={t.cls || undefined}>{t.text}</span>
          </span>
        );
      })}
    </p>
  );
}

export function MarginNotes({ notes }) {
  if (!notes.length) return null;
  return (
    <div className="notes pen" aria-label="Notes in the margin">
      {notes.map((n, i) => (
        <p key={i}><span className="ref">{i + 1}</span>{n}</p>
      ))}
    </div>
  );
}

export function Legend() {
  return (
    <div className="legend" aria-label="How to read the markup">
      <span><span className="filler">um</span>&nbsp; filler sound</span>
      <span><span className="pause"><b>//</b>2.1s</span> pause</span>
      <span><span className="crutch">basically</span>&nbsp; crutch word</span>
      <span><span className="repeat">I</span>&nbsp; repeated word</span>
      <span><span className="lowconf">mumbled</span>&nbsp; hard to make out</span>
    </div>
  );
}
