from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .agent import SupportAgent
from .config import Settings, get_settings
from .db import AccountReader, init_db, make_pool
from .kb import KnowledgeBase
from .llm import make_llm
from .service import Conflict, TicketService


class NewTicket(BaseModel):
    # In this demo the form picks the account. A real product takes it from the signed-in session.
    account_id: str | None = None
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class Approval(BaseModel):
    run_id: int
    reviewer: str = Field(min_length=1, max_length=80)
    reply: str = Field(min_length=1, max_length=10000)
    apply_action: bool = False


class Rejection(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=1000)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(settings)
        llm, pool, reader = make_llm(settings), make_pool(settings), AccountReader(settings)
        kb = KnowledgeBase(settings)
        app.state.pool, app.state.kb = pool, kb
        app.state.service = TicketService(pool, SupportAgent(llm, kb, reader), llm.model)
        yield
        app.state.service.executor.shutdown(wait=True)
        reader.close()
        pool.close()

    app = FastAPI(title="Brindlecove support agent (synthetic demo)", lifespan=lifespan)

    @app.exception_handler(Conflict)
    def conflict(_: Request, e: Conflict):
        return JSONResponse({"detail": str(e)}, status_code=409)

    def rows(query: str, args=()) -> list[dict]:
        with app.state.pool.connection() as c:
            return c.execute(query, args).fetchall()

    def one(query: str, args=()) -> dict:
        found = rows(query, args)
        if not found:
            raise HTTPException(404, "Not found")
        return found[0]

    @app.get("/api/health")
    def health():
        rows("SELECT 1")
        return {"ok": True, "model": app.state.service.model, "data": "synthetic"}

    @app.get("/api/accounts")
    def accounts():
        return rows("SELECT id, company FROM accounts ORDER BY id")

    @app.get("/api/tickets")
    def tickets():
        return rows("SELECT t.id, t.subject, t.status, t.created_at, a.company, r.queue, r.handoff_reason"
                    " FROM tickets t LEFT JOIN accounts a ON a.id = t.account_id"
                    " LEFT JOIN LATERAL (SELECT * FROM runs WHERE ticket_id = t.id ORDER BY id DESC LIMIT 1) r ON true"
                    " ORDER BY t.id DESC LIMIT 200")

    @app.post("/api/tickets", status_code=201)
    def create_ticket(new: NewTicket):
        if new.account_id:
            one("SELECT id FROM accounts WHERE id = %s", (new.account_id,))
        ticket_id = one("INSERT INTO tickets (account_id, subject, body) VALUES (%s,%s,%s) RETURNING id",
                        (new.account_id, new.subject, new.body))["id"]
        return {"id": ticket_id, "run_id": app.state.service.start(ticket_id)}

    @app.get("/api/tickets/{ticket_id}")
    def ticket(ticket_id: int):
        t = one("SELECT * FROM tickets WHERE id = %s", (ticket_id,))
        run = rows("SELECT * FROM runs WHERE ticket_id = %s ORDER BY id DESC LIMIT 1", (ticket_id,))
        cited = run[0]["citations"] if run else []
        return {
            **t, "run": run[0] if run else None,
            "account": next(iter(rows("SELECT * FROM accounts WHERE id = %s", (t["account_id"],))), None),
            "sources": [{"id": s.doc_id, "title": s.title, "heading": s.heading, "text": s.text}
                        for s in app.state.kb.sections if s.doc_id in cited],
            "decisions": rows("SELECT decision, reviewer, note, created_at FROM approvals WHERE ticket_id = %s"
                              " ORDER BY id", (ticket_id,)),
            "sent": next(iter(rows("SELECT body, created_at FROM outbox WHERE ticket_id = %s", (ticket_id,))), None)}

    @app.post("/api/tickets/{ticket_id}/run", status_code=202)
    def run_ticket(ticket_id: int):
        one("SELECT id FROM tickets WHERE id = %s", (ticket_id,))
        return {"run_id": app.state.service.start(ticket_id)}

    @app.post("/api/tickets/{ticket_id}/approve")
    def approve(ticket_id: int, a: Approval):
        app.state.service.approve(ticket_id, a.run_id, a.reviewer, a.reply, a.apply_action)
        return {"ok": True}

    @app.post("/api/tickets/{ticket_id}/reject")
    def reject(ticket_id: int, r: Rejection):
        app.state.service.reject(ticket_id, r.reviewer, r.note)
        return {"ok": True}

    @app.get("/api/monitoring")
    def monitoring():
        return {
            "totals": one(
                "SELECT count(*) AS runs, count(*) FILTER (WHERE status='handoff') AS handoffs,"
                " count(*) FILTER (WHERE failure IS NOT NULL) AS failures,"
                " percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS median_ms,"
                " percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms,"
                " coalesce(sum(cost_usd),0) AS cost_usd, coalesce(avg(cost_usd),0) AS cost_per_run"
                " FROM runs WHERE status <> 'running'"),
            "steps": rows(
                "SELECT name, kind, count(*) AS calls, count(*) FILTER (WHERE status <> 'ok') AS failed,"
                " percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS median_ms,"
                " percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms, sum(cost_usd) AS cost_usd"
                " FROM steps GROUP BY name, kind ORDER BY median_ms DESC"),
            "runs": rows(
                "SELECT r.id, r.ticket_id, t.subject, r.model, r.status, r.queue, r.handoff_reason, r.failure,"
                " r.started_at, r.latency_ms, r.cost_usd FROM runs r JOIN tickets t ON t.id = r.ticket_id"
                " ORDER BY r.id DESC LIMIT 100")}

    @app.get("/api/runs/{run_id}")
    def run(run_id: int):
        return {**one("SELECT r.*, t.subject FROM runs r JOIN tickets t ON t.id = r.ticket_id WHERE r.id = %s",
                      (run_id,)),
                "steps": rows("SELECT * FROM steps WHERE run_id = %s ORDER BY seq", (run_id,))}

    return app
