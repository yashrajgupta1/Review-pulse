// Stacked bar: red = negative, green = positive, grey = neutral. `scale` (0-1) sets the bar length.
export default function SentimentBar({ negative = 0, positive = 0, neutral = 0, scale = 1, thin = false }) {
  const total = negative + positive + neutral || 1;
  const title = `${negative} negative, ${positive} positive${neutral ? `, ${neutral} neutral` : ""}`;
  return (
    <div className={`sbar ${thin ? "sbar-thin" : ""}`} title={title}>
      <div className="sbar-fill" style={{ width: `${Math.max(scale * 100, 4)}%` }}>
        <span className="seg neg" style={{ flexGrow: negative / total }} />
        <span className="seg pos" style={{ flexGrow: positive / total }} />
        <span className="seg neu" style={{ flexGrow: neutral / total }} />
      </div>
    </div>
  );
}
