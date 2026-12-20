import { create } from "zustand";
import type { Snapshot } from "./model";
const key = location.hash.slice(1) || sessionStorage.getItem("lab") || "";
if (key) {
  sessionStorage.setItem("lab", key);
  history.replaceState(null, "", location.pathname);
}
export const useLab = create<{ s?: Snapshot; live: boolean; denied: boolean }>(
  () => ({ live: false, denied: !key }),
);
export function connect() {
  if (!key) return;
  const ws = new WebSocket("ws://" + location.host + "/stream");
  let last = Date.now();
  const timer = setInterval(() => {
    if (Date.now() - last > 4000) {
      useLab.setState({ live: false });
      ws.close();
    }
  }, 500);
  ws.onopen = () => ws.send(key);
  ws.onmessage = (e) => {
    last = Date.now();
    const s = JSON.parse(e.data);
    if (s) useLab.setState({ s, live: true });
  };
  ws.onclose = (e) => {
    clearInterval(timer);
    useLab.setState({ live: false, denied: e.code === 1008 });
    if (e.code !== 1008) setTimeout(connect, 1300);
  };
}
export async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch("/api/" + path, {
    method: "POST",
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : "Request failed · " + response.status,
    );
  }
  return response.json();
}
