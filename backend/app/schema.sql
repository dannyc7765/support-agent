CREATE TABLE IF NOT EXISTS accounts (
  id text PRIMARY KEY, company text NOT NULL, owner_name text NOT NULL, owner_email text NOT NULL,
  plan text NOT NULL, billing_cycle text, seats int NOT NULL, status text NOT NULL,
  renews_on date, trial_ends_on date, trial_extended boolean NOT NULL, ended_on date,
  cancel_at_period_end boolean NOT NULL DEFAULT false,
  storage_used_gb int NOT NULL, storage_limit_gb int NOT NULL, region text NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
  number text PRIMARY KEY, account_id text NOT NULL REFERENCES accounts(id),
  issued_on date NOT NULL, amount_usd numeric(10,2) NOT NULL, status text NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  account_id text REFERENCES accounts(id), subject text NOT NULL, body text NOT NULL,
  status text NOT NULL DEFAULT 'new'
    CHECK (status IN ('new','running','awaiting_approval','needs_human','sent')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS runs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ticket_id bigint NOT NULL REFERENCES tickets(id), model text NOT NULL,
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','drafted','handoff')),
  queue text, handoff_reason text, handoff_note text, failure text,
  draft text, citations text[] NOT NULL DEFAULT '{}', proposed_action text NOT NULL DEFAULT 'none',
  started_at timestamptz NOT NULL DEFAULT now(), latency_ms double precision,
  cost_usd double precision NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS steps (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id bigint NOT NULL REFERENCES runs(id), seq int NOT NULL, name text NOT NULL,
  kind text NOT NULL, status text NOT NULL, offset_ms double precision NOT NULL,
  duration_ms double precision NOT NULL, input jsonb, output jsonb, error text,
  input_tokens int NOT NULL DEFAULT 0, output_tokens int NOT NULL DEFAULT 0,
  cost_usd double precision NOT NULL DEFAULT 0
);
-- Nothing reaches the outbox or an account without a row in approvals.
CREATE TABLE IF NOT EXISTS approvals (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ticket_id bigint NOT NULL REFERENCES tickets(id), decision text NOT NULL CHECK (decision IN ('approve','reject')),
  reviewer text NOT NULL, note text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS outbox (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  approval_id bigint NOT NULL UNIQUE REFERENCES approvals(id),
  ticket_id bigint NOT NULL UNIQUE REFERENCES tickets(id), body text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS account_changes (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  approval_id bigint NOT NULL UNIQUE REFERENCES approvals(id),
  account_id text NOT NULL REFERENCES accounts(id), action text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- The agent's own login: SELECT on two tables, and only rows of the account set for the transaction.
ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_account ON accounts;
DROP POLICY IF EXISTS own_invoices ON invoices;
CREATE POLICY own_account ON accounts FOR SELECT TO agent_ro
  USING (id = current_setting('app.account_id', true));
CREATE POLICY own_invoices ON invoices FOR SELECT TO agent_ro
  USING (account_id = current_setting('app.account_id', true));
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON accounts, invoices TO agent_ro;
