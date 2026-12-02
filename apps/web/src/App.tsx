import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  HUB_LABELS, downloadDeliveryReport, followDeliveryRun, getDeliveryRun, listDeliveryRuns, startDeliveryRun,
  type Actor, type Analysis, type CapacityReading, type DeliveryRun, type Observation, type PolicyFinding, type RunEvent, type RunStatus,
  type RunSummary, type WorkspaceActor,
} from "./api";
import { PurchaseApprovals } from "./PurchaseApprovals";

const DEFAULT_QUESTION = "Why did our on-time delivery rate decrease last month?";
const PRESET_QUESTIONS = [
  { label: "Explain the decline", question: DEFAULT_QUESTION },
  { label: "Compare East Hub", question: "Compare East Hub on-time delivery in November and December 2025." },
  { label: "Look up meal policy", question: "What is the domestic meal reimbursement cap?" },
  { label: "Check East Hub sort capacity", question: "Summarize East December congestion and our escalation rule." },
  {
    label: "Compare delivery and check policy",
    question: "Why did on-time delivery drop last month? And what is the warehouse escalation rule?",
  },
];
const numberFormat = new Intl.NumberFormat("en-SG");
const moneyFormat = new Intl.NumberFormat("en-SG", { style: "currency", currency: "SGD", currencyDisplay: "code" });
const monthFormat = new Intl.DateTimeFormat("en-SG", { month: "short", year: "numeric", timeZone: "UTC" });
const runTimeFormat = new Intl.DateTimeFormat("en-SG", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Singapore",
});
const RUN_LABELS: Record<RunStatus, string> = {
  queued: "Queued", running: "Running", completed: "Completed", failed: "Failed",
};
const RUN_EVENTS: Partial<Record<string, string>> = {
  "run.queued": "Investigation queued",
  "run.started": "Investigation started",
  "run.restarted": "Investigation restarted",
  "delivery.intent_resolved": "Delivery metric identified",
  "delivery.model_checking": "Local model checking the request",
  "delivery.model_confirmed": "Local model confirmed the comparison",
  "delivery.model_clarification": "Local model requested clarification",
  "delivery.model_fallback": "Local model check failed. Used the rule-based fallback",
  "delivery.query_validated": "Query scope and dates checked",
  "delivery.query_completed": "Delivery query finished",
  "delivery.analysis_ready": "Analysis prepared",
  "capacity.query_completed": "Sort capacity query finished",
  "policy.lookup_started": "Looking up the policy",
  "policy.lookup_completed": "Policy lookup finished",
  "run.completed": "Investigation completed",
  "run.failed": "Investigation ended with an error",
};

function formatMonth(month: string) {
  return monthFormat.format(new Date(month + "-01T00:00:00Z"));
}

function formatRate(value: number | null) {
  return value === null ? "Unavailable" : value.toFixed(1) + "%";
}

function formatChange(value: number) {
  const sign = value < 0 ? "−" : value > 0 ? "+" : "";
  return sign + Math.abs(value).toFixed(1) + " pp";
}

function DeliveryChart({ observations }: { observations: Observation[] }) {
  return (
    <figure className="chart">
      <figcaption>On-time delivery rate</figcaption>
      {observations.map((row) => (
        <div className="chart-row" key={row.month}>
          <span>{formatMonth(row.month)}</span>
          <div className="chart-track" aria-hidden="true">
            <div className="chart-fill" style={{ width: (row.rate_percent ?? 0) + "%" }} />
          </div>
          <strong>{formatRate(row.rate_percent)}</strong>
        </div>
      ))}
      <div className="chart-scale" aria-hidden="true"><span>0%</span><span>50%</span><span>100%</span></div>
    </figure>
  );
}

