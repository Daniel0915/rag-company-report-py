// 흐름 패널의 노드·영역·선 목록. 노드 ID는 서버(app/flow.py)가 보내는 이벤트의 node/from과 같다.

export type NodeKind = "client" | "app" | "guard" | "tool" | "model" | "mcp" | "db" | "ext";

export interface FlowNode {
  x: number;
  y: number;
  kind: NodeKind;
  type: string; // 노드 위에 작게 보이는 종류
  ko: string;
  en: string;
}

export const NODE_W = 132;
export const NODE_H = 54;
export const VIEWBOX = "-26 -14 1180 822";

export const NODES: Record<string, FlowNode> = {
  browser: { x: 60, y: 203, kind: "client", type: "클라이언트", ko: "채팅 화면", en: "Browser" },
  router: { x: 226, y: 203, kind: "app", type: "애플리케이션", ko: "API 라우터", en: "FastAPI /chat" },
  guard: { x: 226, y: 330, kind: "guard", type: "가드레일", ko: "가드레일", en: "app/guardrails" },
  chatsvc: { x: 382, y: 116, kind: "app", type: "애플리케이션", ko: "기본 답변 서비스", en: "CompanyChatService" },
  agentsvc: { x: 382, y: 290, kind: "app", type: "애플리케이션", ko: "에이전트 서비스", en: "AgentService" },
  executor: { x: 382, y: 420, kind: "app", type: "애플리케이션", ko: "도구 실행기", en: "ToolExecutor" },
  t_search: { x: 538, y: 360, kind: "tool", type: "도구", ko: "공시 검색", en: "search_disclosures" },
  t_graph: { x: 538, y: 424, kind: "tool", type: "도구", ko: "지분 그래프 조회", en: "query_ownership_graph" },
  t_list: { x: 538, y: 488, kind: "tool", type: "도구", ko: "최근 공시 목록", en: "list_recent_disclosures" },
  t_fin: { x: 538, y: 552, kind: "tool", type: "도구", ko: "재무 조회", en: "get_financials" },
  t_dart: { x: 538, y: 616, kind: "tool", type: "외부 MCP 도구", ko: "DART 조회", en: "dart_*" },
  t_krx: { x: 538, y: 680, kind: "tool", type: "외부 MCP 도구", ko: "시세 조회", en: "krx_*" },
  t_web: { x: 538, y: 744, kind: "tool", type: "도구", ko: "웹 검색·계산", en: "web_search, calculate" },
  ollama_embed: { x: 712, y: 56, kind: "model", type: "LLM · 로컬", ko: "임베딩 모델", en: "Ollama bge-m3" },
  ollama_chat: { x: 712, y: 116, kind: "model", type: "LLM · 로컬", ko: "로컬 답변 모델", en: "Ollama qwen2.5" },
  deepseek: { x: 712, y: 176, kind: "model", type: "LLM · 외부 API", ko: "답변 모델", en: "DeepSeek API" },
  claude: { x: 712, y: 236, kind: "model", type: "LLM · 구독 CLI", ko: "답변 모델", en: "Claude CLI" },
  mcp_ours: { x: 886, y: 236, kind: "mcp", type: "MCP 서버", ko: "우리 MCP 서버", en: "mcp_server.py" },
  mcp_dart: { x: 886, y: 630, kind: "mcp", type: "MCP 서버", ko: "전자공시 MCP 서버", en: "opendart-mcp" },
  mcp_krx: { x: 886, y: 694, kind: "mcp", type: "MCP 서버", ko: "시세 MCP 서버", en: "pykrx-mcp" },
  neo4j: { x: 1060, y: 440, kind: "db", type: "DB", ko: "그래프·벡터 DB", en: "Neo4j" },
  dartapi: { x: 1060, y: 552, kind: "ext", type: "외부 API", ko: "전자공시 API", en: "OpenDART" },
  krx: { x: 1060, y: 694, kind: "ext", type: "외부 API", ko: "시세 데이터", en: "KRX·네이버 금융" },
  tavily: { x: 1060, y: 756, kind: "ext", type: "외부 API", ko: "웹 검색 API", en: "Tavily" },
};

export interface FlowRegion {
  label: string;
  kind: NodeKind;
  ids: string[];
}

export const REGIONS: FlowRegion[] = [
  { label: "클라이언트", kind: "client", ids: ["browser"] },
  {
    label: "애플리케이션 · FastAPI 서버 프로세스",
    kind: "app",
    ids: ["router", "guard", "chatsvc", "agentsvc", "executor", "t_search", "t_graph", "t_list", "t_fin", "t_dart", "t_krx", "t_web"],
  },
  { label: "LLM · 임베딩", kind: "model", ids: ["ollama_embed", "ollama_chat", "deepseek", "claude"] },
  { label: "Claude CLI가 띄움", kind: "mcp", ids: ["mcp_ours"] },
  { label: "외부 MCP 서버 (uvx)", kind: "mcp", ids: ["mcp_dart", "mcp_krx"] },
  { label: "DB", kind: "db", ids: ["neo4j"] },
  { label: "외부 API", kind: "ext", ids: ["dartapi", "krx", "tavily"] },
];

