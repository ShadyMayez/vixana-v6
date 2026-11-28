// The automation editor's graph: geometry, connecting with loop refusal, node defaults and starter workflows.
// Pure functions, so the canvas code stays thin and these are tested on their own (automations.test.tsx).

import type { ExperimentModel, FlowEdge, FlowNode, NodeSpec, ParamSpec } from "./api";

/** Node shapes, as on the canvas: small squares, wide AI nodes, round sub-nodes. */
export const NODE = 96;
export const WIDE_W = 240;
export const SUB = 72;
const PORT_GAP = 26;
// kept for callers that place things relative to a node
export const NODE_W = NODE;
export const NODE_H = NODE;

export type Point = { x: number; y: number };
export type Specs = Record<string, NodeSpec>;

export const isTrigger = (type: string) => type.startsWith("trigger.");

export function boxOf(spec: NodeSpec | undefined): { w: number; h: number; shape: "square" | "wide" | "round" } {
  if (spec?.sub) return { w: SUB, h: SUB, shape: "round" };
  if (spec?.wide) return { w: WIDE_W, h: NODE, shape: "wide" };
  return { w: NODE, h: NODE, shape: "square" };
}

/** A node's outputs: a Switch has one per rule; "error" when its On error setting asks for an error output. */
export function outputsOf(node: FlowNode, spec: NodeSpec | undefined): string[] {
  if (!spec) return [];
  let outs = [...spec.outputs];
  if (spec.dynamic_outputs === "switch") {
    const rules = Array.isArray(node.params.rules) ? (node.params.rules as { output?: string }[]) : [];
    const seen = new Set<string>();
    outs = (rules.length ? rules : [{}]).map((r, i) => {
      let name = String(r?.output || `output ${i}`);
      if (seen.has(name)) name = `${name} ${i}`;
      seen.add(name);
      return name;
    });
    if (node.params.fallback === "extra output") outs.push("fallback");
  }
  if (node.settings?.on_error === "error_output") outs.push("error");
  return outs;
}

function spread(count: number, index: number, length: number): number {
  return length / 2 + (index - (count - 1) / 2) * PORT_GAP;
}

/** Where a port sits in world coordinates: data inputs on the left, outputs on the right, a sub-node's link on top,
 *  an AI node's model / memory / tool ports along its bottom. */
export function portPoint(node: FlowNode, spec: NodeSpec | undefined, side: "in" | "out" | "ai", port: string): Point {
  const { w, h } = boxOf(spec);
  if (side === "ai") {
    const ports = spec?.ai_inputs ?? [];
    const i = Math.max(0, ports.indexOf(port));
    return { x: node.x + (w / (ports.length + 1)) * (i + 1), y: node.y + h };
  }
  if (side === "out" && port === "ai") return { x: node.x + w / 2, y: node.y };
  const ports = side === "in" ? spec?.inputs ?? [] : outputsOf(node, spec);
  const i = Math.max(0, ports.indexOf(port));
  return { x: node.x + (side === "in" ? 0 : w), y: node.y + spread(Math.max(1, ports.length), i, h) };
}

/** A soft horizontal S-curve from an output to an input; AI links run vertically, from a sub-node up to its node. */
export function edgePath(a: Point, b: Point, vertical = false): string {
  if (vertical) {
    const dy = Math.max(40, Math.abs(b.y - a.y) / 2);
    return `M ${a.x} ${a.y} C ${a.x} ${a.y - dy}, ${b.x} ${b.y + dy}, ${b.x} ${b.y}`;
  }
  const dx = Math.max(48, Math.abs(b.x - a.x) / 2);
  return `M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`;
}

/** The point halfway along a connection (for its + and delete buttons, and its item count). */
export function midPoint(a: Point, b: Point): Point {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
}

/** Whether a connection source -> target would close a loop. */
export function wouldLoop(edges: FlowEdge[], source: string, target: string): boolean {
  if (source === target) return true;
  const seen = new Set<string>();
  const stack = [target];
  while (stack.length) {
    const id = stack.pop()!;
    if (id === source) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    for (const e of edges) if (e.source === id) stack.push(e.target);
  }
  return false;
}

export type Connect = { edges: FlowEdge[] } | { error: string };

