"""경로별 흐름 이벤트 순서. 노드 순서가 실제 실행 순서와 같아야 패널이 실제를 보여 준다."""
from app import flow
from app.llm.ollama import OllamaReply
from app.models import ChatTurnDto
from app.services.company_chat import CompanyChatService
from app.vector.document import Document
from app.vector.neo4j_store import Neo4jVectorStore

CORP = "00126380"


def _starts(events):
    return [(e.step, e.node, e.frm) for e in events if e.phase == "start"]


class _FlowStore:
    """실제 Neo4jVectorStore처럼 임베딩과 벡터 검색 단계를 낸다."""

    def similarity_search(self, query, top_k, metadata_filter=None):
        with flow.step("embed", "ollama_embed", "질문 임베딩"):
            pass
        with flow.step("vector_search", "neo4j", "벡터 검색"):
            pass
        return [Document(text="본문", metadata={"rcept_no": "1", "pblntf_ty": "D", "section_title": "주주"})]


class _Registry:
    def for_company(self, corp_code):
        return _FlowStore()


class _Graph:
    def expand_retrieved_context(self, *args):
        return []


class _Ollama:
    def generate(self, system_prompt, user_prompt):
        return "NONE" if "Cypher" in user_prompt else "다시 쓴 질문"

    def chat(self, system_prompt, user_prompt):
        return OllamaReply("답변", 100)


def test_basic_path_event_order():
    service = CompanyChatService(_Ollama(), object(), _Registry(), _Graph())
    events = []
    with flow.recording(events.append):
        service.chat("배당금은?", CORP, 4, [ChatTurnDto(role="user", content="안녕")], "local")
    assert _starts(events) == [
        ("service", "chatsvc", "router"),
        ("rewrite", "ollama_chat", "chatsvc"),
        ("embed", "ollama_embed", "chatsvc"),
        ("vector_search", "neo4j", "chatsvc"),
        ("text2cypher", "ollama_chat", "chatsvc"),
        ("vector_cypher", "neo4j", "chatsvc"),
        ("llm_call", "ollama_chat", "chatsvc"),
    ]
    assert all(e.phase != "error" for e in events)


def test_text2cypher_query_runs_as_cypher_step():
    class Ollama(_Ollama):
        def generate(self, system_prompt, user_prompt):
            return "MATCH (c:Company) RETURN c.name" if "Cypher" in user_prompt else "q"

    class Graph(_Graph):
        def run_read_only_query(self, cypher):
            return "삼성전자"

    service = CompanyChatService(Ollama(), object(), _Registry(), Graph())
    events = []
    with flow.recording(events.append):
        service.chat("최대주주는?", CORP, 4, [], "local")
    steps = [s for s, _, _ in _starts(events)]
    assert steps[-2:] == ["cypher", "llm_call"] and "vector_cypher" not in steps


class _Embedding:
    def embed_one(self, text):
        return [0.1] * 3


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, cypher, **params):
        return []


class _Driver:
    def session(self, **kwargs):
        return _Session()


def test_vector_store_emits_embed_and_search():
    store = Neo4jVectorStore(
        driver=_Driver(), embedding_client=_Embedding(), label="L", index_name="i",
        embedding_dimension=3, constraint_name="c",
    )
    events = []
    with flow.recording(events.append):
        store.similarity_search("q", top_k=4)
    assert [(s, n) for s, n, _ in _starts(events)] == [("embed", "ollama_embed"), ("vector_search", "neo4j")]
