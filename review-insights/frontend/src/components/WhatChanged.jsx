import { query, useApi } from "../api";

// The feature I chose: which complaints grew or shrank this month compared with last month.
export default function WhatChanged({ filters, refreshKey, onSelect }) {
  const { data, error, loading } = useApi(
    `/api/changes${query({ city: filters.city, platform: filters.platform, rating: filters.rating, month: filters.month })}`,
    refreshKey,
  );

  if (error) return <div className="card"><p className="error-text">Couldn't load changes: {error.message}</p></div>;
  if (!data) return loading ? <div className="card skeleton" style={{ height: 120 }} /> : null;
  if (!data.month) return null;

  const select = (c) => onSelect({ type: "sub_theme", id: c.sub_theme_id, name: c.sub_theme, parent: c.theme, sentiment: "negative" });
  const nothing = !data.rising.length && !data.falling.length && !data.new.length;

  return (
    <section className="card changes">
      <div className="card-head">
        <h2>What changed in {data.month_label}</h2>
        <span className="muted">
          {data.previous_month_label
            ? `vs ${data.previous_month_label} · % of each month's reviews that complain about it`
            : "No earlier month to compare with"}
        </span>
      </div>
      {nothing && <p className="muted">No complaint moved by much this month.</p>}
      <div className="changes-grid">
        {data.rising.length > 0 && (
          <div>
            <h3 className="neg-text">Getting worse</h3>
            {data.rising.map((c) => <ChangeRow key={c.sub_theme_id} c={c} up onClick={() => select(c)} />)}
          </div>
        )}
        {data.falling.length > 0 && (
          <div>
            <h3 className="pos-text">Getting better</h3>
            {data.falling.map((c) => <ChangeRow key={c.sub_theme_id} c={c} onClick={() => select(c)} />)}
          </div>
        )}
        {data.new.length > 0 && (
          <div>
            <h3>New complaints</h3>
            {data.new.map((c) => (
              <button key={c.sub_theme_id} className="change-row" onClick={() => select(c)}>
                <span><b>{c.sub_theme}</b> <span className="muted">{c.theme}</span></span>
                <span className="badge">{c.this_month} reviews</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

function ChangeRow({ c, up, onClick }) {
  return (
    <button className="change-row" onClick={onClick} title={`${c.this_month} reviews this month, ${c.previous_month} last month`}>
      <span><b>{c.sub_theme}</b> <span className="muted">{c.theme}</span></span>
      <span className={up ? "neg-text" : "pos-text"}>
        {c.previous_share}% → {c.this_share}% <b>{up ? "▲" : "▼"} {Math.abs(c.change_pp)} pts</b>
      </span>
    </button>
  );
}
