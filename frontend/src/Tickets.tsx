import { type FormEvent, useEffect, useState } from "react";
import { type Account, call, type Ticket, type TicketRow, usePoll, words } from "./api";

const STATUS: Record<string, string> = {
  new: "New", running: "Agent working", awaiting_approval: "Needs approval", needs_human: "Needs a person", sent: "Sent",
};
const ACTION: Record<string, string> = {
  extend_trial: "Extend the trial by 14 days", cancel_at_period_end: "Cancel the plan at the end of the paid period",
};
const FIELDS = ["company", "owner_name", "plan", "billing_cycle", "seats", "status", "renews_on", "trial_ends_on",
  "cancel_at_period_end", "storage_used_gb", "storage_limit_gb", "region"];

const Badge = ({ status }: { status: string }) => <span className={`badge ${status}`}>{STATUS[status] ?? status}</span>;

export function TicketsPage({ ticketId }: { ticketId: number | null }) {
  const { data, error, reload } = usePoll<TicketRow[]>("/tickets", 3000);
  return (
    <div className="split">
      <section aria-label="Ticket list">
        <NewTicket onCreated={(id) => { reload(); location.hash = `#/tickets/${id}`; }} />
        {error && <p role="alert">{error}</p>}
        <ul className="list">
          {data?.map((t) => (
            <li key={t.id}>
              <a href={`#/tickets/${t.id}`} aria-current={t.id === ticketId ? "true" : undefined}>
                <span className="row"><b>{t.subject}</b><Badge status={t.status} /></span>
                <span className="muted">
                  #{t.id} · {t.company ?? "Unverified sender"}{t.queue && ` · ${t.queue}`}
                  {t.handoff_reason && ` · ${words(t.handoff_reason)}`}
                </span>
              </a>
            </li>
          ))}
        </ul>
      </section>
      {ticketId ? <Detail key={ticketId} id={ticketId} onChange={reload} />
        : <section className="card muted">Choose a ticket, or submit a new one.</section>}
    </div>
  );
}

function NewTicket({ onCreated }: { onCreated: (id: number) => void }) {
  const accounts = usePoll<{ id: string; company: string }[]>("/accounts", 60_000);
  const [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget, f = new FormData(form);
    try {
      const t = await call<{ id: number }>("/tickets",
        { account_id: f.get("account") || null, subject: f.get("subject"), body: f.get("body") });
      form.reset();
      setError("");
      onCreated(t.id);
    } catch (err) { setError((err as Error).message); }
  }
  return (
    <details className="card">
      <summary>New ticket</summary>
      <form onSubmit={submit}>
        <label>Signed in as
          <select name="account">
            <option value="">Nobody (unverified sender)</option>
            {accounts.data?.map((a) => <option key={a.id} value={a.id}>{a.company}</option>)}
          </select>
        </label>
        <label>Subject<input name="subject" required maxLength={200} /></label>
        <label>Message<textarea name="body" required maxLength={5000} rows={4} /></label>
        <button>Submit ticket</button>
        {error && <p role="alert">{error}</p>}
      </form>
    </details>
  );
}

function Detail({ id, onChange }: { id: number; onChange: () => void }) {
  const { data: t, error, reload } = usePoll<Ticket>(`/tickets/${id}`, 1000);
  if (!t) return <section className="card">{error ? <p role="alert">{error}</p> : "Loading…"}</section>;
  const done = () => { reload(); onChange(); };
  const run = t.run;
  return (
    <section aria-label="Ticket" className="stack">
      <div className="card">
        <div className="row"><h1>{t.subject}</h1><Badge status={t.status} /></div>
        <p className="body">{t.body}</p>
        {t.status === "new" && (
          <button onClick={() => call(`/tickets/${id}/run`, {}).then(done, done)}>Run the agent</button>
        )}
        {run && <p className="muted">Queue: {run.queue ?? "…"} · <a href={`#/monitoring/${run.id}`}>See every step</a></p>}
      </div>
      {t.status === "needs_human" && run && (
        <div className="card warn">
          <h2>Handed to a person: {words(run.handoff_reason ?? "draft rejected")}</h2>
          <p>{run.handoff_note}</p>
        </div>
      )}
      {(t.status === "awaiting_approval" || t.status === "needs_human") && run && (
        <Review key={`${run.id}-${t.status}`} ticket={t} onDone={done} />
      )}
      {t.sent && <div className="card"><h2>Sent reply (simulated)</h2><p className="body">{t.sent.body}</p></div>}
      {t.sources.length > 0 && (
        <div className="card">
          <h2>Cited sources</h2>
          {t.sources.map((s) => (
            <details key={s.id + s.heading}><summary>[{s.id}] {s.title}: {s.heading}</summary><p>{s.text}</p></details>
          ))}
        </div>
      )}
      <AccountCard account={t.account} />
      {t.decisions.length > 0 && (
        <div className="card">
          <h2>Decisions</h2>
          {t.decisions.map((d) => (
            <p key={d.created_at}>{d.decision === "approve" ? "Approved" : "Rejected"} by {d.reviewer}{d.note && `: ${d.note}`}</p>
          ))}
        </div>
      )}
    </section>
  );
}

function Review({ ticket, onDone }: { ticket: Ticket; onDone: () => void }) {
  const run = ticket.run!, drafted = ticket.status === "awaiting_approval";
  const [reply, setReply] = useState(run.draft ?? "");
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("reviewer") ?? "");
  const [action, setAction] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => localStorage.setItem("reviewer", reviewer), [reviewer]);
  async function decide(path: string, body: object) {
    setBusy(true);
    try { await call(`/tickets/${ticket.id}/${path}`, body); setError(""); } catch (e) { setError((e as Error).message); }
    setBusy(false);
    onDone();
  }
  return (
    <div className="card">
      <h2>{drafted ? "Draft reply" : "Write the reply"}</h2>
      {drafted && run.handoff_note && <p className="muted">Note for you: {run.handoff_note}</p>}
      <label>Reply<textarea rows={9} value={reply} onChange={(e) => setReply(e.target.value)} /></label>
      {run.proposed_action !== "none" && (
        <label className="check">
          <input type="checkbox" checked={action} onChange={(e) => setAction(e.target.checked)} />
          Also change the account: {ACTION[run.proposed_action]}
        </label>
      )}
      <label>Your name<input value={reviewer} maxLength={80} onChange={(e) => setReviewer(e.target.value)} /></label>
      <div className="row start">
        <button disabled={busy || !reviewer.trim() || !reply.trim()}
          onClick={() => decide("approve", { run_id: run.id, reviewer, reply, apply_action: action })}>
          {action ? "Approve, send and change account" : "Approve and send"}
        </button>
        {drafted && (
          <button className="secondary" disabled={busy || !reviewer.trim()}
            onClick={() => decide("reject", { reviewer, note: "" })}>Reject draft</button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

function AccountCard({ account }: { account: Account | null }) {
  if (!account) return <div className="card muted">The sender is not verified, so no account is shown.</div>;
  return (
    <div className="card">
      <h2>Account {account.id}</h2>
      <dl>
        {FIELDS.filter((f) => account[f] !== null).map((f) => (
          <div key={f}><dt>{words(f)}</dt><dd>{typeof account[f] === "boolean" ? (account[f] ? "yes" : "no") : account[f]}</dd></div>
        ))}
      </dl>
    </div>
  );
}
