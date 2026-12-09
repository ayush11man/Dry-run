// Small pieces of the evaluation sheet: the hand-circled score, score rows,
// and the eye-contact strip.

export function verdict(score) {
  if (score == null) return "not measured";
  if (score >= 85) return "excellent";
  if (score >= 70) return "good";
  if (score >= 55) return "fair";
  if (score >= 40) return "needs work";
  return "weak";
}

export function ScoreCircle({ score }) {
  return (
    <div className="score-circle" role="img" aria-label={`Overall score ${Math.round(score ?? 0)} out of 100`}>
      <svg viewBox="0 0 176 136" aria-hidden="true">
        <path d="M140 30 C118 8 52 6 26 34 C4 58 18 106 70 118 C120 128 166 104 162 64 C159 40 136 22 104 16" />
      </svg>
      <span className="n">{Math.round(score ?? 0)}</span>
      <span className="of">/100</span>
    </div>
  );
}

const AREAS = [
  ["content", "Content"],
  ["communication", "Communication"],
  ["confidence", "Confidence"],
  ["body_language", "Body language"],
];

export function AreaRows({ scores }) {
  return (
    <table className="areas">
      <tbody>
        {AREAS.map(([k, label]) => {
          const v = scores?.[k];
          return (
            <tr key={k}>
              <td className="label">{label}</td>
              <td><div className="bar" aria-hidden="true"><i style={{ width: `${v ?? 0}%` }} /></div></td>
              <td className="num">{v == null ? "–" : Math.round(v)}</td>
              <td className="verdict pen">{verdict(v)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function EyeStrip({ timeline }) {
  const values = timeline || [];
  if (values.filter((v) => v != null).length < 2) return null;
  const pct = Math.round((100 * values.filter((v) => v != null && v >= 0.5).length) /
    Math.max(1, values.filter((v) => v != null).length));
  return (
    <div className="strip">
      <h3>Eye contact, second by second</h3>
      <div className="strip-row" role="img"
           aria-label={`Looking at the camera for ${pct}% of the answer. Red marks are seconds spent looking away.`}>
        {values.map((v, i) => (
          <i key={i} className={v == null ? "none" : v < 0.5 ? "away" : ""}
             style={{ height: `${v == null ? 20 : 40 + 60 * v}%` }} title={`${i}s`} />
        ))}
      </div>
      <div className="strip-axis" style={{ "--n": values.length }}>
        <span>0 s</span><span>{values.length} s</span>
      </div>
    </div>
  );
}
