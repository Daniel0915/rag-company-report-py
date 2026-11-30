// 지금 질문의 흐름 이벤트와, 이벤트에서 계산한 노드·선 상태.
import { reactive } from "vue";
import type { FlowEvent } from "./api";
import { MCP_UPSTREAM, TOOL_MCP, edgeKey } from "./flowGraph";

export type State = "active" | "done" | "error";

export interface FlowStep {
  id: number;
  step: string;
  node: string;
  from: string | null;
  title: string;
  tool: string | null;
  startMs: number;
  endMs: number | null;
  state: State;
  detail: Record<string, string>;
}

export type Outcome = "answer" | "error" | "disconnected";

export const flowStore = reactive({
  events: [] as FlowEvent[],
  startedAt: null as number | null, // performance.now() 기준
  running: false,
  outcome: null as Outcome | null,
});

export function startFlow(): void {
  flowStore.events = [];
  flowStore.startedAt = performance.now();
  flowStore.running = true;
  flowStore.outcome = null;
}

export function pushFlow(e: FlowEvent): void {
  flowStore.events.push(e);
}

export function finishFlow(outcome: Outcome): void {
  flowStore.running = false;
  flowStore.outcome = outcome;
}

// 같은 id의 start/end/error를 한 단계로 합친다. 순서는 seq 순서.
// running이 false인데 끝나지 않은 단계는 중단된 것이다(연결 끊김·오류). 실행 중으로 남겨 두지 않는다.
export function steps(events: FlowEvent[], running = true): FlowStep[] {
  const byId = new Map<number, FlowStep>();
  for (const e of [...events].sort((a, b) => a.seq - b.seq)) {
    const s = byId.get(e.id);
    if (!s) {
      byId.set(e.id, {
        id: e.id,
        step: e.step,
        node: e.node,
        from: e.from,
        title: e.title,
        tool: e.tool,
        startMs: e.t_ms,
        endMs: e.phase === "start" ? null : e.t_ms,
        // 요청 도착은 시작만 있는 순간 이벤트, 응답 반환은 끝만 있는 순간 이벤트다
        state: e.phase === "error" ? "error" : e.phase === "end" || e.step === "request" ? "done" : "active",
        detail: { ...e.detail },
      });
      continue;
    }
    if (e.phase !== "start") {
      s.endMs = e.t_ms;
      s.state = e.phase === "error" ? "error" : "done";
    }
    Object.assign(s.detail, e.detail);
  }
  const all = [...byId.values()];
  if (!running) {
    for (const s of all) {
      if (s.state === "active") {
        s.state = "error";
        s.detail["상태"] = "중단됨";
      }
    }
  }
  return all;
}

function stronger(a: State | undefined, b: State): State {
  if (a === "active" || b === "active") return "active";
  if (a === "error" || b === "error") return "error";
  return "done";
}

// 단계마다 칠할 노드와 선. 이벤트가 직접 말하지 않는 선은 고정 지식으로 더한다.
export function graphState(all: FlowStep[]) {
  const nodes = new Map<string, State>();
  const edges = new Map<string, State>();
  const mark = (a: string | null, b: string, st: State) => {
    if (a) edges.set(edgeKey(a, b), stronger(edges.get(edgeKey(a, b)), st));
    nodes.set(b, stronger(nodes.get(b), st));
    if (a && !nodes.has(a)) nodes.set(a, "done");
  };
  for (const s of all) {
    // 서비스 단계는 요청 내내 열려 있어서 점등하면 늘 켜져 보인다. 진행 중이어도 완료처럼 진하게만 칠한다.
    const st: State = s.step === "service" && s.state === "active" ? "done" : s.state;
    mark(s.from, s.node, st);
    if (s.step === "tool_call" && s.from === "executor") mark("agentsvc", "executor", st === "error" ? "done" : st);
    if (s.step === "tool_call" && s.from === "mcp_ours") {
      mark("claude", "mcp_ours", st === "error" ? "done" : st);
      const mcp = TOOL_MCP[s.node];
      if (mcp && s.state === "done") {
        mark(s.node, mcp, "done");
        mark(mcp, MCP_UPSTREAM[mcp], "done");
      }
    }
    if (s.step === "mcp_call" && MCP_UPSTREAM[s.node]) mark(s.node, MCP_UPSTREAM[s.node], s.state);
  }
  return { nodes, edges };
}

export function extraEdges(all: FlowStep[]): [string, string][] {
  const out: [string, string][] = [];
  for (const s of all) if (s.from) out.push([s.from, s.node]);
  if (all.some((s) => s.from === "mcp_ours")) out.push(["claude", "mcp_ours"]);
  return out;
}
