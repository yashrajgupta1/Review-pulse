import { useState } from "react";
import { pct } from "../api";
import SentimentBar from "./SentimentBar";

export default function ThemeList({ data, analysed, selection, onSelect }) {
  const [sortBy, setSortBy] = useState("reviews");
  const [open, setOpen] = useState({});

  const themes = [...data.themes].sort((a, b) => b[sortBy] - a[sortBy]);
  const max = Math.max(...themes.map((t) => t.reviews), 1);
  const isSelected = (type, id) => selection?.type === type && selection.id === id;

  return (
    <section className="card themes">
      <div className="card-head">
        <h2>Themes</h2>
        <div className="toggle">
          <button className={sortBy === "reviews" ? "on" : ""} onClick={() => setSortBy("reviews")}>Most mentioned</button>
          <button className={sortBy === "negative" ? "on" : ""} onClick={() => setSortBy("negative")}>Most negative</button>
        </div>
      </div>
      <div className="legend"><span className="dot neg" /> negative <span className="dot pos" /> positive <span className="dot neu" /> neutral</div>

      {themes.length === 0 && (
        <p className="muted">
          {!analysed ? "Themes appear here once reviews are analysed." : "No themes match these filters."}
        </p>
      )}

      {themes.map((t) => (
        <div key={t.id} className="theme">
          <div className={`theme-row ${isSelected("theme", t.id) ? "selected" : ""}`}>
            <button className="chevron" onClick={() => setOpen({ ...open, [t.id]: !open[t.id] })}
                    aria-label={open[t.id] ? "Hide sub-themes" : "Show sub-themes"}>
              {open[t.id] ? "▾" : "▸"}
            </button>
            <button className="theme-main" onClick={() => onSelect({ type: "theme", id: t.id, name: t.name })} title={t.description}>
              <span className="theme-name">
                {t.name} {t.source === "emerged" && <span className="badge new">new topic</span>}
              </span>
              <span className="theme-count">
                {t.reviews} reviews · <span className="neg-text">{pct(t.negative, t.reviews)}% negative</span>
              </span>
              <SentimentBar negative={t.negative} positive={t.positive} neutral={t.neutral} scale={t.reviews / max} />
            </button>
          </div>
          {open[t.id] && (
            <div className="subs">
              {t.sub_themes.map((s) => (
                <button key={s.id} className={`sub-row ${isSelected("sub_theme", s.id) ? "selected" : ""}`}
                        onClick={() => onSelect({ type: "sub_theme", id: s.id, name: s.name, parent: t.name })} title={s.description}>
                  <span className="sub-name">
                    {s.name} {s.source === "emerged" && <span className="badge new">new</span>}
                  </span>
                  <span className="sub-count">{s.reviews} · <span className="neg-text">{s.negative}</span> / <span className="pos-text">{s.positive}</span></span>
                  <SentimentBar thin negative={s.negative} positive={s.positive} neutral={s.neutral} scale={s.reviews / max} />
                </button>
              ))}
            </div>
          )}
        </div>
      ))}

      {data.no_content_reviews > 0 && (
        <button className={`sub-row none-row ${selection?.type === "none" ? "selected" : ""}`}
                onClick={() => onSelect({ type: "none", name: "No real content" })}>
          <span className="sub-name muted">No real content ("ok", emoji, gibberish)</span>
          <span className="sub-count muted">{data.no_content_reviews}</span>
        </button>
      )}
    </section>
  );
}
