import { useEffect, useState } from "react";
import { api, query } from "../api";
import TrendChart from "./TrendChart";

const PAGE_SIZE = 20;

// The reviews behind the number the user clicked.
export default function ReviewPanel({ selection, filters, refreshKey, onClear }) {
  const [sentiment, setSentiment] = useState(selection?.sentiment || "");
  const [search, setSearch] = useState("");
  const [state, setState] = useState({ items: [], count: 0, page: 1, loading: true, error: null });

  useEffect(() => setSentiment(selection?.sentiment || ""), [selection]);

  const params = {
    ...filters,
    q: search,
    sentiment: selection && selection.type !== "none" && selection.type !== "ids" ? sentiment : "",
    theme: selection?.type === "theme" ? selection.id : "",
    sub_theme: selection?.type === "sub_theme" ? selection.id : "",
    none: selection?.type === "none" ? "1" : "",
    ids: selection?.type === "ids" ? selection.ids.join(",") : "",
    page_size: PAGE_SIZE,
  };
  if (selection?.type === "ids") Object.assign(params, { month: "", city: "", platform: "", rating: "" });
  const key = query(params);

  const load = (page) => {
    setState((s) => ({ ...s, loading: true, error: null }));
    api(`/api/reviews${query({ ...params, page })}`)
      .then((res) => setState((s) => ({
        items: page === 1 ? res.results : [...s.items, ...res.results],
        count: res.count, page, loading: false, error: null,
      })))
      .catch((error) => setState((s) => ({ ...s, loading: false, error })));
  };

  useEffect(() => { load(1); }, [key, refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const title = selection
    ? selection.parent ? `${selection.parent} › ${selection.name}` : selection.name
    : "All reviews";

  return (
    <section className="card reviews">
      <div className="card-head">
        <div>
          <h2>{title}</h2>
          <span className="muted">
            {state.count} review{state.count === 1 ? "" : "s"}
            {!selection && " · click a theme on the left to see only its reviews"}
          </span>
        </div>
        {selection && <button className="link" onClick={onClear}>Show all reviews</button>}
      </div>

      {selection && (selection.type === "theme" || selection.type === "sub_theme") && (
        <TrendChart selection={selection} filters={filters} refreshKey={refreshKey} />
      )}

      <div className="review-tools">
        {selection && selection.type !== "none" && selection.type !== "ids" && (
          <div className="toggle">
            {[["", "All"], ["negative", "Negative"], ["positive", "Positive"]].map(([v, label]) => (
              <button key={v} className={sentiment === v ? "on" : ""} onClick={() => setSentiment(v)}>{label}</button>
            ))}
          </div>
        )}
        <input type="search" placeholder="Search text..." value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      {state.error && (
        <div className="inline-error">
          Couldn't load reviews: {state.error.message} <button onClick={() => load(1)}>Try again</button>
        </div>
      )}
      {!state.error && state.loading && state.items.length === 0 && <ReviewSkeleton />}
      {!state.loading && !state.error && state.items.length === 0 && (
        <p className="muted empty">No reviews match. Try another sentiment or clear the filters.</p>
      )}

      <ul className="review-list">
        {state.items.map((r) => <ReviewCard key={r.review_id} review={r} highlight={selection} />)}
      </ul>

      {state.items.length < state.count && (
        <button className="more" disabled={state.loading} onClick={() => load(state.page + 1)}>
          {state.loading ? "Loading..." : `Show more (${state.count - state.items.length} left)`}
        </button>
      )}
    </section>
  );
}

function ReviewCard({ review, highlight }) {
  const isHighlighted = (m) =>
    (highlight?.type === "theme" && m.theme_id === highlight.id) ||
    (highlight?.type === "sub_theme" && m.sub_theme_id === highlight.id);
  return (
    <li className="review">
      <div className="review-meta">
        <span className="stars" aria-label={`${review.rating} stars`}>
          {"★".repeat(review.rating || 0)}<span className="stars-off">{"★".repeat(5 - (review.rating || 0))}</span>
        </span>
        <span>{review.city}</span>
        <span>{review.platform === "ios" ? "iOS" : review.platform}</span>
        <span>{review.date}</span>
        <span className="muted">{review.review_id}</span>
      </div>
      <p className="review-text">{review.text}</p>
      <div className="tags">
        {review.status === "pending" && <span className="tag">not analysed yet</span>}
        {review.status === "failed" && <span className="tag">analysis failed</span>}
        {review.status === "done" && review.mentions.length === 0 && <span className="tag">no real content</span>}
        {review.mentions.map((m) => (
          <span key={m.sub_theme_id} className={`tag ${m.sentiment} ${isHighlighted(m) ? "strong" : ""}`}>
            {m.theme} › {m.sub_theme}
          </span>
        ))}
      </div>
    </li>
  );
}

function ReviewSkeleton() {
  return (
    <ul className="review-list">
      {[0, 1, 2].map((i) => <li key={i} className="review skeleton" style={{ height: 88 }} />)}
    </ul>
  );
}
