const RATINGS = [
  { value: "", label: "All ratings" },
  { value: "1,2", label: "1-2 stars (unhappy)" },
  { value: "3", label: "3 stars" },
  { value: "4,5", label: "4-5 stars (happy)" },
  { value: "1", label: "1 star" }, { value: "2", label: "2 stars" },
  { value: "4", label: "4 stars" }, { value: "5", label: "5 stars" },
];

export default function Filters({ options, filters, onChange }) {
  const set = (key) => (e) => onChange({ ...filters, [key]: e.target.value });
  const active = Object.values(filters).some(Boolean);
  return (
    <div className="filters">
      <select value={filters.month} onChange={set("month")} aria-label="Month">
        <option value="">All months</option>
        {options?.months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
      </select>
      <select value={filters.city} onChange={set("city")} aria-label="City">
        <option value="">All cities</option>
        {options?.cities.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
      <select value={filters.platform} onChange={set("platform")} aria-label="Platform">
        <option value="">All platforms</option>
        {options?.platforms.map((p) => <option key={p} value={p}>{p === "ios" ? "iOS" : p[0].toUpperCase() + p.slice(1)}</option>)}
      </select>
      <select value={filters.rating} onChange={set("rating")} aria-label="Rating">
        {RATINGS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
      </select>
      {active && (
        <button className="link" onClick={() => onChange({ month: "", city: "", platform: "", rating: "" })}>
          Clear filters
        </button>
      )}
    </div>
  );
}
