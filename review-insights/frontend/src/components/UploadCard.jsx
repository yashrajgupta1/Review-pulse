import { useState } from "react";
import { api } from "../api";

export default function UploadCard({ onUploaded, compact = false }) {
  const [state, setState] = useState({ busy: false, message: "", error: "" });

  const upload = async (file) => {
    if (!file) return;
    setState({ busy: true, message: "", error: "" });
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await api("/api/import", { method: "POST", body: form });
      const skipped = res.skipped.length ? ` (${res.skipped.length} rows skipped)` : "";
      setState({ busy: false, message: `Imported ${res.imported} reviews${skipped}.`, error: "" });
      onUploaded();
    } catch (e) {
      setState({ busy: false, message: "", error: e.message });
    }
  };

  const input = (
    <label className="button">
      {state.busy ? "Uploading..." : compact ? "Upload CSV" : "Choose a CSV file"}
      <input type="file" accept=".csv,text/csv" hidden disabled={state.busy}
             onChange={(e) => { upload(e.target.files[0]); e.target.value = ""; }} />
    </label>
  );

  if (compact) {
    return (
      <span className="upload-compact">
        {input}
        {state.error && <span className="error-text"> {state.error}</span>}
      </span>
    );
  }
  return (
    <div className="card empty-state">
      <h2>No reviews yet</h2>
      <p>Upload app-store reviews as a CSV with the columns
        <code> review_id, date, city, platform, rating, review_text</code>.</p>
      {input}
      {state.message && <p className="ok-text">{state.message}</p>}
      {state.error && <p className="error-text">{state.error}</p>}
    </div>
  );
}
