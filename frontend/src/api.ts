export interface WatchedCompany {
  name: string;
  corpCode: string;
  stockCode: string;
}

export interface IndexResult {
  corpName: string;
  rceptNo: string;
  reportNm: string;
  status: string;
  chunks: number;
}

export interface SourceItem {
  corpName: string;
  reportNm: string;
  rceptNo: string;
  sectionTitle: string;
  docType: string | null;
}

export interface ChatResponse {
  answer: string;
  sources: SourceItem[];
}

export interface IndexedChunk {
  id: string;
  corpCode: string;
  corpName: string;
  reportNm: string;
  rceptNo: string;
  pblntfTy: string;
  docType: string;
  sectionTitle: string;
  rceptDt: string;
  textPreview: string;
}

export interface IndexedChunkPage {
  items: IndexedChunk[];
  total: number;
}

export interface FilerDisclosure {
  filerName: string;
  reportNm: string;
  rceptDt: string;
  rceptNo: string;
}

export interface RelatedCompany {
  corpCode: string;
  corpName: string;
}

export interface AdminDocument {
  id: string;
  corpCode: string;
  corpName: string;
  title: string;
  category: string;
  description: string;
  docDate: string;
  fileName: string;
  uploadedAt: string;
  chunkCount: number;
}

const API = "/api/company-report";
const ADMIN_API = "/api/admin/documents";

async function postJSON<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "요청 실패");
  return data as T;
}

export async function fetchWatchlist(): Promise<WatchedCompany[]> {
  const res = await fetch(`${API}/watchlist`);
  return res.json();
}

export async function triggerIndex(bgnDe?: string, endDe?: string): Promise<IndexResult[]> {
  const params = new URLSearchParams();
  if (bgnDe) params.set("bgn_de", bgnDe);
  if (endDe) params.set("end_de", endDe);
  const query = params.toString();
  const res = await fetch(`${API}/index${query ? `?${query}` : ""}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "공시 가져오기 실패");
  return data as IndexResult[];
}

export async function triggerNewsFetch(): Promise<IndexResult[]> {
  const res = await fetch("/api/admin/news/fetch", { method: "POST" });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "뉴스 가져오기 실패");
  return data as IndexResult[];
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export type ChatProvider = "local" | "deepseek" | "claude";

export function sendChatMessage(
  question: string,
  corpCode: string,
  history: ChatTurn[] = [],
  topK?: number,
  provider: ChatProvider = "local",
  agent = false
): Promise<ChatResponse> {
  return postJSON(`${API}/chat`, { question, corpCode, history, topK, provider, agent });
}

export async function fetchAdminDocuments(): Promise<AdminDocument[]> {
  const res = await fetch(ADMIN_API);
  if (!res.ok) throw new Error("문서 목록을 불러오지 못했습니다");
  return res.json();
}

export async function uploadAdminDocument(formData: FormData): Promise<AdminDocument> {
  const res = await fetch(ADMIN_API, { method: "POST", body: formData });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "업로드 실패");
  return data as AdminDocument;
}

export async function fetchIndexedChunks(params: {
  corpCode?: string;
  sourceType?: string;
  limit: number;
  offset: number;
}): Promise<IndexedChunkPage> {
  const q = new URLSearchParams();
  if (params.corpCode) q.set("corpCode", params.corpCode);
  if (params.sourceType) q.set("sourceType", params.sourceType);
  q.set("limit", String(params.limit));
  q.set("offset", String(params.offset));
  const res = await fetch(`/api/admin/indexed-chunks?${q.toString()}`);
  if (!res.ok) throw new Error("저장된 데이터를 불러오지 못했습니다");
  return res.json();
}

export async function fetchFilers(corpCode: string): Promise<FilerDisclosure[]> {
  const res = await fetch(`/api/admin/graph/filers?corpCode=${encodeURIComponent(corpCode)}`);
  if (!res.ok) throw new Error("제출인 목록을 불러오지 못했습니다");
  return res.json();
}

export async function fetchRelatedCompanies(filerName: string): Promise<RelatedCompany[]> {
  const res = await fetch(`/api/admin/graph/related-companies?filerName=${encodeURIComponent(filerName)}`);
  if (!res.ok) throw new Error("관련 기업을 불러오지 못했습니다");
  return res.json();
}

export async function deleteAdminDocument(id: string): Promise<void> {
  const res = await fetch(`${ADMIN_API}/${id}`, { method: "DELETE" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}) as { error?: string });
    throw new Error(data.error || "삭제 실패");
  }
}

// ---------- 흐름 이벤트 스트리밍 (/chat/stream) ----------

export interface FlowEvent {
  seq: number;
  id: number;
  t_ms: number;
  phase: "start" | "end" | "error";
  step: string;
  node: string;
  from: string | null;
  title: string;
  detail: Record<string, string>;
  tool: string | null;
}

export interface ChatRequestBody {
  question: string;
  corpCode: string;
  history: ChatTurn[];
  topK: number;
  provider: ChatProvider;
  agent: boolean;
}

const DISCONNECTED = "연결이 끊겼습니다. 다시 질문해 주세요";

class ServerError extends Error {}

/** SSE 블록 하나(빈 줄로 나뉜 덩어리)를 event 이름과 data 문자열로 나눈다. */
function parseBlock(block: string): { kind: string; data: string } {
  let kind = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) kind = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return { kind, data: data.join("\n") };
}

/**
 * 흐름 이벤트를 받으며 답을 기다린다. 스트리밍 주소가 없는 서버(404·405)면 기존 /chat으로 한 번
 * 다시 보낸다. 그 밖의 실패에서는 다시 보내지 않는다: 서버가 이미 답을 만들기 시작했을 수 있어서,
 * 다시 보내면 토큰과 사용량을 두 번 쓰고 대화 기록이 겹친다.
 */
export async function streamChat(
  body: ChatRequestBody,
  onFlow: (e: FlowEvent) => void
): Promise<ChatResponse> {
  let res: Response;
  try {
    res = await fetch(`${API}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("서버에 연결하지 못했습니다. 서버가 켜져 있는지 확인해 주세요");
  }
  if (res.status === 404 || res.status === 405) {
    return sendChatMessage(body.question, body.corpCode, body.history, body.topK, body.provider, body.agent);
  }
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || `요청 실패 (HTTP ${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const handle = (block: string): ChatResponse | undefined => {
    const { kind, data } = parseBlock(block);
    if (!data) return undefined;
    const parsed = JSON.parse(data);
    if (kind === "flow") onFlow(parsed as FlowEvent);
    else if (kind === "answer") return parsed as ChatResponse;
    else if (kind === "error") throw new ServerError(parsed.detail || "답변 생성 실패");
    return undefined;
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n?/g, "\n");
      let cut: number;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const answer = handle(buffer.slice(0, cut));
        buffer = buffer.slice(cut + 2);
        if (answer) return answer;
      }
      if (done) {
        const answer = buffer.trim() ? handle(buffer) : undefined; // 빈 줄 없이 끝난 마지막 블록
        if (answer) return answer;
        break;
      }
    }
  } catch (err) {
    if (err instanceof ServerError) throw err;
    throw new Error(DISCONNECTED);
  }
  throw new Error(DISCONNECTED);
}
