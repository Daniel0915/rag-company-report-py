<template>
  <section :class="['card', 'elev-sm', 'flow-panel', { collapsed, wide: wide && !collapsed }]" aria-label="요청 흐름">
    <header class="flow-head">
      <div>
        <div class="card-title">요청 흐름</div>
        <p class="flow-status" aria-live="polite">
          <template v-if="current">
            <span class="flow-dot" aria-hidden="true"></span>
            <b>{{ current.title }}</b>
            <span class="text-muted"> · {{ seconds(elapsed) }}</span>
          </template>
          <template v-else-if="summary">{{ summary }}</template>
          <span v-else class="text-muted">질문을 보내면 요청이 지나가는 곳이 여기 표시됩니다.</span>
        </p>
      </div>
      <div class="flow-actions">
        <button v-if="!collapsed" type="button" class="btn flow-toggle" :aria-pressed="wide" @click="toggleWide">
          {{ wide ? "나란히 보기" : "넓게 보기" }}
        </button>
        <button type="button" class="btn flow-toggle" :aria-expanded="!collapsed" @click="toggle">
          {{ collapsed ? "펼치기" : "접기" }}
        </button>
      </div>
    </header>

    <template v-if="!collapsed">
      <ul class="flow-legend">
        <li v-for="(label, kind) in KIND_LABEL" :key="kind"><i :class="`k-${kind}`"></i>{{ label }}</li>
        <li><i class="k-active"></i>지금 실행 중</li>
      </ul>

      <svg :viewBox="VIEWBOX" class="flow-graph" role="img" :aria-label="graphLabel">
        <g v-for="r in regionBoxes" :key="r.label" :class="['region', `k-${r.kind}`, { faded: !r.used }]">
          <rect :x="r.x" :y="r.y" :width="r.w" :height="r.h" rx="14" />
          <text :x="r.x + 12" :y="r.y + 17">{{ r.label }}</text>
        </g>
        <path
          v-for="e in edgeList"
          :key="e.key"
          :d="e.d"
          :class="['edge', e.state]"
        />
        <g
          v-for="(n, id) in NODES"
          :key="id"
          :class="['node', `k-${n.kind}`, nodeState.get(id) ?? (started ? 'idle' : '')]"
          :transform="`translate(${n.x - NODE_W / 2},${n.y - NODE_H / 2})`"
        >
          <rect :width="NODE_W" :height="NODE_H" rx="10" />
          <text :x="NODE_W / 2" y="15" class="n-type">{{ n.type }}</text>
          <text :x="NODE_W / 2" y="32" class="n-ko">{{ n.ko }}</text>
          <text :x="NODE_W / 2" y="47" class="n-en">({{ n.en }})</text>
        </g>
      </svg>

      <ol ref="logEl" class="flow-log">
        <li v-for="s in visibleSteps" :key="s.id" :class="['flow-row', s.state]">
          <button type="button" class="flow-row-head" :aria-expanded="open.has(s.id)" @click="flip(s.id)">
            <span class="flow-time">+{{ seconds(s.startMs) }}</span>
            <span class="flow-title">{{ s.title }}</span>
            <span class="flow-path">{{ label(s.from) }} → {{ label(s.node) }}</span>
            <span class="flow-took">{{ s.state === "error" ? (s.endMs === null ? "중단" : "실패") : s.endMs === null ? "실행 중" : seconds(s.endMs - s.startMs) }}</span>
          </button>
          <dl v-if="open.has(s.id)" class="flow-detail">
            <template v-for="(v, k) in s.detail" :key="k">
              <dt>{{ k }}</dt>
              <dd>{{ v }}</dd>
            </template>
          </dl>
        </li>
      </ol>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { KIND_LABEL, NODES, NODE_H, NODE_W, REGIONS, BASE_EDGES, VIEWBOX, edgeKey, edgePath } from "../flowGraph";
import { extraEdges, flowStore, graphState, steps } from "../flowStore";

// 접힘·넓게 보기 상태는 브라우저에 기억한다. 저장소를 못 쓰면 이번 화면에서만 기억한다.
const readFlag = (key: string) => {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
};
const writeFlag = (key: string, on: boolean) => {
  try {
    localStorage.setItem(key, on ? "1" : "0");
  } catch {
    /* 무시 */
  }
};
const collapsed = ref(readFlag("flowPanelCollapsed"));
const wide = ref(readFlag("flowPanelWide"));
function toggle() {
  collapsed.value = !collapsed.value;
  writeFlag("flowPanelCollapsed", collapsed.value);
}
function toggleWide() {
  wide.value = !wide.value;
  writeFlag("flowPanelWide", wide.value);
}

