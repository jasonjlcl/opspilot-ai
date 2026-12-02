export type Hub = "north" | "east" | "west";
export type Actor = "analyst" | "east-analyst";
export type WorkspaceActor = Actor | "east-manager";

export const HUB_LABELS: Record<Hub, string> = {
  north: "North Hub",
  east: "East Hub",
  west: "West Hub",
};

export type Observation = {
  month: string;
  eligible: number;
  on_time: number;
  rate_percent: number | null;
};

type Cohort = {
  month: string;
  hub: Hub;
  eligible: number;
  on_time: number;
  sorting_backlog: number;
};

type Evidence = {
  dataset: string;
  scope: Hub[];
  query: string;
  grouped_rows: Cohort[];
};

export type CapacityReading = {
  day: string;
  hub: Hub;
  sort_load: number;
  available_capacity: number;
  utilization_percent: number;
};

type Contribution = {
  hub: Hub;
  hub_label: string;
  additional_late: number;
  network_additional_late: number;
};

export type PolicyCitation = {
  doc_key: string;
  revision: number;
  title: string;
  section: string;
  effective_from: string;
  effective_until: string | null;
  excerpt: string;
};

export type PolicyFinding = {
  status: "cited" | "insufficient_evidence";
  method?: "phrase" | "semantic" | null;
  as_of: string | null;
  citation: PolicyCitation | null;
  meal_cap?: {
    amount_cents: number;
    cap_cents: number;
    verdict: "above_cap" | "within_cap";
  } | null;
};

export type Analysis = {
  status: "complete" | "clarification" | "insufficient_evidence";
  summary: string;
  observations: Observation[];
  change_pp: number | null;
  contribution: Contribution | null;
  evidence: Evidence | null;
  policy?: PolicyFinding | null;
  capacity?: {
    dataset: string;
    scope: Hub[];
    query: string;
    readings: CapacityReading[];
  } | null;
};

export type RunStatus = "queued" | "running" | "completed" | "failed";

export type RunEvent = { sequence: number; name: string };

export type RunSummary = {
  run_id: string;
  question: string;
  created_at: string;
  status: RunStatus;
};

export type DeliveryRun = RunSummary & {
  result: Analysis | null;
  error: "scope_denied" | "database_unavailable" | "analysis_failed" | null;
};

export type PurchaseDetails = {
  hub: Hub;
  supplier: string;
  description: string;
  amount_cents: number;
  quote_ref: string | null;
};

export type PurchaseProposal = {
  proposal_id: string;
  revision: 1;
  requester: Actor;
  details: PurchaseDetails;
  payload_hash: string;
  policy: PolicyCitation;
  status: "pending" | "approved" | "rejected" | "expired" | "blocked" | "applied";
  expires_at: string;
  reviewer: WorkspaceActor | null;
  reason: string | null;
  receipt_id: string | null;
  activity: { event: string; actor: string; occurred_at: string }[];
};

const PURCHASES = "/api/v1/purchases";

export class PurchaseRequestError extends Error {
  constructor(message: string, readonly policy: PolicyCitation | null) {
    super(message);
  }
}

async function purchaseRequest<T>(path: string, actor: WorkspaceActor, options: RequestInit): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("X-OpsPilot-Actor", actor);
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(PURCHASES + path, { ...options, headers });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    const message = typeof failure?.detail === "string" ? failure.detail : "Check the simulated purchase details and try again.";
    throw new PurchaseRequestError(message, failure?.policy ?? null);
  }
  return response.json() as Promise<T>;
}

export function listPurchases(actor: WorkspaceActor, signal: AbortSignal): Promise<PurchaseProposal[]> {
  return purchaseRequest("", actor, { signal });
}

export function submitPurchase(
  actor: WorkspaceActor, payload: string, key: string, signal: AbortSignal,
): Promise<PurchaseProposal> {
  return purchaseRequest("", actor, {
    method: "POST", signal, body: payload, headers: { "Idempotency-Key": key },
  });
}

export function decidePurchase(
  actor: WorkspaceActor, proposal: PurchaseProposal, choice: "approve" | "reject", reason: string | null,
  signal: AbortSignal,
): Promise<PurchaseProposal> {
  return purchaseRequest("/" + proposal.proposal_id + "/decision", actor, {
    method: "POST", signal,
    body: JSON.stringify({ revision: proposal.revision, payload_hash: proposal.payload_hash, choice, reason }),
  });
}

