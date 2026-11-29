// 흐름 패널의 노드·영역·선 목록. 노드 ID는 서버(app/flow.py)가 보내는 이벤트의 node/from과 같다.

export type NodeKind = "client" | "app" | "tool" | "model" | "mcp" | "db" | "ext";

export interface FlowNode {
  x: number;
  y: number;
  kind: NodeKind;
  type: string; // 노드 위에 작게 보이는 종류
  ko: string;
  en: string;
}

export const NODE_W = 140;
export const NODE_H = 54;
export const VIEWBOX = "-12 18 1030 640";

export const NODES: Record<string, FlowNode> = {
  browser: { x: 70, y: 72, kind: "client", type: "클라이언트", ko: "채팅 화면", en: "Browser" },
  router: { x: 70, y: 380, kind: "app", type: "애플리케이션", ko: "API 라우터", en: "FastAPI /chat" },
  chatsvc: { x: 240, y: 262, kind: "app", type: "애플리케이션", ko: "기본 답변 서비스", en: "CompanyChatService" },
  agentsvc: { x: 240, y: 510, kind: "app", type: "애플리케이션", ko: "에이전트 서비스", en: "AgentService" },
  executor: { x: 410, y: 510, kind: "app", type: "애플리케이션", ko: "도구 실행기", en: "ToolExecutor" },
  t_search: { x: 580, y: 200, kind: "tool", type: "도구", ko: "공시 검색", en: "search_disclosures" },
  t_graph: { x: 580, y: 262, kind: "tool", type: "도구", ko: "지분 그래프 조회", en: "query_ownership_graph" },
  t_list: { x: 580, y: 324, kind: "tool", type: "도구", ko: "최근 공시 목록", en: "list_recent_disclosures" },
  t_fin: { x: 580, y: 386, kind: "tool", type: "도구", ko: "재무 조회", en: "get_financials" },
  t_dart: { x: 580, y: 448, kind: "tool", type: "외부 MCP 도구", ko: "DART 조회", en: "dart_*" },
  t_krx: { x: 580, y: 510, kind: "tool", type: "외부 MCP 도구", ko: "시세 조회", en: "krx_*" },
  t_web: { x: 580, y: 572, kind: "tool", type: "도구", ko: "웹 검색·계산", en: "web_search, calculate" },
  ollama_embed: { x: 240, y: 72, kind: "model", type: "LLM · 로컬", ko: "임베딩 모델", en: "Ollama bge-m3" },
  ollama_chat: { x: 410, y: 72, kind: "model", type: "LLM · 로컬", ko: "로컬 답변 모델", en: "Ollama qwen2.5" },
  deepseek: { x: 580, y: 72, kind: "model", type: "LLM · 외부 API", ko: "답변 모델", en: "DeepSeek API" },
  claude: { x: 750, y: 72, kind: "model", type: "LLM · 구독 CLI", ko: "답변 모델", en: "Claude CLI" },
  mcp_ours: { x: 750, y: 200, kind: "mcp", type: "MCP 서버", ko: "우리 MCP 서버", en: "mcp_server.py" },
  mcp_dart: { x: 750, y: 448, kind: "mcp", type: "MCP 서버", ko: "전자공시 MCP 서버", en: "opendart-mcp" },
  mcp_krx: { x: 750, y: 510, kind: "mcp", type: "MCP 서버", ko: "시세 MCP 서버", en: "pykrx-mcp" },
  neo4j: { x: 920, y: 262, kind: "db", type: "DB", ko: "그래프·벡터 DB", en: "Neo4j" },
  dartapi: { x: 920, y: 418, kind: "ext", type: "외부 API", ko: "전자공시 API", en: "OpenDART" },
  krx: { x: 920, y: 510, kind: "ext", type: "외부 API", ko: "시세 데이터", en: "KRX·네이버 금융" },
  tavily: { x: 920, y: 572, kind: "ext", type: "외부 API", ko: "웹 검색 API", en: "Tavily" },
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
    ids: ["router", "chatsvc", "agentsvc", "executor", "t_search", "t_graph", "t_list", "t_fin", "t_dart", "t_krx", "t_web"],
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

export function edgePath(a: string, b: string): string {
  const p = NODES[a];
  const q = NODES[b];
  if (!p || !q) return "";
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
