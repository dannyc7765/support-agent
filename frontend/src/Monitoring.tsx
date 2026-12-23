import { type Monitoring, ms, type RunRow, type Step, usd, usePoll, words } from "./api";

export function MonitoringPage({ runId }: { runId: number | null }) {
  const { data, error } = usePoll<Monitoring>("/monitoring", 3000);
  if (!data) return <p role={error ? "alert" : undefined}>{error || "Loading…"}</p>;
  const t = data.totals;
  const longest = Math.max(...data.steps.map((s) => s.median_ms), 1);
  return (
    <div className="stack">
      <h1>Monitoring</h1>
      <div className="tiles">
        <Tile label="Runs" value={String(t.runs)} />
        <Tile label="Median delay" value={ms(t.median_ms)} note={`95th percentile ${ms(t.p95_ms)}`} />
        <Tile label="Cost per ticket" value={usd(t.cost_per_run)} note={`${usd(t.cost_usd)} in total`} />
        <Tile label="Handed to a person" value={String(t.handoffs)} note={t.runs ? `${Math.round(100 * t.handoffs / t.runs)}% of runs` : ""} />
        <Tile label="Runs with a failure" value={String(t.failures)} note={t.failures ? "⚠ See the runs below" : "None"} />
      </div>
      {runId && <RunTrace id={runId} />}
      <div className="card scroll">
        <h2>Delay and failures by step</h2>
        <table>
          <thead><tr><th>Step</th><th>Type</th><th className="wide">Median delay</th><th>95th pct.</th><th>Calls</th><th>Failed</th><th>Cost</th></tr></thead>
          <tbody>
            {data.steps.map((s) => (
              <tr key={s.name} title={`${s.name}: median ${ms(s.median_ms)}, ${s.calls} calls`}>
                <td>{words(s.name)}</td><td>{s.kind}</td>
                <td><span className="bar" style={{ width: `${70 * s.median_ms / longest}%` }} /> {ms(s.median_ms)}</td>
                <td>{ms(s.p95_ms)}</td><td>{s.calls}</td><td>{s.failed > 0 ? `✕ ${s.failed}` : 0}</td><td>{usd(s.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card scroll">
        <h2>Latest runs</h2>
        <table>
          <thead><tr><th>Run</th><th>Ticket</th><th>Result</th><th>Queue</th><th>Delay</th><th>Cost</th><th>Failure</th></tr></thead>
          <tbody>
            {data.runs.map((r) => (
              <tr key={r.id} className={r.id === runId ? "selected" : ""}>
                <td><a href={`#/monitoring/${r.id}`}>Run {r.id}</a></td>
                <td><a href={`#/tickets/${r.ticket_id}`}>{r.subject}</a></td>
                <td>{r.status}{r.handoff_reason && `: ${words(r.handoff_reason)}`}</td><td>{r.queue}</td>
                <td>{ms(r.latency_ms)}</td><td>{usd(r.cost_usd)}</td>
                <td>{r.failure ? <span className="fail">✕ {r.failure}</span> : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const Tile = ({ label, value, note }: { label: string; value: string; note?: string }) => (
  <div className="card tile"><span className="muted">{label}</span><b>{value}</b><span className="muted">{note}</span></div>
);

function RunTrace({ id }: { id: number }) {
  const { data: run, error } = usePoll<RunRow & { steps: Step[] }>(`/runs/${id}`, 2000);
  if (!run) return <div className="card">{error || "Loading…"}</div>;
  const total = Math.max(run.latency_ms ?? 0, ...run.steps.map((s) => s.offset_ms + s.duration_ms), 1);
  return (
    <section className="card" aria-label="Run trace">
      <h2>Run {run.id}: {run.subject}</h2>
      <p className="muted">
        {run.model} · {ms(run.latency_ms)} · {usd(run.cost_usd)} · {run.status}{run.handoff_reason && `: ${words(run.handoff_reason)}`}
      </p>
      {run.steps.map((s) => (
        <details key={s.id} className="step">
          <summary>
            <span>{words(s.name)} <span className="muted">{s.kind}</span></span>
            <span className="track" title={`Starts at ${ms(s.offset_ms)}, takes ${ms(s.duration_ms)}`}>
              <span className={`bar ${s.status === "ok" ? "" : "bad"}`}
                style={{ marginLeft: `${100 * s.offset_ms / total}%`, width: `${Math.max(100 * s.duration_ms / total, 0.5)}%` }} />
            </span>
            <span>{ms(s.duration_ms)}</span><span>{usd(s.cost_usd)}</span>
            <span className={s.status === "ok" ? "" : "fail"}>{s.status === "ok" ? "✓ ok" : `✕ ${s.status}`}</span>
          </summary>
          {s.error && <p className="fail">{s.error}</p>}
          {s.kind === "llm" && <p className="muted">{s.input_tokens} tokens in, {s.output_tokens} tokens out</p>}
          <pre>{JSON.stringify({ input: s.input, output: s.output }, null, 2)}</pre>
        </details>
      ))}
    </section>
  );
}
