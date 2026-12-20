import cytoscape from "cytoscape";
import { useEffect, useRef } from "react";
import { Maximize, Minus, Plus } from "lucide-react";
import type { Snapshot } from "./model";

const coords = [
  [0.14, 0.39],
  [0.85, 0.39],
  [0.5, 0.17],
  [0.27, 0.76],
  [0.73, 0.76],
];
function marker(color: string) {
  return (
    "data:image/svg+xml;charset=utf-8," +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80" viewBox="0 0 80 80"><circle cx="40" cy="40" r="38" fill="${color}" opacity=".09"/><circle cx="40" cy="40" r="30" fill="#102339" stroke="${color}" stroke-width="1.4"/><g fill="none" stroke="${color}" stroke-width="2"><rect x="28" y="29" width="24" height="9" rx="2"/><rect x="28" y="42" width="24" height="9" rx="2"/><path d="M32 33.5h3m-3 13h3"/></g><circle cx="62" cy="20" r="6" fill="${color}" stroke="#091420" stroke-width="3"/></svg>`,
    )
  );
}
export function Atlas({
  s,
  select,
  reduce,
}: {
  s: Snapshot;
  select: (n: string) => void;
  reduce: boolean;
}) {
  const host = useRef<HTMLDivElement>(null),
    graph = useRef<cytoscape.Core | null>(null),
    last = useRef(s.serial);
  const choose = useRef(select);
  choose.current = select;
  useEffect(() => {
    const root = host.current!;
    const cy = cytoscape({
      container: root,
      layout: { name: "preset" },
      minZoom: 0.4,
      maxZoom: 2.5,
      userZoomingEnabled: false,
      style: [
        {
          selector: "node",
          style: {
            width: 70,
            height: 70,
            "background-opacity": 0,
            "background-fit": "contain",
            label: "data(title)",
            color: "#eff6ff",
            "font-size": 12,
            "font-weight": 600,
            "font-family": "Inter Variable, sans-serif",
            "text-valign": "bottom",
            "text-background-color": "#0c1626",
            "text-background-opacity": 0.96,
            "text-background-padding": "3px",
            "text-background-shape": "roundrectangle",
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.4,
            "curve-style": "straight",
            "line-color": "#286284",
          },
        },
        {
          selector: ".broken",
          style: { "line-color": "#f67d86", "line-style": "dashed" },
        },
        {
          selector: ".fault",
          style: { "line-color": "#fbb65a", "line-style": "dotted" },
        },
        {
          selector: ".packet",
          style: {
            width: 8,
            height: 8,
            "background-opacity": 1,
            "background-color": "#69faff",
            label: "",
            "border-width": 2,
            "border-color": "#14dfff",
            "border-opacity": 0.4,
          },
        },
      ],
    });
    graph.current = cy;
    cy.on("tap", "node", (e) => {
      if (!e.target.hasClass("packet")) choose.current(e.target.id());
    });
    const observer = new ResizeObserver(() => {
      cy.resize();
      if (cy.nodes().length) cy.fit(cy.elements(), 32);
    });
    observer.observe(root);
    return () => {
      observer.disconnect();
      cy.destroy();
    };
  }, []);
  useEffect(() => {
    const cy = graph.current!;
    cy.batch(() => {
      s.nodes.forEach(({ node_id: id, online }, i) => {
        const [x, y] = coords[i];
        const node = cy.$id(id).length
          ? cy.$id(id)
          : cy.add({
              data: { id, title: "Node " + id },
              position: { x: x * cy.width(), y: y * cy.height() },
            });
        if (node.data("online") !== online) {
          node.data("online", online);
          node.style(
            "background-image",
            marker(online ? "#48e4ec" : "#ff7786"),
          );
        }
      });
      for (const l of s.links) {
        if (l.source > l.target) continue;
        const id = l.source + l.target;
        const r = s.links.find(
          (r) => r.source === l.target && r.target === l.source,
        )!;
        const edge = cy.$id(id).length
          ? cy.$id(id)
          : cy.add({ data: { id, source: l.source, target: l.target } });
        edge.classes(
          [l, r].some((x) => !x.enabled)
            ? "broken"
            : [l, r].some(
                  (x) =>
                    x.loss ||
                    x.reorder ||
                    x.duplicate ||
                    x.drop.length ||
                    x.latency !== 1,
                )
              ? "fault"
              : "",
        );
      }
    });
    if (!reduce && s.serial > last.current)
      for (const l of s.trace
        .slice(last.current - s.serial)
        .filter((l) => l.event === "deliver")) {
        const dot = cy.add({
          data: { title: "" },
          classes: "packet",
          position: { ...cy.$id(l.source!).position() },
          grabbable: false,
        });
        dot.animate(
          { position: { ...cy.$id(l.target!).position() } },
          {
            duration: 330,
            complete: () => {
              dot.remove();
            },
          },
        );
      }
    last.current = s.serial;
  }, [s, reduce]);
  function zoom(factor: number) {
    const cy = graph.current!;
    if (factor)
      cy.zoom({
        level: cy.zoom() * factor,
        renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
      });
    else cy.fit(cy.elements(), 32);
  }
  return (
    <div className="map">
      <div ref={host} className="absolute inset-0" aria-hidden="true" />
      <div className="tools">
        {[Plus, Minus, Maximize].map((Icon, i) => (
          <button
            key={i}
            aria-label={["Zoom in", "Zoom out", "Fit topology"][i]}
            onClick={() => zoom([1.2, 0.8, 0][i])}
          >
            <Icon size={15} />
          </button>
        ))}
      </div>
      <div className="legend">
        <span>Connected</span>
        <span>Impaired</span>
        <span>Partition</span>
      </div>
    </div>
  );
}
