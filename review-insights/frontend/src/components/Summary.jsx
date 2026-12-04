import { pct } from "../api";

// The one-line answer: how many reviews, how negative, the biggest complaint.
export default function Summary({ data, onSelect }) {
  if (!data || data.total_reviews === 0) return null;
  const subs = data.themes.flatMap((t) => t.sub_themes.map((s) => ({ ...s, theme: t.name, theme_id: t.id })));
  const worst = [...subs].sort((a, b) => b.negative - a.negative)[0];
  const best = [...subs].sort((a, b) => b.positive - a.positive)[0];
  const neg = data.themes.reduce((n, t) => n + t.negative, 0);
  const all = data.themes.reduce((n, t) => n + t.negative + t.positive + t.neutral, 0);

  return (
    <div className="summary">
      <div className="stat">
        <span className="stat-value">{data.total_reviews}</span>
        <span className="stat-label">reviews</span>
      </div>
      <div className="stat">
        <span className="stat-value neg-text">{pct(neg, all)}%</span>
        <span className="stat-label">of topic mentions are negative</span>
      </div>
      {worst?.negative > 0 && (
        <button className="stat clickable" onClick={() => onSelect({ type: "sub_theme", id: worst.id, name: worst.name, parent: worst.theme, sentiment: "negative" })}>
          <span className="stat-value small">{worst.name}</span>
          <span className="stat-label">biggest complaint: {worst.negative} reviews ({pct(worst.negative, data.total_reviews)}%)</span>
        </button>
      )}
      {best?.positive > 0 && (
        <button className="stat clickable" onClick={() => onSelect({ type: "sub_theme", id: best.id, name: best.name, parent: best.theme, sentiment: "positive" })}>
          <span className="stat-value small pos-text">{best.name}</span>
          <span className="stat-label">most praised: {best.positive} reviews</span>
        </button>
      )}
    </div>
  );
}
