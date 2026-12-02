import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  decidePurchase, HUB_LABELS, listPurchases, PurchaseRequestError, submitPurchase,
  type Hub, type PolicyCitation, type PurchaseDetails, type PurchaseProposal, type WorkspaceActor,
} from "./api";

const IDENTITIES: Record<WorkspaceActor, string> = {
  analyst: "All-hubs analyst",
  "east-analyst": "East-only analyst",
  "east-manager": "East Operations Manager",
};

const STATUS: Record<PurchaseProposal["status"], string> = {
  pending: "Awaiting review",
  approved: "Approved · waiting for simulation",
  rejected: "Rejected",
  expired: "Expired",
  blocked: "Blocked by a policy or access change",
  applied: "Simulation applied",
};

const money = new Intl.NumberFormat("en-SG", { style: "currency", currency: "SGD", currencyDisplay: "code" });
const dateTime = new Intl.DateTimeFormat("en-SG", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Singapore",
});

function cents(value: string): number {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) throw new Error("Enter an amount with up to two decimal places.");
  const [whole, fraction = ""] = value.split(".");
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}

function ReviewCard({ proposal, canReview, busy, onDecision }: {
  proposal: PurchaseProposal;
  canReview: boolean;
  busy: boolean;
  onDecision: (proposal: PurchaseProposal, choice: "approve" | "reject", reason: string | null) => void;
}) {
  const { details, policy } = proposal;
  const [reason, setReason] = useState("");
  return (
    <article className="purchase-card">
      <div className="purchase-card-heading">
        <h3>{details.supplier}</h3>
        <span className="purchase-status">{STATUS[proposal.status]}</span>
      </div>
      <p>{details.description}</p>
      <dl>
        <div><dt>Amount</dt><dd>{money.format(details.amount_cents / 100)}</dd></div>
        <div><dt>Scope</dt><dd>{HUB_LABELS[details.hub]}</dd></div>
        <div><dt>Requester</dt><dd>{IDENTITIES[proposal.requester]}</dd></div>
        <div><dt>Quote</dt><dd>{details.quote_ref ?? "None supplied"}</dd></div>
        <div><dt>Review deadline</dt><dd><time dateTime={proposal.expires_at}>{dateTime.format(new Date(proposal.expires_at))} SGT</time></dd></div>
        <div><dt>Proposal revision</dt><dd>{proposal.revision}</dd></div>
      </dl>
      <details>
        <summary>Policy and review history</summary>
        <p>{policy.title} · {policy.doc_key} v{policy.revision} §{policy.section}</p>
        <blockquote>{policy.excerpt}</blockquote>
        <ul>
          {proposal.activity.map(({ event, actor, occurred_at }) => (
            <li key={event}>
              {event.charAt(0).toUpperCase() + event.slice(1)} by {IDENTITIES[actor as WorkspaceActor] ?? "local simulator"}
              {" · "}<time dateTime={occurred_at}>{dateTime.format(new Date(occurred_at))}</time>
            </li>
          ))}
        </ul>
      </details>
      {proposal.reason && <p>Review reason: {proposal.reason}</p>}
      {proposal.receipt_id && <p className="purchase-receipt">Simulation receipt <code>{proposal.receipt_id}</code></p>}
      {canReview && proposal.status === "pending" && (
        <div className="review-controls">
          <button type="button" className="run-button" disabled={busy} onClick={() => onDecision(proposal, "approve", null)}>
            Approve simulation
          </button>
          <label>Rejection reason
            <input value={reason} onChange={(event) => setReason(event.target.value)} maxLength={200} />
          </label>
          <button type="button" className="purchase-secondary" disabled={busy || !reason.trim()}
            onClick={() => onDecision(proposal, "reject", reason.trim())}>
            Reject proposal
          </button>
        </div>
      )}
    </article>
  );
}

