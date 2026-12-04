import { useEffect, useState } from "react";
import { api, query, useApi } from "./api";
import AskBox from "./components/AskBox";
import Filters from "./components/Filters";
import ReviewPanel from "./components/ReviewPanel";
import StatusBanner from "./components/StatusBanner";
import Summary from "./components/Summary";
import ThemeList from "./components/ThemeList";
import UploadCard from "./components/UploadCard";
import WhatChanged from "./components/WhatChanged";

const NO_FILTERS = { month: "", city: "", platform: "", rating: "" };
const RUNNING = ["queued", "discovering", "labelling"];

export default function App() {
  const [status, setStatus] = useState(null);
  const [statusError, setStatusError] = useState(null);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [selection, setSelection] = useState(null); // {type: theme|sub_theme|none|ids, id, name, ...}

  // Poll the status while an analysis is running, so counts fill in live.
  const loadStatus = () => api("/api/status").then((s) => { setStatus(s); setStatusError(null); }).catch(setStatusError);
  useEffect(() => { loadStatus(); }, []);
  const running = RUNNING.includes(status?.latest_job?.status) && status?.llm.configured;
  useEffect(() => {
    if (!running && !statusError) return undefined;
    const timer = setInterval(loadStatus, 2500);
    return () => clearInterval(timer);
  }, [running, statusError]);

  const refreshKey = `${status?.analysed}-${status?.latest_job?.id}-${status?.latest_job?.status}`;
  const hasData = status?.reviews > 0;
  const options = useApi(hasData ? "/api/filters" : null, status?.reviews);
  const themes = useApi(hasData ? `/api/themes${query(filters)}` : null, refreshKey);

  if (statusError && !status) {
    return (
      <Shell>
        <div className="banner error">
          <strong>Can't reach the backend.</strong>
          <p>{statusError.message}. It may still be starting; retrying every few seconds.</p>
        </div>
      </Shell>
    );
  }
  if (!status) return <Shell><div className="card skeleton" style={{ height: 160 }} /></Shell>;

  return (
    <Shell status={status} onUploaded={loadStatus}>
      <StatusBanner status={status} onChange={loadStatus} />

      {!hasData && <UploadCard onUploaded={loadStatus} />}

      {hasData && (
        <>
          <div className="toolbar">
            <Filters options={options.data} filters={filters} onChange={setFilters} />
          </div>

          {themes.error && (
            <div className="inline-error">
              Couldn't load themes: {themes.error.message} <button onClick={themes.reload}>Try again</button>
            </div>
          )}
          {!themes.data && themes.loading && <div className="card skeleton" style={{ height: 90 }} />}
          {themes.data && <Summary data={themes.data} onSelect={setSelection} />}

          <AskBox enabled={status.llm.configured && status.analysed > 0}
                  onShowReviews={(ids) => setSelection({ type: "ids", ids, name: "Reviews behind the answer" })} />

          {status.analysed > 0 && <WhatChanged filters={filters} refreshKey={refreshKey} onSelect={setSelection} />}

          <div className="main-grid">
            {themes.data ? (
              <ThemeList data={themes.data} analysed={status.analysed} selection={selection} onSelect={setSelection} />
            ) : (
              <div className="card skeleton" style={{ height: 400 }} />
            )}
            <ReviewPanel selection={selection} filters={filters} refreshKey={refreshKey} onClear={() => setSelection(null)} />
          </div>
        </>
      )}
    </Shell>
  );
}

function Shell({ status, onUploaded, children }) {
  const llm = status?.llm;
  return (
    <div className="app">
      <header className="header">
        <div>
          <h1>Zesto · Review Insights</h1>
          <span className="muted">What customers talk about, and how they feel about it</span>
        </div>
        {status && (
          <div className="header-right">
            <span className={`pill ${llm.configured ? "ok" : "warn"}`}>
              {llm.configured ? `LLM: ${llm.provider} · ${llm.model}` : "No LLM key configured"}
            </span>
            {status.reviews > 0 && <a className="button ghost" href="/api/export/labels.csv">Download labels CSV</a>}
            {status.reviews > 0 && <UploadCard compact onUploaded={onUploaded} />}
          </div>
        )}
      </header>
      <main>{children}</main>
    </div>
  );
}
