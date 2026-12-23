import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { usePoll } from "./api";
import { MonitoringPage } from "./Monitoring";
import "./style.css";
import { TicketsPage } from "./Tickets";

function App() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => setHash(location.hash);
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  const [page, id] = hash.replace("#/", "").split("/");
  const health = usePoll<{ model: string }>("/health", 30_000);
  const monitoring = page === "monitoring";
  return (
    <>
      <header>
        <strong>Brindlecove support</strong>
        <nav>
          <a href="#/tickets" aria-current={!monitoring ? "page" : undefined}>Tickets</a>
          <a href="#/monitoring" aria-current={monitoring ? "page" : undefined}>Monitoring</a>
        </nav>
        <span className="muted">Model: {health.data?.model ?? "…"}</span>
      </header>
      <p className="notice">Demo with synthetic data. The company, customers and tickets are invented, and no email is sent.</p>
      <main>{monitoring ? <MonitoringPage runId={Number(id) || null} /> : <TicketsPage ticketId={Number(id) || null} />}</main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
