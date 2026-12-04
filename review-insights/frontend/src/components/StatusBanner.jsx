import { useState } from "react";
import { api } from "../api";

// Explains what the app is doing right now: no key, analysing, failed, partly failed.
export default function StatusBanner({ status, onChange }) {
  const [busy, setBusy] = useState(false);
  const job = status?.latest_job;
  if (!status || !job) return null;

  const retry = async () => {
    setBusy(true);
    try {
      await api(`/api/jobs/${job.id}/retry`, { method: "POST" });
      onChange();
    } finally {
      setBusy(false);
    }
  };

  if (job.status === "waiting_for_key" || (!status.llm.configured && job.status === "queued")) {
    return (
      <div className="banner warn">
        <strong>Themes are paused: no LLM key is configured.</strong>
        <p>
          {status.reviews} reviews are imported, but finding themes needs an LLM. Add a key to <code>.env</code>{" "}
          (<code>GEMINI_API_KEY</code>, <code>OPENAI_API_KEY</code>, <code>GROQ_API_KEY</code> or{" "}
          <code>ANTHROPIC_API_KEY</code>) and run <code>docker compose up</code> again. Analysis then continues by itself.
        </p>
      </div>
    );
  }

  if (job.status === "queued" || job.status === "discovering" || job.status === "labelling") {
    const done = job.processed_reviews;
    const label =
      job.status === "labelling" ? `Tagging reviews: ${done} of ${job.total_reviews}` : "Reading reviews to find the themes...";
    return (
      <div className="banner info">
        <strong>{label}</strong>
        <div className="progress">
          <div
            className={`progress-fill ${job.status !== "labelling" ? "indeterminate" : ""}`}
            style={{ width: job.status === "labelling" ? `${(100 * done) / (job.total_reviews || 1)}%` : "30%" }}
          />
        </div>
        <p className="muted">Numbers below update as reviews are tagged.</p>
      </div>
    );
  }

  if (job.status === "failed") {
    return (
      <div className="banner error">
        <strong>Theme analysis stopped.</strong>
        <p>{job.error}</p>
        <button onClick={retry} disabled={busy}>{busy ? "Retrying..." : "Retry"}</button>
      </div>
    );
  }

  if (job.failed_reviews > 0) {
    return (
      <div className="banner warn">
        <strong>{job.failed_reviews} review(s) could not be analysed</strong> (the LLM did not answer for them).
        <button onClick={retry} disabled={busy}>{busy ? "Retrying..." : "Retry those"}</button>
      </div>
    );
  }
  return null;
}
