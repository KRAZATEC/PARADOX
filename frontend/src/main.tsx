import { useState, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
} from "@tanstack/react-query";
import { motion, useReducedMotion } from "framer-motion";
import {
  LayoutDashboard,
  Network,
  Server,
  Layers,
  ArrowRightLeft,
  Unplug,
  GitMerge,
  BrainCircuit,
  FlaskConical,
  ScrollText,
  Settings,
  Play,
  Pause,
  SkipForward,
  ChevronRight,
  Clock3,
  ShieldCheck,
  Radio,
  Box,
  LockKeyhole,
  CircleCheck,
  ArrowUpRight,
  Activity,
  Menu,
  RefreshCw,
  Database,
  PanelLeft,
} from "lucide-react";
import { Atlas } from "./Atlas";
import { Debugger } from "./Debugger";
import { describe, rollup, verdict, type Snapshot } from "./model";
import { post, useLab, connect } from "./api";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
const Research = lazy(() =>
  import("./Research").then((m) => ({ default: m.Research })),
);
const pages = [
  "Overview",
  "Network Atlas",
  "Node Explorer",
  "Resource Ledger",
  "Transfer Center",
  "Partition Lab",
  "Reconciliation Explorer",
  "Adaptive Optimizer",
  "Research Lab",
  "Event Inspector",
  "Settings",
];
const icons = [
  LayoutDashboard,
  Network,
  Server,
  Layers,
  ArrowRightLeft,
  Unplug,
  GitMerge,
  BrainCircuit,
  FlaskConical,
  ScrollText,
  Settings,
];
const groups: Record<number, string> = {
  0: "Monitor",
  3: "Operations",
  7: "Analysis",
  10: "System",
};
const client = new QueryClient();
function App() {
  const { s, denied, live } = useLab();
  const [page, open] = useState(0),
    [name, pick] = useState("A"),
    [peer, to] = useState("B"),
    [search, query] = useState(""),
    [eventId, inspect] = useState(""),
    [mobile, menu] = useState(false),
    [compact, collapse] = useState(false);
  const [quiet, motionOff] = useState(localStorage.getItem("quiet") === "true");
  const reduce = useReducedMotion() || quiet;
  const [notice, say] = useState("");
  const control = useMutation({
    mutationFn: (body: unknown) => post<Snapshot>("control", body),
    onSuccess: (next, body) => {
      const last = next.trace.at(-1);
      const op = (body as { op: string }).op;
      say(
        last?.result?.error &&
          ["reserve", "prepare", "commit", "cancel"].includes(op)
          ? last.result.error.replaceAll("_", " ")
          : op + " · tick " + next.tick,
      );
    },
  });
  if (!s)
    return (
      <main role="status">
        {denied
          ? "Open the private URL printed by python -m controller to connect."
          : "Connecting to simulation…"}
      </main>
    );
  const n = s.nodes.find((x) => x.node_id === name)!;
  const status = verdict(s.verdict, live, s.nodes);
  const enabled = live && !control.isPending && status !== "VIOLATED";
  const go = (i: number) => {
    open(i);
    menu(false);
    say("");
    control.reset();
    window.scrollTo(0, 0);
  };
  const select = (id: string) => {
    pick(id);
    if (peer === id) to(name);
    go(2);
  };
  const send = (op: string, fields: object = {}) =>
    control.mutate({ op, node: name, peer, ...fields });
  const nodePicker = (
    <label>
      Node
      <select
        value={name}
        onChange={(e) => {
          if (e.target.value === peer) to(name);
          pick(e.target.value);
        }}
      >
        {s.nodes.map((x) => (
          <option key={x.node_id}>{x.node_id}</option>
        ))}
      </select>
    </label>
  );
  const peerPicker = (
    <label>
      Destination
      <select value={peer} onChange={(e) => to(e.target.value)}>
        {s.nodes
          .filter((x) => x !== n)
          .map((x) => (
            <option key={x.node_id}>{x.node_id}</option>
          ))}
      </select>
    </label>
  );
  const graph = (
    <section>
      <h2>
        <Network />
        Network topology
        <button className="text" onClick={() => go(page === 1 ? 5 : 1)}>
          {page === 1 ? "Inject faults" : "Open atlas"}
          <ArrowUpRight />
        </button>
      </h2>
      <Atlas s={s} select={select} reduce={reduce} />
    </section>
  );
  const keys = ["available", "reserved", "consumed"] as const;
  const totals = keys.map((k) => rollup(s.nodes, k));
  const table = (
    <section>
      <h2>
        <Server />
        Node balances
        <button className="text" onClick={() => go(3)}>
          Ledger
          <ArrowUpRight />
        </button>
      </h2>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {["Node", "Health", ...keys, "Allocation", "Replica"].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {s.nodes.map((x) => (
              <tr key={x.node_id}>
                <td>
                  <button className="link" onClick={() => select(x.node_id)}>
                    Node {x.node_id}
                  </button>
                </td>
                <td className={!x.online ? "red" : live ? "green" : "amber"}>
                  {!x.online ? "Offline" : live ? "Online" : "Stale"}
                </td>
                {keys.map((k) => (
                  <td key={k}>{x[k]}</td>
                ))}
                <td>
                  <div className="meter">
                    {keys.map((k) => (
                      <i key={k} style={{ flex: x[k] }} />
                    ))}
                  </div>
                </td>
                <td>
                  {!live || !x.online
                    ? "Stale"
                    : s.events.every((e) => x.seen.includes(e.event_id))
                      ? "Current"
                      : "Behind"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
  const logs = s.trace.slice().reverse();
  const feed = logs.filter((l) => !["scheduled", "send"].includes(l.event));
  const selected = s.events.find((e) => e.event_id === eventId) ?? s.events[0];
  const timeline = (
    <section>
      <h2>
        <Activity />
        Simulation timeline · latest {s.trace.length} records
      </h2>
      <div className="list">
        {logs.map((l, i) => (
          <details key={s.serial - i}>
            <summary>
              T+{l.at} {describe(l)}
            </summary>
            <pre>{JSON.stringify(l, null, 2)}</pre>
          </details>
        ))}
      </div>
    </section>
  );
  const amountForm = (transfer: boolean) => (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send(transfer ? "prepare" : "reserve", {
          amount: Number(new FormData(e.currentTarget).get("units")),
        });
      }}
    >
      {nodePicker}
      {transfer && peerPicker}
      <label>
        {transfer ? "Transfer units" : "Reservation units"}
        <input
          name="units"
          type="number"
          min={1}
          max={1000000}
          defaultValue={1}
          required
        />
      </label>
      <button className="primary" disabled={!n.online}>
        {transfer ? "Prepare transfer" : "Reserve"}
      </button>
      <span>
        {n.available} available at {name}
      </span>
    </form>
  );
  const sync = (
    <form>
      <button type="button" onClick={() => send("round")}>
        <RefreshCw />
        Queue sync round
      </button>
      Press Play to deliver queued messages and retry pending transfers.
    </form>
  );
  return (
    <div className={compact ? "shell compact" : "shell"}>
      <aside className={mobile ? "show" : ""}>
        <div className="brand">
          <svg
            width="32"
            height="32"
            viewBox="0 0 32 32"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M3 26L16 4l13 22H17l-4-7"
              stroke="#49e0ef"
              strokeWidth="3.5"
            />
            <path d="M9 28l7-12 4 7" stroke="#a393ff" strokeWidth="3.5" />
          </svg>
          PARADOX
          <button
            className="mobile"
            aria-label="Close navigation"
            onClick={() => menu(false)}
          >
            ×
          </button>
        </div>
        <nav aria-label="Control center">
          {pages.map((p, i) => {
            const Icon = icons[i];
            return (
              <div key={p}>
                {groups[i] && <small>{groups[i]}</small>}
                <button
                  aria-current={page === i ? "page" : undefined}
                  onClick={() => go(i)}
                >
                  <Icon />
                  {p}
                </button>
              </div>
            );
          })}
        </nav>
        <div className="foot">
          <Database />
          Simulation · {s.seed}
        </div>
      </aside>
      <div className="content">
        <header>
          <button
            className="mobile"
            aria-label="Navigation"
            onClick={() => menu(!mobile)}
          >
            <Menu />
          </button>
          <button
            className="desktop"
            aria-label="Toggle navigation"
            onClick={() => collapse(!compact)}
          >
            <PanelLeft />
          </button>
          <span className="crumb">
            Control center <ChevronRight />
          </span>
          {pages[page]}
          <span className={"ml-auto " + (live ? "green" : "amber")}>
            <Radio /> {live ? "Connected" : "Disconnected"}
          </span>
          <span className="clock">
            <Clock3 /> T+{s.tick}
          </span>
        </header>
        <main>
          <div className="heading">
            <div>
              <h1>{page === 0 ? "Cluster overview" : pages[page]}</h1>
              <div className="sub">
                Simulation {s.seed} /
                {live
                  ? s.nodes.filter((x) => x.online).length +
                    " of 5 nodes online"
                  : "Last known snapshot"}
                / {s.queued} queued
              </div>
            </div>
            <div className="controls">
              <span className={s.paused ? "amber" : "green"}>
                {s.paused ? "Paused" : "Running"}
              </span>
              <button
                className="primary"
                disabled={!enabled}
                onClick={() => send(s.paused ? "play" : "pause")}
              >
                {s.paused ? <Play /> : <Pause />}
                {s.paused ? "Play" : "Pause"}
              </button>
              <button
                disabled={!enabled || !s.queued}
                onClick={() => send("step")}
              >
                <SkipForward />
                Step
              </button>
            </div>
          </div>
          <div className="strip" role="status">
            <strong
              className={
                status === "VERIFIED"
                  ? "green"
                  : status === "VIOLATED"
                    ? "red"
                    : "amber"
              }
            >
              <ShieldCheck /> {status}
            </strong>{" "}
            Conservation <span>·</span>{" "}
            {status === "VERIFIED"
              ? s.checks + " checks"
              : status === "VIOLATED"
                ? "Halted · last valid cut"
                : "Showing cached observations"}
            <b className={s.converged && live ? "green" : "amber"}>
              {live && s.converged ? "Replicas in sync" : "Replicas stale"}
            </b>
          </div>
          {(notice || control.error) && (
            <button
              className="notice"
              role="status"
              onClick={() => {
                say("");
                control.reset();
              }}
            >
              {control.error?.message ?? notice} ×
            </button>
          )}
          <motion.div
            key={page}
            initial={reduce ? false : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.16 }}
          >
            <fieldset disabled={!enabled}>
              {[0, 3].includes(page) && (
                <div className="cards">
                  {["Capacity", "Available", "Reserved", "Consumed"].map(
                    (label, i) => {
                      const Icon = [Layers, Box, LockKeyhole, CircleCheck][i],
                        v = [s.capacity, ...totals][i];
                      return (
                        <section key={label}>
                          <div>
                            <Icon />
                            {label}
                          </div>
                          <strong>{v.toLocaleString("en-US")}</strong>{" "}
                          <span>
                            {i
                              ? ((v * 100) / s.capacity).toFixed(1) + "%"
                              : "seats"}
                          </span>
                          <div className="bar">
                            <i
                              style={{ width: (v * 100) / s.capacity + "%" }}
                            />
                          </div>
                        </section>
                      );
                    },
                  )}
                </div>
              )}
              {page === 0 && (
                <div className="split">
                  {graph}
                  <section>
                    <h2>
                      <Activity />
                      Live activity
                      <button className="text" onClick={() => go(5)}>
                        Timeline
                        <ArrowUpRight />
                      </button>
                    </h2>
                    <div className="feed">
                      {feed.slice(0, 6).map((l, i) => (
                        <div key={i}>
                          <span
                            className={
                              l.event.includes("drop")
                                ? "red"
                                : l.kind === "batch"
                                  ? "violet"
                                  : "cyan"
                            }
                          >
                            <ArrowRightLeft />
                          </span>
                          <div>
                            <b>{l.kind ?? l.action?.op ?? l.event}</b>
                            <small>{describe(l)}</small>
                          </div>
                          <code>T+{l.at}</code>
                        </div>
                      ))}
                    </div>
                  </section>
                </div>
              )}
              {[1, 5].includes(page) && graph}
              {[0, 1, 3].includes(page) && table}
              {page === 1 && (
                <section>
                  <h2>Directed links</h2>
                  <div className="list">
                    {s.links.map((l) => (
                      <p key={l.source + l.target}>
                        {l.source} → {l.target}
                        {l.enabled ? "Enabled" : "Disconnected"} · {l.latency}{" "}
                        ticks · loss {l.loss} · duplicate {l.duplicate} ·
                        reorder {l.reorder} · dropped{" "}
                        {l.drop.join(", ") || "none"}
                      </p>
                    ))}
                  </div>
                </section>
              )}
              {[2, 3].includes(page) && (
                <section>
                  <h2>
                    Node {name} ·{" "}
                    {n.online ? "Open reservations" : "Offline · cached"}
                  </h2>
                  {amountForm(false)}
                  {n.holds.map((h) => (
                    <div className="row" key={h.reservation_id}>
                      <code>{h.reservation_id.slice(0, 10)}</code>
                      {h.amount} units
                      <div className="ml-auto flex gap-2">
                        {["commit", "cancel"].map((op) => (
                          <button
                            key={op}
                            disabled={!n.online}
                            onClick={() =>
                              send(op, { reservation: h.reservation_id })
                            }
                          >
                            {op}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                  {!n.holds.length && <p>No open reservations</p>}
                </section>
              )}
              {page === 2 && (
                <section>
                  <h2>
                    Node {name} · {n.local.length} signed events
                  </h2>
                  <p>{keys.map((k) => k + " " + n[k]).join(" · ")}</p>
                  {n.local.map((e) => (
                    <button
                      className="row"
                      key={e.event_id}
                      onClick={() => {
                        inspect(e.event_id);
                        go(9);
                      }}
                    >
                      #{e.origin_sequence} {e.event_type} {e.payload.amount}
                    </button>
                  ))}
                </section>
              )}
              {[3, 4].includes(page) && (
                <section>
                  <h2>Rights in transit · {s.transit} units</h2>
                  {amountForm(true)}
                  {sync}
                  {s.transfers.map((t) => (
                    <div className="row" key={t.transfer_id}>
                      <code>{t.transfer_id.slice(0, 10)}</code>
                      {t.sender} → {t.destination} · {t.amount} units
                      <span className={t.acknowledged ? "green" : "amber"}>
                        {t.acknowledged
                          ? "Acknowledged"
                          : t.accepted
                            ? "Accepted · receipt pending"
                            : "In transit"}
                      </span>
                    </div>
                  ))}
                </section>
              )}
              {page === 5 && (
                <>
                  <section>
                    <h2>Inject a simulated fault</h2>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        send("link", {
                          link: {
                            enabled: !f.has("disconnect"),
                            latency: Number(f.get("latency")),
                            loss: Number(f.get("loss")) / 100,
                            duplicate: Number(f.get("duplicate")) / 100,
                            reorder: Number(f.get("reorder")) / 100,
                            drop: f.has("receipt") ? ["receipt"] : [],
                          },
                        });
                      }}
                    >
                      {nodePicker}
                      {peerPicker}
                      {["latency", "loss", "duplicate", "reorder"].map(
                        (k, i) => (
                          <label key={k}>
                            {k} {i ? "%" : "ticks"}
                            <input
                              name={k}
                              type="number"
                              min={0}
                              max={i ? 100 : 1000}
                              required
                              defaultValue={i ? 0 : 1}
                            />
                          </label>
                        ),
                      )}
                      <label>
                        Disconnect
                        <input type="checkbox" name="disconnect" />
                      </label>
                      <label>
                        Drop receipts
                        <input type="checkbox" name="receipt" />
                      </label>
                      <button className="primary">Apply link</button>
                    </form>
                    <form>
                      <button
                        type="button"
                        onClick={() => send("link", { link: {} })}
                      >
                        Restore {name} → {peer}
                      </button>
                      <button
                        type="button"
                        onClick={() => send(n.online ? "crash" : "restart")}
                      >
                        {n.online ? "Crash" : "Restart"} node {name}
                      </button>
                    </form>
                    {sync}
                  </section>
                    <Debugger />
                    {timeline}
                </>
              )}
              {page === 6 && (
                <>
                  <section>
                    <h2>Signed event coverage</h2>
                    {sync}
                    {s.nodes.map((x) => (
                      <details key={x.node_id}>
                        <summary>
                          Node {x.node_id} ·{" "}
                          {x.online
                            ? x.seen.length +
                              " / " +
                              s.events.length +
                              " known events"
                            : "Offline · stale"}
                        </summary>
                        {s.events
                          .filter((e) => !x.seen.includes(e.event_id))
                          .map((e) => (
                            <p key={e.event_id}>
                              Missing {e.origin_node_id} #{e.origin_sequence} ·{" "}
                              {e.event_type}
                            </p>
                          ))}
                      </details>
                    ))}
                  </section>
                  {timeline}
                </>
              )}
              {page === 7 && (
                <section>
                  <h2>PARD · demand windows</h2>
                  <p>
                    Advertise demand, play until delivery, then rebalance from a
                    donor. Play the proposals and queue a sync round to send
                    their certificates.
                  </p>
                  <form>
                    {nodePicker}
                    <button type="button" onClick={() => send("advertise")}>
                      Advertise demand
                    </button>
                    <button
                      type="button"
                      disabled={!n.online}
                      onClick={() => send("rebalance")}
                    >
                      Rebalance from {name}
                    </button>
                  </form>
                  {sync}
                  {s.nodes.map((x) => (
                    <p key={x.node_id}>
                      {x.node_id} {x.served} / {x.requested} units served ·
                      reports from {x.reports.join(", ") || "no peers"}
                    </p>
                  ))}
                  {logs
                    .filter((l) => l.event === "decision")
                    .map((l, i) => (
                      <pre key={i}>
                        T+{l.at} · {l.node} {JSON.stringify(l.proposals)}
                      </pre>
                    ))}
                </section>
              )}
              {page === 9 && (
                <div className="split">
                  <section>
                    <h2>Event journal</h2>
                    <form>
                      <input
                        type="search"
                        aria-label="Search events"
                        placeholder="Search signed events"
                        value={search}
                        onChange={(e) => query(e.target.value)}
                      />
                    </form>
                    <div className="list">
                      {s.events
                        .filter((e) =>
                          JSON.stringify(e)
                            .toLowerCase()
                            .includes(search.toLowerCase()),
                        )
                        .map((e) => (
                          <button
                            key={e.event_id}
                            className="row"
                            aria-pressed={selected === e}
                            onClick={() => inspect(e.event_id)}
                          >
                            {e.origin_node_id} #{e.origin_sequence}
                            {e.event_type}
                            <code>{e.event_id.slice(0, 10)}</code>
                          </button>
                        ))}
                    </div>
                  </section>
                  <section>
                    <h2>Dependencies · {selected.dependencies.length}</h2>
                    {selected.dependencies.map((id) => (
                      <button
                        className="row"
                        key={id}
                        onClick={() => inspect(id)}
                      >
                        ↳ {id.slice(0, 15)}
                      </button>
                    ))}
                    <pre>{JSON.stringify(selected, null, 2)}</pre>
                  </section>
                </div>
              )}
              {page === 10 && (
                <section>
                  <h2>Display preferences</h2>
                  <form>
                    <label>
                      Reduce motion
                      <input
                        type="checkbox"
                        checked={quiet}
                        onChange={(e) => {
                          motionOff(e.target.checked);
                          localStorage.setItem(
                            "quiet",
                            String(e.target.checked),
                          );
                        }}
                      />
                    </label>
                  </form>
                  <p>
                    System motion preferences are always respected. This local
                    simulation uses temporary stores. Stopping the controller
                    clears its cluster. Benchmark exports persist in data/.
                  </p>
                </section>
              )}
            </fieldset>
          </motion.div>
          <div hidden={page !== 8}>
            {page === 8 && (
              <Suspense fallback="Loading research tools…">
                <Research />
              </Suspense>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
connect();
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
