import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { History, ChevronLeft, ChevronRight } from "lucide-react";
import { post } from "./api";
import type { Member, Log } from "./model";
type Frame = {
  tick: number;
  label: string;
  queued: number;
  checks: number;
  balances: Pick<Member, "node_id" | "available" | "reserved" | "consumed">[];
  pending: number;
  transit: number;
  offline: string[];
  blocked: string[];
  records: Log[];
};
type Replay = { frames: Frame[]; mismatch: number | null; truncated: boolean };
const keys = ["available", "reserved", "consumed"] as const;

export function Debugger() {
  const [index, seek] = useState(0);
  const { data, error, isPending, mutate } = useMutation({
    mutationFn: () => post<Replay>("replay", {}),
    onSuccess: (d) => seek(d.frames.length - 1),
  });
  const frames = data?.frames ?? [];
  const f = frames[index],
    prior = frames[index - 1];
  const next = frames.findIndex(
    (x, i) =>
      i > index &&
      x.records.some(
        (r) =>
          r.event.includes("drop") ||
          ["crash", "link", "restart"].includes(r.action?.op ?? ""),
      ),
  );
  return (
    <section className="debugger">
      <h2>
        <History />
        Replay debugger
      </h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutate();
        }}
      >
        <button className="primary" disabled={isPending}>
          {isPending ? "Replaying…" : "Replay snapshot"}
        </button>
        Rebuild the first 1,000 interactive steps in separate stores. Live
        playback continues independently.
      </form>
      {error && <p role="alert">{error.message}</p>}
      {data && (
        <p role="status" className={data.mismatch === null ? "green" : "red"}>
          {data.mismatch === null
            ? "Replay matched · " + (frames.length - 1) + " steps"
            : "Diverged at step " + data.mismatch}
          {data.truncated ? " · prefix only" : ""}
        </p>
      )}
      {f && (
        <>
          <div className="row">
            <button
              aria-label="Previous frame"
              disabled={!index}
              onClick={() => seek(index - 1)}
            >
              <ChevronLeft />
            </button>
            <input
              type="range"
              aria-label="Replay step"
              min={0}
              max={frames.length - 1}
              value={index}
              onChange={(e) => seek(Number(e.target.value))}
            />
            <button
              aria-label="Next frame"
              disabled={index === frames.length - 1}
              onClick={() => seek(index + 1)}
            >
              <ChevronRight />
            </button>
            <button disabled={next < 0} onClick={() => seek(next)}>
              Next fault
            </button>
          </div>
          <p>
            Historical step {index} · T+{f.tick} · {f.label} · {f.queued} queued
            · {f.transit} in transit · {f.pending} pending receipts
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Node</th>
                  <th>Historical allocation</th>
                  {keys.map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {f.balances.map((n, i) => (
                  <tr key={n.node_id}>
                    <td>
                      {n.node_id}{" "}
                      {f.offline.includes(n.node_id)
                        ? "· offline (cached)"
                        : ""}
                    </td>
                    <td>
                      <div
                        className="meter"
                        style={{
                          width: Math.max(
                            1,
                            ((n.available + n.reserved + n.consumed) * 200) /
                              Math.max(
                                ...f.balances.map(
                                  (b) => b.available + b.reserved + b.consumed,
                                ),
                              ),
                          ),
                        }}
                      >
                        {keys.map((k) => (
                          <i key={k} style={{ flex: n[k] }} />
                        ))}
                      </div>
                    </td>
                    {keys.map((k) => {
                      const delta = n[k] - (prior?.balances[i][k] ?? n[k]);
                      return (
                        <td key={k}>
                          {n[k]}{" "}
                          {delta !== 0 && (
                            <span className={delta > 0 ? "green" : "amber"}>
                              ({delta > 0 ? "+" : ""}
                              {delta})
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <details>
            <summary>
              Blocked links ({f.blocked.length}) and trace records (
              {f.records.length})
            </summary>
            <pre>
              {JSON.stringify(
                { blocked: f.blocked, records: f.records },
                null,
                2,
              )}
            </pre>
          </details>
        </>
      )}
    </section>
  );
}
