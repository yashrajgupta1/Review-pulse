import { useState } from "react";
import { postJson } from "../api";

const EXAMPLES = [
  "Which city complains most about delivery?",
  "How did complaints change month by month?",
  "What do happy customers praise most?",
];

export default function AskBox({ enabled, onShowReviews }) {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState({ loading: false, result: null, error: "" });

  const ask = async (q) => {
    const text = (q ?? question).trim();
    if (!text) return;
    setQuestion(text);
    setState({ loading: true, result: null, error: "" });
    try {
      setState({ loading: false, result: await postJson("/api/ask", { question: text }), error: "" });
    } catch (e) {
      setState({ loading: false, result: null, error: e.message });
    }
  };

  return (
    <section className="card ask">
      <form onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input value={question} onChange={(e) => setQuestion(e.target.value)} disabled={!enabled}
               placeholder={enabled ? "Ask a question about the reviews..." : "Ask needs an LLM key and analysed reviews"} />
        <button type="submit" disabled={!enabled || state.loading}>{state.loading ? "Thinking..." : "Ask"}</button>
      </form>
      {enabled && !state.result && !state.loading && (
        <div className="examples">
          {EXAMPLES.map((e) => <button key={e} className="chip" onClick={() => ask(e)}>{e}</button>)}
        </div>
      )}
      {state.error && <p className="error-text">{state.error}</p>}
      {state.result && (
        <div className="answer">
          <p>{state.result.answer}</p>
          {state.result.evidence_review_ids.length > 0 && (
            <button className="link" onClick={() => onShowReviews(state.result.evidence_review_ids)}>
              Show the {state.result.evidence_review_ids.length} example reviews
            </button>
          )}
          <p className="muted small">Numbers are counted from the database; the LLM only reads the question.</p>
        </div>
      )}
    </section>
  );
}
