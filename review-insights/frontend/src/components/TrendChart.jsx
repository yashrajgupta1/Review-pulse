import { query, useApi } from "../api";

// Small monthly chart for the selected theme: bar height = % of that month's reviews mentioning it.
export default function TrendChart({ selection, filters, refreshKey }) {
  const params = { city: filters.city, platform: filters.platform, rating: filters.rating };
  if (selection.type === "theme") params.theme = selection.id;
  if (selection.type === "sub_theme") params.sub_theme = selection.id;
  const { data } = useApi(`/api/trend${query(params)}`, refreshKey);
  if (!data || data.length < 2) return null;

  const share = (n, m) => (m.reviews ? (100 * n) / m.reviews : 0);
  const max = Math.max(...data.map((m) => share(m.mentions, m)), 1);

  return (
    <div className="trend" aria-label="Monthly trend">
      {data.map((m) => (
        <div key={m.month} className="trend-col" title={`${m.label}: ${m.negative} negative, ${m.positive} positive out of ${m.reviews} reviews`}>
          <span className="trend-value">{Math.round(share(m.mentions, m))}%</span>
          <div className="trend-bar" style={{ height: `${(56 * share(m.mentions, m)) / max}px` }}>
            <span className="seg neg" style={{ flexGrow: m.negative }} />
            <span className="seg pos" style={{ flexGrow: m.positive }} />
            <span className="seg neu" style={{ flexGrow: m.neutral }} />
          </div>
          <span className="trend-label">{m.label.slice(0, 3)}</span>
        </div>
      ))}
      <span className="trend-caption muted">% of each month's reviews</span>
    </div>
  );
}