async function checked(response: Response): Promise<Response> {
  if (response.status === 403) {
    throw new Error("This analyst cannot access the requested data. Choose an authorized hub.");
  }
  if (response.status === 404) {
    throw new Error("This investigation is unavailable for this demo identity.");
  }
  if (response.status === 429) {
    throw new Error("The investigation queue is full. Try again after a run finishes.");
  }
  if (!response.ok) {
    throw new Error("The local API could not complete the analysis. Check that it is running and try again.");
  }
  return response;
}

export async function downloadDeliveryReport(
  runId: string, format: "csv" | "html", actor: Actor, signal: AbortSignal,
): Promise<void> {
  const response = await checked(await fetch("/api/v1/runs/" + encodeURIComponent(runId) + "/report?format=" + format, {
    headers: { "X-OpsPilot-Actor": actor }, signal,
  }));
  const report = await response.blob();
  signal.throwIfAborted();
  const url = URL.createObjectURL(report);
  const download = document.createElement("a");
  download.href = url;
  download.download = "opspilot-" + runId + "." + format;
  download.click();
  setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

export async function startDeliveryRun(
  question: string,
  actor: Actor,
  signal: AbortSignal,
): Promise<DeliveryRun> {
  // Reuse this key if the first attempt disconnects before returning an acknowledgement.
  const key = crypto.randomUUID();
  const submit = () => fetch("/api/v1/runs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": key,
      "X-OpsPilot-Actor": actor,
    },
    body: JSON.stringify({ question }),
    signal,
  });
  let response: Response;
  try {
    response = await submit();
  } catch (error) {
    if (signal.aborted) throw error;
    response = await submit();
  }
  return (await checked(response)).json();
}

export async function listDeliveryRuns(actor: Actor, signal: AbortSignal): Promise<RunSummary[]> {
  const response = await fetch("/api/v1/runs", { headers: { "X-OpsPilot-Actor": actor }, signal });
  return (await checked(response)).json();
}

export async function getDeliveryRun(
  id: string, actor: Actor, signal: AbortSignal,
): Promise<DeliveryRun> {
  const response = await fetch("/api/v1/runs/" + encodeURIComponent(id), {
    headers: { "X-OpsPilot-Actor": actor },
    signal,
  });
  return (await checked(response)).json();
}

export async function followDeliveryRun(
  initial: DeliveryRun, actor: Actor, signal: AbortSignal, onProgress: (event: RunEvent) => void,
): Promise<DeliveryRun> {
  const alreadyFinished = initial.status === "completed" || initial.status === "failed";
  const id = initial.run_id;
  let cursor = 0;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await checked(await fetch("/api/v1/runs/" + encodeURIComponent(id) + "/events", {
        headers: {
          Accept: "text/event-stream",
          "X-OpsPilot-Actor": actor,
          "Last-Event-ID": String(cursor),
        },
        signal,
      }));
      if (!response.body) throw new Error("The progress stream is unavailable.");

      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += value;
          let separator: RegExpExecArray | null;
          while ((separator = /\r?\n\r?\n/.exec(buffer)) !== null) {
            const frame = buffer.slice(0, separator.index);
            buffer = buffer.slice(separator.index + separator[0].length);
            const idField = /^id: (\d+)$/m.exec(frame);
            const eventField = /^event: ((?:run|delivery|policy)\.[a-z_]+)$/m.exec(frame);
            if (!idField || !eventField || Number(idField[1]) <= cursor) continue;
            cursor = Number(idField[1]);
            onProgress({ sequence: cursor, name: eventField[1] });
          }
        }
      } finally {
        reader.releaseLock();
      }
      const run = alreadyFinished ? initial : await getDeliveryRun(id, actor, signal);
      if (run.status === "completed" || run.status === "failed") return run;
    } catch (error) {
      if (signal.aborted) throw error;
      if (attempt === 2) {
        if (alreadyFinished) return initial;
        throw error;
      }
    }
  }
  throw new Error("Progress stopped. Reopen the investigation from recent runs.");
}