export const KIND_LABEL: Record<NodeKind, string> = {
  client: "클라이언트",
  app: "애플리케이션",
  guard: "가드레일",
  tool: "도구",
  model: "LLM·임베딩",
  mcp: "MCP 서버",
  db: "DB",
  ext: "외부 API",
};

// 늘 흐리게 보이는 뼈대 선. 요청에서 실제로 지난 선(from→node)은 이벤트에서 더해진다.
export const BASE_EDGES: [string, string][] = [
  ["browser", "router"],
  ["router", "chatsvc"],
  ["router", "agentsvc"],
  ["agentsvc", "executor"],
  ["executor", "t_search"],
  ["executor", "t_graph"],
  ["executor", "t_list"],
  ["executor", "t_fin"],
  ["executor", "t_dart"],
  ["executor", "t_krx"],
  ["executor", "t_web"],
  ["t_search", "neo4j"],
  ["t_graph", "neo4j"],
  ["t_list", "neo4j"],
  ["t_fin", "dartapi"],
  ["t_dart", "mcp_dart"],
  ["t_krx", "mcp_krx"],
  ["t_web", "tavily"],
  ["mcp_dart", "dartapi"],
  ["mcp_krx", "krx"],
];

// MCP 서버가 바깥 API로 가는 것은 우리 코드에서 보이지 않는다. 그 서버가 그 API를 쓴다는 고정 지식이다.
export const MCP_UPSTREAM: Record<string, string> = { mcp_dart: "dartapi", mcp_krx: "krx" };
export const TOOL_MCP: Record<string, string> = { t_dart: "mcp_dart", t_krx: "mcp_krx" };

export const edgeKey = (a: string, b: string) => `${a}>${b}`;

// 길게 가로지르는 선은 빈 통로로 돌린다. 열 순서(클라이언트 → 애플리케이션 → LLM → MCP → DB·외부 API) 때문에
// 곧게 이으면 다른 노드나 영역 이름 위를 지나기 때문이다. 좌표는 위 NODES 배치에 맞춘 값이다.
const LANE_DB = 296; // 기본 답변 서비스 → DB: LLM 열 아래, 도구 열 위의 빈 줄
const LANE_MCP = 310; // 우리 MCP 서버 → 도구: 같은 빈 줄(두 선은 한 요청에 함께 나오지 않는다)
const CORRIDOR_X = 625; // 애플리케이션 영역과 LLM 영역 사이의 세로 통로

function routedPath(a: string, b: string): string | null {
  const p = NODES[a];
  const q = NODES[b];
  if (a === "chatsvc" && b === "neo4j") {
    const x1 = p.x + NODE_W / 2;
    const x2 = q.x - NODE_W / 2;
    return `M${x1},${p.y} C${x1 + 90},${p.y} ${x1 + 90},${LANE_DB} ${CORRIDOR_X - 5},${LANE_DB} L${x2 - 44},${LANE_DB} C${x2 - 18},${LANE_DB} ${x2 - 18},${q.y} ${x2},${q.y}`;
  }
  if (a === "mcp_ours" && q.kind === "tool") {
    const top = p.y + NODE_H / 2;
    const x2 = q.x + NODE_W / 2;
    return `M${p.x},${top} L${p.x},${LANE_MCP - 20} C${p.x},${LANE_MCP} ${p.x - 20},${LANE_MCP} ${p.x - 40},${LANE_MCP} L${CORRIDOR_X + 15},${LANE_MCP} C${CORRIDOR_X},${LANE_MCP} ${CORRIDOR_X},${q.y} ${x2},${q.y}`;
  }
  return null;
}

export function edgePath(a: string, b: string): string {
  const p = NODES[a];
  const q = NODES[b];
  if (!p || !q) return "";
  const routed = routedPath(a, b);
  if (routed) return routed;
  const dx = q.x - p.x;
  if (Math.abs(dx) < 1) {
    // 같은 열: 위아래로 잇는다
    const down = q.y > p.y;
    const y1 = p.y + (down ? NODE_H / 2 : -NODE_H / 2);
    const y2 = q.y + (down ? -NODE_H / 2 : NODE_H / 2);
    return `M${p.x},${y1} L${q.x},${y2}`;
  }
  const x1 = p.x + Math.sign(dx) * (NODE_W / 2);
  const x2 = q.x - Math.sign(dx) * (NODE_W / 2);
  const mx = (x1 + x2) / 2;
  return `M${x1},${p.y} C${mx},${p.y} ${mx},${q.y} ${x2},${q.y}`;
}