/** Add a connection, or say why it cannot be made. */
export function connect(edges: FlowEdge[], nodes: FlowNode[], specs: Specs, source: string, port: string,
                        target: string, targetPort?: string): Connect {
  const from = nodes.find((n) => n.id === source);
  const to = nodes.find((n) => n.id === target);
  if (!from || !to) return { error: "That node no longer exists." };
  const toSpec = specs[to.type];
  const fromSpec = specs[from.type];
  if (port === "ai" || fromSpec?.sub) {
    const kind = fromSpec?.sub;
    if (!kind || !toSpec?.ai_inputs?.includes(kind)) return { error: `${fromSpec?.label ?? "This"} attaches only to an AI node's ${kind ?? ""} port.` };
    if (targetPort && targetPort !== kind) return { error: `Attach it to the ${kind} port.` };
    if (edges.some((e) => e.source === source && e.target === target)) return { edges };
    if (kind === "model" && edges.some((e) => e.target === target && e.target_port === "model"))
      return { error: "That AI node already has a chat model; remove it first." };
    return { edges: [...edges, { id: `e-${source}-ai-${target}-${kind}`, source, port: "ai", target, target_port: kind }] };
  }
  if (toSpec?.sub) return { error: "Sub-nodes are attached by dragging from their top dot to an AI node's port." };
  if (!toSpec?.inputs.length) return { error: `${toSpec?.label ?? "This node"} takes no input.` };
  // dropped on the card rather than on a port: the first input that has nothing connected yet
  const free = toSpec.inputs.find((p) => !edges.some((e) => e.target === target && (e.target_port || toSpec.inputs[0]) === p));
  const inPort = targetPort && toSpec.inputs.includes(targetPort) ? targetPort : free ?? toSpec.inputs[0];
  if (!outputsOf(from, fromSpec).includes(port)) return { error: "That output does not exist." };
  if (wouldLoop(edges, source, target)) return { error: "That would make a loop: automations run one way." };
  if (edges.some((e) => e.source === source && e.port === port && e.target === target && (e.target_port ?? toSpec.inputs[0]) === inPort))
    return { edges };
  const id = `e-${source}-${port}-${target}-${inPort}`;
  return { edges: [...edges, { id, source, port, target, target_port: toSpec.inputs.length > 1 ? inPort : null }] };
}

export function removeNode(nodes: FlowNode[], edges: FlowEdge[], id: string): { nodes: FlowNode[]; edges: FlowEdge[] } {
  return { nodes: nodes.filter((n) => n.id !== id), edges: edges.filter((e) => e.source !== id && e.target !== id) };
}

export function newNodeId(nodes: FlowNode[], type: string): string {
  const base = type.split(".").pop()!.replace(/[^a-z0-9]/gi, "");
  let i = 1;
  while (nodes.some((n) => n.id === `${base}${i}`)) i += 1;
  return `${base}${i}`;
}

export function uniqueName(nodes: FlowNode[], label: string): string {
  if (!nodes.some((n) => n.name === label)) return label;
  let i = 2;
  while (nodes.some((n) => n.name === `${label} ${i}`)) i += 1;
  return `${label} ${i}`;
}

export function defaultParams(spec: NodeSpec): Record<string, unknown> {
  return Object.fromEntries(spec.params.filter((p) => p.default !== null && p.default !== undefined).map((p) => [p.key, p.default]));
}

export function visible(param: ParamSpec, params: Record<string, unknown>, spec: NodeSpec): boolean {
  const defaults = defaultParams(spec);
  return Object.entries(param.show_if ?? {}).every(([k, v]) => (params[k] ?? defaults[k]) === v);
}

/** The experiment a new model node starts with: the best-scoring one for the newest experiment's target. */
export function bestExperiment(models: ExperimentModel[], target?: string): ExperimentModel | undefined {
  if (!models.length) return undefined;
  const goal = target ?? models[0].target;
  const pool = models.filter((m) => m.target === goal && m.score != null);
  if (!pool.length) return models.find((m) => m.target === goal);
  return pool.reduce((best, m) => ((m.higher_is_better ? m.score! > best.score! : m.score! < best.score!) ? m : best));
}

export function makeNode(spec: NodeSpec, nodes: FlowNode[], at: Point, models: ExperimentModel[] = []): FlowNode {
  const params = defaultParams(spec);
  if (spec.type === "model.predict") {
    const best = bestExperiment(models);
    if (best) params.run_id = best.run_id;
  }
  return { id: newNodeId(nodes, spec.type), type: spec.type, name: uniqueName(nodes, spec.label), x: Math.round(at.x), y: Math.round(at.y), params };
}

export type Template = { key: string; title: string; text: string; build: (specs: Specs, models: ExperimentModel[]) => { nodes: FlowNode[]; edges: FlowEdge[] } };

function chain(specs: Specs, models: ExperimentModel[], steps: [string, Record<string, unknown>?, string?][], startY = 160) {
  const nodes: FlowNode[] = [];
  steps.forEach(([type, params, name], i) => {
    const node = makeNode(specs[type], nodes, { x: 80 + i * 260, y: startY }, models);
    nodes.push({ ...node, name: name ?? node.name, params: { ...node.params, ...(params ?? {}) } });
  });
  const edges: FlowEdge[] = nodes.slice(1).map((n, i) => ({ id: `e${i}`, source: nodes[i].id, port: "main", target: n.id, target_port: null }));
  return { nodes, edges };
}