export function PurchaseApprovals({ actor }: { actor: WorkspaceActor }) {
  const manager = actor === "east-manager";
  const [proposals, setProposals] = useState<PurchaseProposal[] | null>(null);
  const [listVersion, setListVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [validationPolicy, setValidationPolicy] = useState<PolicyCitation | null>(null);
  const [message, setMessage] = useState("");
  const [working, setWorking] = useState(false);
  const mutation = useRef<AbortController | null>(null);
  const draft = useRef<{ payload: string; key: string } | null>(null);

  useEffect(() => () => mutation.current?.abort(), []);
  useEffect(() => {
    const request = new AbortController();
    listPurchases(actor, request.signal).then((items) => {
      if (!request.signal.aborted) setProposals(items);
    }).catch((failure: unknown) => {
      if (!request.signal.aborted) setError(failure instanceof Error ? failure.message : "The review list is unavailable.");
    });
    return () => request.abort();
  }, [actor, listVersion]);

  useEffect(() => {
    if (!proposals?.some((proposal) => proposal.status === "approved")) return;
    const timer = setTimeout(() => setListVersion((version) => version + 1), 750);
    return () => clearTimeout(timer);
  }, [proposals]);

  async function change(action: (signal: AbortSignal) => Promise<PurchaseProposal>, success: string) {
    if (mutation.current) return;
    const request = new AbortController();
    mutation.current = request;
    setWorking(true);
    setError(null);
    setValidationPolicy(null);
    setMessage("");
    try {
      await action(request.signal);
      if (!request.signal.aborted) setMessage(success);
    } catch (failure) {
      if (!request.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "The local request failed.");
        if (failure instanceof PurchaseRequestError) setValidationPolicy(failure.policy);
      }
    } finally {
      if (!request.signal.aborted) {
        mutation.current = null;
        setWorking(false);
        setListVersion((version) => version + 1);
      }
    }
  }

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.current) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const payload = JSON.stringify({
        hub: String(data.get("hub")) as Hub,
        supplier: String(data.get("supplier")),
        description: String(data.get("description")).trim(),
        amount_cents: cents(String(data.get("amount"))),
        quote_ref: String(data.get("quote")).trim().toUpperCase() || null,
      } satisfies PurchaseDetails);
      const key = draft.current?.payload === payload ? draft.current.key : crypto.randomUUID();
      draft.current = { payload, key };
      void change(async (signal) => {
        const result = await submitPurchase(actor, payload, key, signal);
        draft.current = null;
        form.reset();
        return result;
      }, "Proposal saved for manager review.");
    } catch (failure) {
      setValidationPolicy(null);
      setError(failure instanceof Error ? failure.message : "Check the simulated purchase details.");
    }
  }

  return (
    <section className="panel purchase-panel" id="purchases" aria-labelledby="purchases-heading">
      <div className="panel-heading">
        <h2 id="purchases-heading">Simulated purchase approvals</h2>
        <button type="button" className="purchase-secondary" disabled={working}
          onClick={() => { setError(null); setValidationPolicy(null); setListVersion((version) => version + 1); }}>
          Refresh proposals
        </button>
      </div>
      <p className="purchase-intro">Use fictional orders and quote numbers. Approval creates a local simulation receipt.</p>
      {!manager && (
        <details className="purchase-new">
          <summary>New simulated proposal</summary>
          <form className="purchase-form" onSubmit={create}>
            <label>Hub
              <select name="hub" defaultValue="east" disabled={working}>
                <option value="east">East Hub</option>
                {actor === "analyst" && <option value="north">North Hub</option>}
                {actor === "analyst" && <option value="west">West Hub</option>}
              </select>
            </label>
            <label>Supplier
              <select name="supplier" disabled={working}><option>Anchor Cartons</option><option>Meridian Packaging</option></select>
            </label>
            <label>Amount (SGD)
              <input name="amount" type="number" min="0.01" max="999999.99" step="0.01" disabled={working} required />
            </label>
            <label>Quote reference
              <input name="quote" placeholder="Q-DEMO-001" maxLength={31} disabled={working} />
            </label>
            <label className="purchase-span">Description
              <input name="description" maxLength={200} disabled={working} required />
            </label>
            <p className="purchase-span">A quote reference is required at SGD 2,000 or more. The demo manager reviews East Hub proposals.</p>
            <button className="run-button" type="submit" disabled={working}>Submit for review</button>
          </form>
        </details>
      )}
      {error && <p className="notice error" role="alert">{error}</p>}
      {validationPolicy && (
        <blockquote>
          <p>{validationPolicy.excerpt}</p>
          <cite>{validationPolicy.doc_key} v{validationPolicy.revision} §{validationPolicy.section}</cite>
        </blockquote>
      )}
      <p className="purchase-feedback" role="status">{message}</p>
      {proposals && proposals.length === 0 && <p className="purchase-intro">No proposals for this demo identity.</p>}
      <div className="purchase-list">
        {proposals?.map((proposal) => (
          <ReviewCard key={proposal.proposal_id} proposal={proposal} canReview={manager} busy={working}
            onDecision={(item, choice, reason) => void change(
              (signal) => decidePurchase(actor, item, choice, reason, signal),
              choice === "approve" ? "Approval recorded." : "Rejection recorded.",
            )}
          />
        ))}
      </div>
    </section>
  );
}
