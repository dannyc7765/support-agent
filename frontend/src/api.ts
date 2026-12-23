import { useCallback, useEffect, useState } from "react";

export type TicketRow = {
  id: number; subject: string; status: string; created_at: string;
  company: string | null; queue: string | null; handoff_reason: string | null;
};
export type Run = {
  id: number; status: string; queue: string | null; handoff_reason: string | null; handoff_note: string | null;
  failure: string | null; draft: string | null; citations: string[]; proposed_action: string; model: string;
  latency_ms: number | null; cost_usd: number;
};
export type Account = Record<string, string | number | boolean | null>;
export type Ticket = {
  id: number; subject: string; body: string; status: string; account_id: string | null;
  run: Run | null; account: Account | null;
  sources: { id: string; title: string; heading: string; text: string }[];
  decisions: { decision: string; reviewer: string; note: string | null; created_at: string }[];
  sent: { body: string; created_at: string } | null;
};
export type Step = {
  id: number; seq: number; name: string; kind: string; status: string; offset_ms: number; duration_ms: number;
  input: unknown; output: unknown; error: string | null; input_tokens: number; output_tokens: number; cost_usd: number;
};
export type RunRow = Run & { ticket_id: number; subject: string; started_at: string };
export type Monitoring = {
  totals: {
    runs: number; handoffs: number; failures: number; median_ms: number | null; p95_ms: number | null;
    cost_usd: number; cost_per_run: number;
  };
  steps: { name: string; kind: string; calls: number; failed: number; median_ms: number; p95_ms: number; cost_usd: number }[];
  runs: RunRow[];
};

export async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `The server answered with status ${res.status}.`);
  }
  return res.json();
}

/** Load a resource and keep it fresh. */
export function usePoll<T>(path: string, everyMs: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    const load = () => call<T>(path).then(
      (d) => { if (live) { setData(d); setError(""); } },
      (e: Error) => { if (live) setError(e.message); },
    );
    load();
    const timer = setInterval(load, everyMs);
    return () => { live = false; clearInterval(timer); };
  }, [path, everyMs, tick]);
  return { data, error, reload: useCallback(() => setTick((t) => t + 1), []) };
}

export const ms = (v: number | null) =>
  v === null ? "–" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : v >= 10 ? `${Math.round(v)} ms` : `${v.toFixed(1)} ms`;
export const usd = (v: number) => (v === 0 ? "$0" : `$${v.toFixed(4)}`);
export const words = (v: string) => v.replaceAll("_", " ");
