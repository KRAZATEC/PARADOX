import { useMutation } from "@tanstack/react-query";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  Cell,
} from "recharts";
import { post } from "./api";
type Results = {
  rows: {
    policy: string;
    label: string;
    fulfilled_units: number;
    invariant_violations: number;
    unsafe: boolean;
    messages: number;
    fairness: number | null;
  }[];
  directory: string;
  csv: string;
};
function download(name: string, data: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], { type: "text/plain" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export function Research() {
  const { mutate, data, isPending, error } = useMutation({
    mutationFn: (config: Record<string, number>) =>
      post<Results>("compare", config),
  });
  return (
    <>
      <section>
        <h2>Paired simulation · B0 – B5</h2>
        <p>
          Replay the same eight requests and fault schedule across six policies.
          B1 intentionally allows overspending. All timing uses virtual ticks.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            mutate(
              Object.fromEntries(
                Array.from(new FormData(e.currentTarget), ([k, v]) => [
                  k,
                  Number(v),
                ]),
              ),
            );
          }}
        >
          <label>
            Seed
            <input
              name="seed"
              type="number"
              min={0}
              max={999999}
              defaultValue={17}
              required
            />
          </label>
          <label>
            Capacity
            <input
              name="capacity"
              type="number"
              min={3}
              max={10000}
              defaultValue={12}
              required
            />
          </label>
          <label>
            EMA weight (%)
            <input
              name="alpha_percent"
              type="number"
              min={1}
              max={100}
              defaultValue={50}
              required
            />
          </label>
          <button className="primary" disabled={isPending}>
            {isPending ? "Running…" : "Run comparison"}
          </button>
        </form>
        {error && <p role="alert">{error.message}</p>}
      </section>
      {data && (
        <section>
          <h2>Fulfilled units</h2>
          <ResponsiveContainer width="100%" height={245}>
            <BarChart data={data.rows}>
              <XAxis dataKey="policy" stroke="#a3b6cd" />
              <YAxis stroke="#a3b6cd" />
              <Tooltip
                contentStyle={{ background: "#0c1524" }}
                cursor={{ fill: "#20344a" }}
              />
              <Bar dataKey="fulfilled_units" radius={[6, 6, 0, 0]}>
                {data.rows.map((r) => (
                  <Cell
                    key={r.policy}
                    fill={r.unsafe ? "#ff7786" : "#45d8e8"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Policy",
                    "Units",
                    "Violations",
                    "Messages",
                    "Fairness",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr key={r.policy}>
                    <td className={r.unsafe ? "red" : ""}>
                      {r.policy} · {r.label}
                    </td>
                    <td>{r.fulfilled_units}</td>
                    <td>{r.invariant_violations}</td>
                    <td>{r.messages}</td>
                    <td>{r.fairness?.toFixed(3) ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <form>
            <button
              type="button"
              onClick={() => download("results.csv", data.csv)}
            >
              Export CSV
            </button>
            <button
              type="button"
              onClick={() =>
                download("results.json", JSON.stringify(data.rows, null, 2))
              }
            >
              Export JSON
            </button>
            data/{data.directory}
          </form>
        </section>
      )}
    </>
  );
}
