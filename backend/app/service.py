"""Ticket workflow: run the agent, store its trace, and carry out what a reviewer approves."""
import logging
from concurrent.futures import ThreadPoolExecutor

from psycopg.types.json import Jsonb

from .agent import Outcome, Step, SupportAgent, action_allowed

log = logging.getLogger("support")


class Conflict(Exception):
    pass


class TicketService:
    def __init__(self, pool, agent: SupportAgent, model: str):
        self.pool, self.agent, self.model = pool, agent, model
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent")
        with pool.connection() as c:  # runs cut off by a restart go to a person
            c.execute("UPDATE runs SET status='handoff', handoff_reason='tool_failure', failure='process: restarted',"
                      " handoff_note='The service restarted during this run.' WHERE status='running'")
            c.execute("UPDATE tickets SET status='needs_human' WHERE status='running'")

    def start(self, ticket_id: int) -> int:
        with self.pool.connection() as c:
            ticket = c.execute("UPDATE tickets SET status='running' WHERE id=%s AND status NOT IN ('running','sent')"
                               " RETURNING *", (ticket_id,)).fetchone()
            if not ticket:
                raise Conflict("This ticket is already running or has been answered.")
            run_id = c.execute("INSERT INTO runs (ticket_id, model) VALUES (%s, %s) RETURNING id",
                               (ticket_id, self.model)).fetchone()["id"]
        self.executor.submit(self._run, run_id, ticket)
        return run_id

    def _run(self, run_id: int, ticket: dict) -> None:
        seq = 0

        def save(step: Step) -> None:
            nonlocal seq
            seq += 1
            with self.pool.connection() as c:
                c.execute("INSERT INTO steps (run_id, seq, name, kind, status, offset_ms, duration_ms, input, output,"
                          " error, input_tokens, output_tokens, cost_usd)"
                          " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (run_id, seq, step.name, step.kind, step.status, step.offset_ms, step.duration_ms,
                           Jsonb(step.input), Jsonb(step.output), step.error, step.input_tokens, step.output_tokens,
                           step.cost_usd))

        try:
            out = self.agent.run({**ticket, "created_at": ticket["created_at"].date().isoformat()}, save)
        except Exception as e:
            log.exception("run %s crashed", run_id)
            out = Outcome(handoff_reason="tool_failure", failure=f"agent: {type(e).__name__}",
                          handoff_note="The agent stopped unexpectedly.")
        with self.pool.connection() as c:
            c.execute("UPDATE runs SET status=%s, queue=%s, handoff_reason=%s, handoff_note=%s, failure=%s, draft=%s,"
                      " citations=%s, proposed_action=%s, latency_ms=%s, cost_usd=%s WHERE id=%s",
                      (out.status, out.queue or None, out.handoff_reason, out.handoff_note, out.failure, out.draft,
                       out.citations, out.proposed_action, out.latency_ms, out.cost_usd, run_id))
            c.execute("UPDATE tickets SET status=%s WHERE id=%s",
                      ("awaiting_approval" if out.status == "drafted" else "needs_human", ticket["id"]))

    def approve(self, ticket_id: int, run_id: int, reviewer: str, reply: str, apply_action: bool) -> None:
        """The only code path that writes to the outbox or changes an account. One transaction."""
        with self.pool.connection() as c:
            ticket = c.execute("SELECT * FROM tickets WHERE id=%s FOR UPDATE", (ticket_id,)).fetchone()
            run = c.execute("SELECT * FROM runs WHERE ticket_id=%s ORDER BY id DESC LIMIT 1", (ticket_id,)).fetchone()
            if not ticket or not run or run["id"] != run_id:
                raise Conflict("The ticket has changed since you opened it.")
            if ticket["status"] not in ("awaiting_approval", "needs_human"):
                raise Conflict("This ticket is not waiting for a decision.")
            approval = c.execute("INSERT INTO approvals (ticket_id, decision, reviewer) VALUES (%s,'approve',%s)"
                                 " RETURNING id", (ticket_id, reviewer)).fetchone()["id"]
            action = run["proposed_action"]
            if apply_action:
                account = c.execute("SELECT * FROM accounts WHERE id=%s FOR UPDATE", (ticket["account_id"],)).fetchone()
                if not action_allowed(action, account):
                    raise Conflict("The proposed account change is not allowed any more.")
                if action == "extend_trial":
                    c.execute("UPDATE accounts SET trial_ends_on = trial_ends_on + 14, trial_extended = true"
                              " WHERE id=%s",
                              (account["id"],))
                else:
                    c.execute("UPDATE accounts SET cancel_at_period_end = true WHERE id=%s", (account["id"],))
                c.execute("INSERT INTO account_changes (approval_id, account_id, action) VALUES (%s,%s,%s)",
                          (approval, account["id"], action))
            c.execute("INSERT INTO outbox (approval_id, ticket_id, body) VALUES (%s,%s,%s)",
                      (approval, ticket_id, reply))
            c.execute("UPDATE tickets SET status='sent' WHERE id=%s", (ticket_id,))

    def reject(self, ticket_id: int, reviewer: str, note: str) -> None:
        with self.pool.connection() as c:
            row = c.execute("UPDATE tickets SET status='needs_human' WHERE id=%s AND status='awaiting_approval'"
                            " RETURNING id", (ticket_id,)).fetchone()
            if not row:
                raise Conflict("This ticket has no draft to reject.")
            c.execute("INSERT INTO approvals (ticket_id, decision, reviewer, note) VALUES (%s,'reject',%s,%s)",
                      (ticket_id, reviewer, note))