const allSteps = computed(() => steps(flowStore.events, flowStore.running));
// 요청 도착·응답 반환은 그림에만 쓰고 기록 목록에서는 뺀다
const visibleSteps = computed(() => allSteps.value.filter((s) => s.step !== "request" && s.step !== "response"));
const graph = computed(() => graphState(allSteps.value));
const nodeState = computed(() => graph.value.nodes);
const started = computed(() => flowStore.events.length > 0);

const edgeList = computed(() => {
  const seen = new Map<string, [string, string]>();
  for (const [a, b] of [...BASE_EDGES, ...extraEdges(allSteps.value)]) {
    if (NODES[a] && NODES[b]) seen.set(edgeKey(a, b), [a, b]);
  }
  return [...seen.entries()].map(([key, [a, b]]) => ({ key, d: edgePath(a, b), state: graph.value.edges.get(key) ?? "" }));
});

const regionBoxes = computed(() =>
  REGIONS.map((r) => {
    const xs = r.ids.map((id) => NODES[id].x);
    const ys = r.ids.map((id) => NODES[id].y);
    const pad = 12;
    const top = 22;
    return {
      ...r,
      x: Math.min(...xs) - NODE_W / 2 - pad,
      y: Math.min(...ys) - NODE_H / 2 - pad - top,
      w: Math.max(...xs) - Math.min(...xs) + NODE_W + pad * 2,
      h: Math.max(...ys) - Math.min(...ys) + NODE_H + pad * 2 + top,
      used: !started.value || r.ids.some((id) => nodeState.value.has(id)),
    };
  })
);

// 진행 중인 가장 최근 단계(서비스 단계는 요청 내내 열려 있어 빼고 본다)
const current = computed(() =>
  [...visibleSteps.value].reverse().find((s) => s.state === "active" && s.step !== "service") ??
  (flowStore.running ? visibleSteps.value.find((s) => s.state === "active") : undefined)
);
const summary = computed(() => {
  if (!started.value || flowStore.running) return "";
  const last = flowStore.events[flowStore.events.length - 1];
  const head =
    flowStore.outcome === "disconnected" ? "중단 · 연결이 끊겼습니다" : flowStore.outcome === "error" ? "실패" : "완료";
  const failed = flowStore.outcome === "answer" && visibleSteps.value.some((s) => s.state === "error");
  return `${head} · ${seconds(last.t_ms)} · ${visibleSteps.value.length}단계${failed ? " · 실패한 단계 있음" : ""}`;
});
const graphLabel = computed(() => (current.value ? `지금 ${label(current.value.node)} 실행 중` : "요청 흐름 그림"));

// 지난 시간 표시는 0.1초마다 다시 그린다
const now = ref(performance.now());
let timer: number | undefined;
watch(
  () => flowStore.running,
  (running) => {
    window.clearInterval(timer);
    if (running) timer = window.setInterval(() => (now.value = performance.now()), 100);
  },
  { immediate: true }
);
onBeforeUnmount(() => window.clearInterval(timer));
const elapsed = computed(() => (flowStore.startedAt === null ? 0 : now.value - flowStore.startedAt));

const open = reactive(new Set<number>());
function flip(id: number) {
  if (open.has(id)) open.delete(id);
  else open.add(id);
}
watch(
  () => flowStore.startedAt,
  () => open.clear()
);

const logEl = ref<HTMLOListElement | null>(null);
watch(
  () => visibleSteps.value.length,
  async () => {
    await nextTick();
    if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight;
  }
);

function seconds(ms: number) {
  return `${(ms / 1000).toFixed(2)}초`;
}
function label(id: string | null) {
  if (!id) return "-";
  return NODES[id]?.ko ?? id;
}
</script>

<style scoped>
.flow-panel {
  padding: var(--space-4);
  /* 채팅을 아래로 내려도 패널이 화면에 남아 있게 한다 */
  position: sticky;
  top: 68px;
  max-height: calc(100vh - 84px);
  overflow: auto;
  --k-client: #191f28;
  --k-app: #3182f6;
  --k-guard: #c2255c;
  --k-tool: #00a896;
  --k-model: #7c5cff;
  --k-mcp: #f08c00;
  --k-db: #c2410c;
  --k-ext: #8b95a1;
  --k-active: #ff5a36;
}
.flow-panel.collapsed { padding-bottom: var(--space-3); }
.flow-head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); }
.flow-status { margin: 2px 0 0; font-size: 13px; min-height: 20px; }
.flow-dot {
  display: inline-block; width: 8px; height: 8px; border-radius: 50%;
  background: var(--k-active); margin-right: 6px; vertical-align: 1px;
  animation: blink 1s ease-in-out infinite;
}
.flow-actions { display: flex; gap: var(--space-2); flex: none; }
.flow-toggle { font-size: 13px; padding: 6px 12px; }