function DeliveryTable({ observations }: { observations: Observation[] }) {
  return (
    <div className="table-wrap">
      <table>
        <caption>Delivery counts by reporting month</caption>
        <thead><tr><th scope="col">Period</th><th scope="col">On time</th><th scope="col">Eligible</th><th scope="col">Rate</th></tr></thead>
        <tbody>
          {observations.map((row) => (
            <tr key={row.month}>
              <th scope="row">{formatMonth(row.month)}</th>
              <td>{numberFormat.format(row.on_time)}</td>
              <td>{numberFormat.format(row.eligible)}</td>
              <td>{formatRate(row.rate_percent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CapacityTable({ readings }: { readings: CapacityReading[] }) {
  return (
    <div className="table-wrap">
      <table>
        <caption>Sort capacity by day</caption>
        <thead>
          <tr><th scope="col">Day</th><th scope="col">Hub</th><th scope="col">Sort load</th>
            <th scope="col">Capacity</th><th scope="col">Utilization</th></tr>
        </thead>
        <tbody>
          {readings.map((row) => (
            <tr key={row.day + row.hub}>
              <th scope="row"><time dateTime={row.day}>{row.day}</time></th>
              <td>{HUB_LABELS[row.hub]}</td>
              <td>{numberFormat.format(row.sort_load)}</td>
              <td>{numberFormat.format(row.available_capacity)}</td>
              <td>{formatRate(row.utilization_percent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ResultPanel({ result, busy, progress, error }: {
  result: Analysis | null; busy: boolean; progress: RunEvent[]; error: string | null;
}) {
  const latest = result?.observations.at(-1);
  const step = progress.at(-1);
  return (
    <section className="panel results" id="results" aria-labelledby="results-title">
      <div className="panel-heading">
        <h2 id="results-title">Analysis</h2>
        {result?.status === "complete" && (result.evidence || result.capacity) && (
          <span className="result-state">Query completed</span>
        )}
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      <p className="notice progress-message" role="status">
        {busy ? (step ? RUN_EVENTS[step.name] : "Opening investigation…") : ""}
      </p>
      {progress.length > 0 && (
        <details className="run-progress">
          <summary>Investigation progress</summary>
          <ol>
            {progress.map((event) => <li key={event.sequence}>{RUN_EVENTS[event.name]}</li>)}
          </ol>
        </details>
      )}
      {!result && !busy && !error && (
        <div className="empty">
          <span className="empty-mark" aria-hidden="true"><i /><i /><i /></span>
          <h3>Ready to investigate</h3>
          <p>Run a question to see the comparison, delivery counts, and supporting evidence.</p>
        </div>
      )}
      {result && <p className={result.status === "complete" ? "result-summary" : "notice"} role="status">{result.summary}</p>}
      {result?.status === "complete" && latest && (
        <>
          <div className="stats">
            <div className="stat"><span>{formatMonth(latest.month)} on time</span><strong>{formatRate(latest.rate_percent)}</strong></div>
            {result.change_pp !== null && (
              <div className="stat"><span>Change in rate</span><strong className={result.change_pp < 0 ? "negative" : ""}>{formatChange(result.change_pp)}</strong></div>
            )}
            {result.contribution && (
              <div className="stat"><span>{result.contribution.hub_label} contribution</span><strong>{result.contribution.additional_late} of {result.contribution.network_additional_late}</strong><small>additional late deliveries</small></div>
            )}
          </div>
          <DeliveryChart observations={result.observations} />
        </>
      )}
      {!!result?.observations.length && <DeliveryTable observations={result.observations} />}
      {!!result?.capacity?.readings.length && <CapacityTable readings={result.capacity.readings} />}
    </section>
  );
}

function PolicyEvidence({ finding }: { finding: PolicyFinding }) {
  const { citation, meal_cap: meal } = finding;
  return (
    <section className="policy-evidence" aria-labelledby="policy-title">
      <h3 id="policy-title">Policy evidence</h3>
      {meal && <p><strong>{moneyFormat.format(meal.amount_cents / 100)}</strong>
        {meal.verdict === "above_cap" ? " exceeds " : " is within "}the {moneyFormat.format(meal.cap_cents / 100)} reimbursement cap.</p>}
      {citation ? (
        <>
          <p><strong>{citation.title}</strong></p>
          <p>{citation.doc_key} · v{citation.revision} · Section {citation.section}</p>
          {finding.method === "semantic" && <p>Matched by local semantic search</p>}
          <p>Effective from <time dateTime={citation.effective_from}>{citation.effective_from}</time></p>
          <blockquote>{citation.excerpt}</blockquote>
        </>
      ) : (
        <p>No applicable clause was found in the policies available to this demo identity.</p>
      )}
      {finding.as_of && <p>Policy date <time dateTime={finding.as_of}>{finding.as_of}</time></p>}
    </section>
  );
}

function ReportDownloads({ runId, actor }: { runId: string; actor: Actor }) {
  const request = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function download(format: "csv" | "html") {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError(null);
    try {
      await downloadDeliveryReport(runId, format, actor, controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "The report could not be downloaded.");
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <>
      <div className="report-downloads">
        <button className="purchase-secondary" type="button" disabled={busy} onClick={() => void download("csv")}>
          Download CSV
        </button>
        <button className="purchase-secondary" type="button" disabled={busy} onClick={() => void download("html")}>
          Download printable report
        </button>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
    </>
  );
}

function EvidencePanel({ result, runId, actor }: { result: Analysis | null; runId: string | null; actor: Actor }) {
  const evidence = result?.evidence ?? result?.capacity;
  return (
    <aside className="panel evidence" id="evidence" aria-labelledby="evidence-title">
      <div className="panel-heading"><h2 id="evidence-title">Evidence</h2></div>
      {!evidence && !result?.policy && (
        <p className="evidence-empty">The dataset, query, and access scope appear here after an analysis.</p>
      )}
      {evidence && (
        <>
          <dl className="metadata">
            <div><dt>Dataset</dt><dd><code>{evidence.dataset}</code></dd></div>
            <div><dt>Authorized hubs</dt><dd>{evidence.scope.map((hub) => HUB_LABELS[hub]).join(", ")}</dd></div>
            <div><dt>Result rows</dt><dd>{"grouped_rows" in evidence ? evidence.grouped_rows.length : evidence.readings.length}</dd></div>
            <div><dt>Reporting time zone</dt><dd>Asia/Singapore</dd></div>
          </dl>
          <details className="sql">
            <summary>View executed SQL</summary>
            <pre><code>{evidence.query}</code></pre>
          </details>
        </>
      )}
      {result?.policy && <PolicyEvidence finding={result.policy} />}
      {runId && result?.status === "complete" && result.evidence && <ReportDownloads key={runId} runId={runId} actor={actor} />}
      {(result?.evidence || (!result?.capacity && !result?.policy)) && (
        <div className="definition">
          <h3>What counts as on time?</h3>
          <p>A delivery completed at or before its promise time. The reporting month comes from the promise date in Singapore.</p>
        </div>
      )}
    </aside>
  );
}

function RunHistory({ runs, unavailable, onOpen }: {
  runs: RunSummary[]; unavailable: boolean; onOpen: (id: string) => void;
}) {
  return (
    <section className="panel run-history" id="history" aria-labelledby="history-title">
      <div className="panel-heading"><h2 id="history-title">Recent investigations</h2></div>
      {unavailable ? <p>History is temporarily unavailable.</p> : runs.length === 0 ? (
        <p>No saved investigations for this demo identity yet.</p>
      ) : (
        <ul className="run-list">
          {runs.map((run) => (
            <li key={run.run_id}>
              <button type="button" onClick={() => onOpen(run.run_id)}>{run.question}</button>
              <time dateTime={run.created_at}>{runTimeFormat.format(new Date(run.created_at))}</time>
              <span className={"run-status status-" + run.status}>{RUN_LABELS[run.status]}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function App() {
  const [question, setQuestion] = useState(DEFAULT_QUESTION);
  const [actor, setActor] = useState<WorkspaceActor>("analyst");
  const [busy, setBusy] = useState(false);
  const [completedRun, setCompletedRun] = useState<DeliveryRun | null>(null);
  const result = completedRun?.result ?? null;
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<RunEvent[]>([]);
  const [history, setHistory] = useState<{ actor: Actor; runs: RunSummary[]; unavailable: boolean } | null>(null);
  const [historyVersion, setHistoryVersion] = useState(0);
  const request = useRef<AbortController | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => () => request.current?.abort(), []);

  useEffect(() => {
    if (actor === "east-manager") return;
    const controller = new AbortController();
    listDeliveryRuns(actor, controller.signal).then((runs) => {
      if (!controller.signal.aborted) {
        setHistory({ actor, runs, unavailable: false });
      }
    }).catch(() => {
      if (!controller.signal.aborted) setHistory({ actor, runs: [], unavailable: true });
    });
    return () => controller.abort();
  }, [actor, historyVersion]);

  function changeActor(nextActor: WorkspaceActor) {
    request.current?.abort();
    request.current = null;
    setActor(nextActor);
    setBusy(false);
    setCompletedRun(null);
    setError(null);
    setProgress([]);
    setHistory(null);
  }

  async function showRun(open: (signal: AbortSignal) => Promise<DeliveryRun>) {
    if (actor === "east-manager") return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError(null);
    setCompletedRun(null);
    setProgress([]);
    try {
      const run = await open(controller.signal);
      if (controller.signal.aborted) return;
      setHistoryVersion((version) => version + 1);
      const settled = await followDeliveryRun(run, actor, controller.signal, (event) => {
        if (!controller.signal.aborted && RUN_EVENTS[event.name]) {
          setProgress((current) => [...current, event]);
        }
      });
      if (controller.signal.aborted) return;
      if (settled.result) {
        setCompletedRun(settled);
      } else if (settled.error === "scope_denied") {
        setError("This analyst cannot access the requested data. Choose an authorized hub.");
      } else if (settled.error === "database_unavailable") {
        setError("The local PostgreSQL reader is unavailable. Check the database setup and try again.");
      } else {
        setError("The investigation could not complete. Try again.");
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "The local API returned an unexpected error.");
      }
    } finally {
      if (request.current === controller) {
        request.current = null;
        setBusy(false);
        setHistoryVersion((version) => version + 1);
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (actor === "east-manager") return;
    const prompt = question.trim();
    if (!prompt || request.current) return;
    void showRun((signal) => startDeliveryRun(prompt, actor, signal));
  }

  const currentHistory = history?.actor === actor ? history : null;

  return (
    <div className="shell">
      <a className="skip-link" href="#main">Skip to workspace</a>
      <aside className="sidebar" aria-label="Workspace navigation">
        <a className="brand" href="#main"><span className="brand-mark" aria-hidden="true">O</span><span>OpsPilot <strong>AI</strong></span></a>
        <div className="sidebar-org">
          <span className="org-mark" aria-hidden="true">HF</span>
          <div><strong>Harbor Finch</strong><small>Logistics workspace</small></div>
        </div>
        <nav>
          {actor !== "east-manager" && (
            <>
              <a className="nav-current" href="#investigation"><span aria-hidden="true">▦</span> Investigation</a>
              <a href="#results"><span aria-hidden="true">≋</span> Analysis</a>
              <a href="#evidence"><span aria-hidden="true">▤</span> Evidence</a>
              <a href="#history"><span aria-hidden="true">◷</span> History</a>
            </>
          )}
          <a className={actor === "east-manager" ? "nav-current" : undefined} href="#purchases">
            <span aria-hidden="true">✓</span> Purchases
          </a>
        </nav>
        <div className="sidebar-footer"><span className="local-dot" aria-hidden="true" />Local workspace</div>
      </aside>

      <main id="main" className="main">
        <header className="topbar">
          <span>Operations <span className="divider" aria-hidden="true">/</span>
            {" "}<strong>{actor === "east-manager" ? "Purchases" : "Delivery"}</strong>
          </span>
          <span className="mode">Synthetic data</span>
        </header>
        <div className="workspace">
          <section className="heading" aria-labelledby="workspace-title">
            <div>
              <h1 id="workspace-title">{actor === "east-manager" ? "East Hub review" : "Delivery performance"}</h1>
              {actor !== "east-manager" && <p>Compare on-time delivery rates and inspect the data behind the change.</p>}
            </div>
            <div className="actor-select">
              <label htmlFor="actor">Demo identity</label>
              <select id="actor" value={actor} onChange={(event) => changeActor(event.target.value as WorkspaceActor)}>
                <option value="analyst">Analyst · All hubs</option>
                <option value="east-analyst">Analyst · East only</option>
                <option value="east-manager">Manager · East only</option>
              </select>
            </div>
          </section>

          {actor !== "east-manager" && (
            <>
              <section className="panel composer" id="investigation" aria-labelledby="investigation-title">
                <div className="panel-heading"><h2 id="investigation-title">New investigation</h2></div>
                <form onSubmit={submit}>
                  <label className="field-label" htmlFor="question">Investigation question</label>
                  <textarea id="question" name="question" ref={composer} rows={2} maxLength={500} value={question} onChange={(event) => setQuestion(event.target.value)} />
                  <div className="composer-actions">
                    <div className="presets" aria-label="Example questions">
                      {PRESET_QUESTIONS.map((preset) => (
                        <button key={preset.label} type="button" aria-pressed={question === preset.question} onClick={() => {
                          setQuestion(preset.question);
                          composer.current?.focus();
                        }}>{preset.label}</button>
                      ))}
                    </div>
                    <button className="run-button" type="submit" disabled={!question.trim() || busy}>{busy ? "Running…" : "Run analysis"}</button>
                  </div>
                </form>
              </section>

              <div className="work-grid">
                <ResultPanel result={result} busy={busy} progress={progress} error={error} />
                <EvidencePanel result={result} runId={completedRun?.run_id ?? null} actor={actor} />
              </div>
              <RunHistory runs={currentHistory?.runs ?? []} unavailable={currentHistory?.unavailable ?? false} onOpen={(id) => {
                void showRun((signal) => getDeliveryRun(id, actor, signal));
                document.getElementById("results")?.scrollIntoView();
              }} />
            </>
          )}
          <PurchaseApprovals key={actor} actor={actor} />
        </div>
      </main>
    </div>
  );
}
