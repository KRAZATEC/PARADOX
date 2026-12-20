export type Entry = {
  event_id: string;
  event_type: string;
  origin_node_id: string;
  origin_sequence: number;
  dependencies: string[];
  payload: { amount: number };
};
export type Member = {
  node_id: string;
  online: boolean;
  available: number;
  reserved: number;
  consumed: number;
  seen: string[];
  local: Entry[];
  holds: { reservation_id: string; amount: number }[];
  requested: number;
  served: number;
  reports: string[];
};
export type Log = {
  at: number;
  event: string;
  source?: string;
  target?: string;
  node?: string;
  kind?: string;
  action?: { op: string; node: string };
  result?: { error?: string; amount: number; state: string };
  proposals?: unknown[];
};
export type Snapshot = {
  nodes: Member[];
  events: Entry[];
  tick: number;
  checks: number;
  capacity: number;
  transit: number;
  verdict: string;
  queued: number;
  paused: boolean;
  converged: boolean;
  seed: number;
  serial: number;
  trace: Log[];
  links: {
    source: string;
    target: string;
    enabled: boolean;
    loss: number;
    duplicate: number;
    latency: number;
    reorder: number;
    drop: string[];
  }[];
  transfers: {
    sender: string;
    destination: string;
    amount: number;
    transfer_id: string;
    accepted: boolean;
    acknowledged: boolean;
  }[];
};
export function verdict(
  status: string,
  live: boolean,
  nodes: Pick<Member, "online">[],
) {
  return live &&
    (status === "VIOLATED" ||
      (nodes.length === 5 && nodes.every((n) => n.online)))
    ? status
    : "UNKNOWN/STALE";
}
export function rollup(
  nodes: Member[],
  key: "available" | "reserved" | "consumed",
) {
  return nodes.reduce((sum, n) => sum + n[key], 0);
}
export function describe(l: Log) {
  if (l.result)
    return (
      "Node " +
      l.node +
      " · " +
      (l.result.error?.replaceAll("_", " ") ||
        (l.result.state || "prepared") + " · " + l.result.amount + " units")
    );
  if (l.action) return [l.action.node, l.action.op].filter(Boolean).join(" · ");
  return [
    l.event.replaceAll("_", " "),
    l.kind,
    l.source ? l.source + " → " + l.target : l.node,
  ]
    .filter(Boolean)
    .join(" · ");
}