export const TEMPLATES: Template[] = [
  {
    key: "blank", title: "Blank", text: "A manual trigger on an empty canvas.",
    build: (specs, models) => chain(specs, models, [["trigger.manual"]]),
  },
  {
    key: "score-file", title: "Score a file with a model",
    text: "Read a CSV, predict with your best experiment, write the scored rows to a new file.",
    build: (specs, models) => chain(specs, models, [
      ["trigger.manual"], ["data.read", { path: "" }], ["model.predict"], ["output.write", { path: "scored-{date}.csv" }],
    ]),
  },
  {
    key: "webhook", title: "Webhook → model → answer",
    text: "Another program posts rows; the model's predictions go back in the answer.",
    build: (specs, models) => chain(specs, models, [["trigger.webhook"], ["model.predict"], ["output.respond"]]),
  },
  {
    key: "two-models", title: "Two models side by side",
    text: "One table through two experiments' models at once; both predictions side by side in one file.",
    build: (specs, models) => {
      const base = chain(specs, models, [["trigger.manual"], ["data.read"]]);
      const second = models.find((m) => m.run_id !== bestExperiment(models)?.run_id);
      const a = makeNode(specs["model.predict"], base.nodes, { x: 640, y: 60 }, models);
      const nodesA = [...base.nodes, { ...a, name: "Model A" }];
      const b = makeNode(specs["model.predict"], nodesA, { x: 640, y: 260 }, models);
      const nodesB = [...nodesA, { ...b, name: "Model B", params: { ...b.params, ...(second ? { run_id: second.run_id } : {}) } }];
      const merge = makeNode(specs["transform.merge"], nodesB, { x: 920, y: 160 }, models);
      const write = makeNode(specs["output.write"], [...nodesB, merge], { x: 1200, y: 160 }, models);
      const nodes = [...nodesB, { ...merge, params: { mode: "side by side" } }, { ...write, params: { ...write.params, path: "both-models-{date}.csv" } }];
      const read = base.nodes[1].id;
      const edges: FlowEdge[] = [...base.edges,
        { id: "ea", source: read, port: "main", target: a.id, target_port: null },
        { id: "eb", source: read, port: "main", target: b.id, target_port: null },
        { id: "ma", source: a.id, port: "main", target: merge.id, target_port: "a" },
        { id: "mb", source: b.id, port: "main", target: merge.id, target_port: "b" },
        { id: "mw", source: merge.id, port: "main", target: write.id, target_port: null }];
      return { nodes, edges };
    },
  },
];

/** Tidy up: lay the nodes out left to right by how many steps they are from the trigger; sub-nodes under their node. */
export function tidyUp(nodes: FlowNode[], edges: FlowEdge[], specs: Specs): FlowNode[] {
  const data = nodes.filter((n) => !specs[n.type]?.sub);
  const depth = new Map<string, number>();
  const main = edges.filter((e) => e.port !== "ai");
  const roots = data.filter((n) => !main.some((e) => e.target === n.id));
  const queue = roots.map((n) => n.id);
  roots.forEach((n) => depth.set(n.id, 0));
  while (queue.length) {
    const id = queue.shift()!;
    for (const e of main.filter((x) => x.source === id)) {
      const d = (depth.get(id) ?? 0) + 1;
      if (d > (depth.get(e.target) ?? -1)) {
        depth.set(e.target, d);
        queue.push(e.target);
      }
    }
  }
  const columns = new Map<number, FlowNode[]>();
  data.forEach((n) => columns.set(depth.get(n.id) ?? 0, [...(columns.get(depth.get(n.id) ?? 0) ?? []), n]));
  const placed = new Map<string, Point>();
  let x = 80;
  [...columns.keys()].sort((a, b) => a - b).forEach((d) => {
    const col = columns.get(d)!;
    const width = Math.max(...col.map((n) => boxOf(specs[n.type]).w));
    col.forEach((n, i) => placed.set(n.id, { x, y: 200 + (i - (col.length - 1) / 2) * 190 }));
    x += width + 110;
  });
  nodes.filter((n) => specs[n.type]?.sub).forEach((sub) => {
    const link = edges.find((e) => e.source === sub.id && e.port === "ai");
    const parent = link ? placed.get(link.target) : undefined;
    if (!parent) return placed.set(sub.id, { x: sub.x, y: sub.y });
    const siblings = edges.filter((e) => e.target === link!.target && e.port === "ai").map((e) => e.source);
    const i = siblings.indexOf(sub.id);
    placed.set(sub.id, { x: parent.x + (i - (siblings.length - 1) / 2) * 110 + (WIDE_W - SUB) / 2, y: parent.y + 190 });
  });
  return nodes.map((n) => ({ ...n, ...(placed.get(n.id) ?? {}) }));
}