.flow-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; list-style: none; padding: 0; margin: var(--space-3) 0 var(--space-2); font-size: 12px; color: var(--color-muted); }
.flow-legend i { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 5px; vertical-align: 0; }
.k-client { --k: var(--k-client); } .k-app { --k: var(--k-app); } .k-guard { --k: var(--k-guard); } .k-tool { --k: var(--k-tool); }
.k-model { --k: var(--k-model); } .k-mcp { --k: var(--k-mcp); } .k-db { --k: var(--k-db); }
.k-ext { --k: var(--k-ext); } .k-active { --k: var(--k-active); }
.flow-legend i { background: var(--k); }

.flow-graph { width: 100%; height: auto; display: block; }
/* 넓게 보기에서도 그림이 화면 높이를 넘지 않게 한다 */
.flow-panel.wide { position: static; max-height: none; }
.flow-panel.wide .flow-graph { max-width: min(1240px, calc((100vh - 220px) * 1.45)); margin: 0 auto; }
.region rect { fill: none; stroke: var(--k); stroke-width: 1.2; stroke-dasharray: 6 5; opacity: 0.55; }
.region text { fill: var(--k); font-size: 12px; font-weight: 600; }
.region.faded { opacity: 0.35; }

.edge { fill: none; stroke: var(--color-divider); stroke-width: 1.4; transition: stroke 0.25s; }
.edge.done { stroke: var(--color-text); stroke-width: 1.8; }
.edge.error { stroke: #e0433f; stroke-width: 1.8; }
.edge.active { stroke: var(--k-active); stroke-width: 2.6; stroke-dasharray: 8 6; animation: flow 0.6s linear infinite; }

.node rect { fill: var(--color-surface); stroke: var(--k); stroke-width: 1.5; transition: stroke-width 0.25s, opacity 0.25s; }
.node text { text-anchor: middle; }
.node .n-type { font-size: 10.5px; font-weight: 700; fill: var(--k); }
.node .n-ko { font-size: 13.5px; font-weight: 700; fill: var(--color-text); }
.node .n-en { font-size: 10.5px; fill: var(--color-muted); }
.node.idle { opacity: 0.32; }
.node.done rect { stroke-width: 2.4; }
.node.error rect { stroke: #e0433f; stroke-width: 2.6; }
.node.active rect { stroke: var(--k-active); stroke-width: 3; filter: drop-shadow(0 0 7px rgba(255, 90, 54, 0.5)); }
.node.active { animation: blink 1s ease-in-out infinite; }

.flow-log { list-style: none; margin: var(--space-3) 0 0; padding: 0; max-height: 260px; overflow: auto; border-top: 1px solid var(--color-divider); }
.flow-row { border-bottom: 1px solid var(--color-divider); }
.flow-row-head {
  all: unset; box-sizing: border-box; width: 100%; cursor: pointer;
  display: grid; grid-template-columns: 64px 1fr auto 56px; gap: var(--space-2); align-items: baseline;
  padding: 7px 4px; font-size: 13px;
}
.flow-row-head:focus-visible { outline: 2px solid var(--color-accent); outline-offset: -2px; border-radius: 6px; }
.flow-row-head:hover { background: var(--color-surface-soft); }
.flow-time, .flow-took { color: var(--color-muted); font-variant-numeric: tabular-nums; font-size: 12px; }
.flow-took { text-align: right; }
.flow-title { font-weight: 600; }
.flow-path { color: var(--color-muted); font-size: 12px; }
.flow-row.active .flow-took { color: var(--k-active); font-weight: 600; }
.flow-row.error .flow-took { color: #e0433f; font-weight: 600; }
.flow-detail { display: grid; grid-template-columns: max-content 1fr; gap: 4px var(--space-3); margin: 0 4px 10px 72px; font-size: 12px; }
.flow-detail dt { color: var(--color-muted); }
.flow-detail dd { margin: 0; word-break: break-all; white-space: pre-wrap; }

@keyframes flow { to { stroke-dashoffset: -14; } }
@keyframes blink { 50% { opacity: 0.6; } }
@media (prefers-reduced-motion: reduce) {
  .edge.active, .node.active, .flow-dot { animation: none; }
}
</style>
