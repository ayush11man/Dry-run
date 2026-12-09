import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api.js";

function Trend({ items }) {
  const pts = items.filter((i) => i.scores?.overall != null).slice().reverse();
  if (pts.length < 2) return null;
  const w = 520, h = 110, pad = 10;
  const vals = pts.map((p) => p.scores.overall);
  const lo = Math.max(0, Math.min(...vals, 70) - 8), hi = Math.min(100, Math.max(...vals, 70) + 8);
  const x = (i) => pad + (i / (pts.length - 1)) * (w - 2 * pad);
  const y = (v) => h - pad - ((v - lo) / (hi - lo)) * (h - 2 * pad);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.scores.overall).toFixed(1)}`).join(" ");
  const first = pts[0].scores.overall, last = pts[pts.length - 1].scores.overall;
  const change = Math.round(last - first);
  return (
    <figure className="trend">
      <svg width="100%" viewBox={`0 0 ${w} ${h}`} role="img"
           aria-label={`Overall score over your last ${pts.length} interviews, from ${Math.round(first)} to ${Math.round(last)}`}
           style={{ maxWidth: w }}>
        <line x1="0" x2={w} y1={y(70)} y2={y(70)} stroke="var(--rule)" strokeDasharray="4 4" />
        <path d={d} fill="none" stroke="var(--ink)" strokeWidth="2" />
        {pts.map((p, i) => <circle key={p.id} cx={x(i)} cy={y(p.scores.overall)} r="3.5" fill="var(--ink)" />)}
        <text x={w - 2} y={y(70) - 5} textAnchor="end" fontSize="11" fill="var(--ink-3)">70</text>
      </svg>
      <figcaption style={{ color: "var(--ink-2)", fontSize: ".9rem" }}>
        Overall score across your last {pts.length} interviews: {change >= 0 ? "up" : "down"} {Math.abs(change)} points.
        The dashed line marks 70, a good score.
      </figcaption>
    </figure>
  );
}

const fmt = (t) => new Date(t * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const statusText = { in_progress: "not finished", evaluating: "being marked", failed: "couldn't be marked" };

export default function History() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.list().then(setItems).catch((e) => setError(e.message)); }, []);

  return (
    <div className="history">
      <h1>Your practice log</h1>
      <p className="lead">Every interview you've done in this browser.</p>
      {error && <p className="notice error">{error}</p>}
      {items && items.length === 0 && (
        <div className="empty-state">
          <h2>Nothing here yet</h2>
          <p>Your first practice interview takes about ten minutes. The report shows up here when it's marked.</p>
          <Link className="btn" to="/practice">Start a practice interview</Link>
        </div>
      )}
      {items && items.length > 0 && (
        <>
          <Trend items={items} />
          <table className="log">
            <thead>
              <tr>
                <th scope="col">Date</th><th scope="col">Role</th><th scope="col" className="hide-sm">Kind</th>
                <th scope="col">Overall</th><th scope="col" className="hide-sm">Content</th>
                <th scope="col" className="hide-sm">Communication</th><th scope="col" className="hide-sm">Body language</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.id}>
                  <td>{fmt(it.created)}</td>
                  <td><Link to={it.status === "in_progress" ? `/interview/${it.id}` : `/report/${it.id}`}>{it.role}</Link></td>
                  <td className="hide-sm">{it.interview_type === "hr" ? "HR" : it.interview_type}, {it.difficulty}</td>
                  {it.scores ? (
                    <>
                      <td className="overall">{Math.round(it.scores.overall)}</td>
                      <td className="n hide-sm">{Math.round(it.scores.content ?? 0)}</td>
                      <td className="n hide-sm">{Math.round(it.scores.communication ?? 0)}</td>
                      <td className="n hide-sm">{it.scores.body_language == null ? "–" : Math.round(it.scores.body_language)}</td>
                    </>
                  ) : <td colSpan={4} style={{ color: "var(--ink-2)" }}>{statusText[it.status] || it.status}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
