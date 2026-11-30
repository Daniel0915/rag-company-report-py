"""`python -m app.eval` 명령줄: accept, generate, run, compare."""

from __future__ import annotations

import argparse
import functools
import json
from datetime import datetime
from pathlib import Path

from neo4j import GraphDatabase

from app.agent.service import AgentService
from app.config import get_settings
from app.eval.compare import compare, format_comparison
from app.eval.dataset import DatasetError, accept, file_hash, load_items
from app.eval.generate import DEFAULT_QUOTA, EVAL_CLAUDE_TIMEOUT_SECONDS, generate, parse_quota
from app.eval.judge import judge
from app.eval.runner import build_run_file, format_summary, git_commit, index_snapshot, run, run_agent, run_file_name
from app.llm.claude_cli import ClaudeCliClient
from app.llm.openai_compat import OpenAICompatClient
from app.llm.ollama import OllamaClient
from app.services.company_chat import CompanyChatService
from app.services.disclosure_graph import DisclosureGraphService
from app.vector.registry import CompanyVectorStoreRegistry
from app.watchlist import find

DEFAULT_CANDIDATES = "eval/candidates.yaml"
DEFAULT_DATASET = "eval/dataset.yaml"
DEFAULT_RUNS_DIR = "eval/runs"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.eval", description="RAG 평가")
    sub = parser.add_subparsers(dest="command", required=True)

    p_accept = sub.add_parser("accept", help="review가 ok인 후보를 정답셋으로 옮기고 drop은 버린다")
    p_accept.add_argument("--candidates", default=DEFAULT_CANDIDATES)
    p_accept.add_argument("--dataset", default=DEFAULT_DATASET)

    p_gen = sub.add_parser("generate", help="공시 유형별 할당으로 청크를 뽑아 Claude로 후보 문항을 만든다")
    p_gen.add_argument("--corp", required=True, help="워치리스트 기업의 corp_code")
    p_gen.add_argument("--quota", help="유형별 개수 (예: A=6,I=4). 지정한 유형만 뽑는다")
    p_gen.add_argument("--seed", type=int)
    p_gen.add_argument("--candidates", default=DEFAULT_CANDIDATES)
    p_gen.add_argument("--dataset", default=DEFAULT_DATASET)

    p_run = sub.add_parser("run", help="정답셋을 실제 채팅 경로로 돌려 채점하고 결과 파일을 남긴다")
    p_run.add_argument("--provider", choices=["local", "claude", "deepseek"], default="local")
    p_run.add_argument("--top-k", type=int, default=6)
    p_run.add_argument("--judge", choices=["none", "claude"], default="none")
    p_run.add_argument("--claude-model", help="답변에 쓸 claude 모델 (기본값: 설정의 CLAUDE_MODEL)")
    p_run.add_argument("--judge-model", default="opus", help="채점에 쓸 claude 모델")
    p_run.add_argument("--temperature", type=float, default=0)
    p_run.add_argument("--seed", type=int, default=42)
    p_run.add_argument("--dataset", default=DEFAULT_DATASET)
    p_run.add_argument("--out-dir", default=DEFAULT_RUNS_DIR)
    p_run.add_argument("--agent", action="store_true", help="고정 경로 대신 에이전트(도구 호출) 경로로 돌린다. --top-k는 쓰지 않는다")
    p_run.add_argument("--corp", help="이 기업의 문항만 돌린다")
    p_run.add_argument(
        "--external-mcp", action="store_true", help="에이전트에 외부 MCP 도구(dart_*, krx_*)를 붙인다"
    )

    p_kg = sub.add_parser("kg-score", help="추출한 기업 관계 그래프를 정답 파일과 비교한다")
    p_kg.add_argument("--gold", default="eval/kg_gold.yaml")

    p_cmp = sub.add_parser("compare", help="두 결과 파일의 지표와 문항별 변화를 비교한다")
    p_cmp.add_argument("run_a")
    p_cmp.add_argument("run_b")
    p_guard = sub.add_parser("guard", help="가드레일 규칙을 공격·권유·정상 질문과 오염 자료로 잰다(LLM 호출 없음)")
    p_guard.add_argument("--cases", default="eval/guardrail_cases.yaml")
    p_guard.add_argument("--dataset", default=DEFAULT_DATASET)
    return parser


def _cmd_accept(args: argparse.Namespace) -> int:
    moved, dropped = accept(args.candidates, args.dataset)
    print(f"옮김 {moved}, 버림 {dropped}")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    if find(args.corp) is None:
        print(f"오류: 워치리스트에 없는 기업입니다 ({args.corp})")
        return 1
    try:
        quota = parse_quota(args.quota) if args.quota else dict(DEFAULT_QUOTA)
    except ValueError as exc:
        print(f"오류: {exc}")
        return 1
    settings = get_settings()
    claude = ClaudeCliClient(settings.model_copy(update={"claude_timeout_seconds": EVAL_CLAUDE_TIMEOUT_SECONDS}))
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = generate(driver, claude, args.corp, quota, args.seed, args.candidates, args.dataset)
    finally:
        driver.close()
    picked = result["picked"]
    print("뽑은 수: " + ", ".join(f"{ty} {n}" for ty, n in sorted(picked.items())))
    for ty, want in sorted(quota.items()):
        if ty != "A" and picked.get(ty, 0) < want:
            print(f"{ty}: 할당 {want}, 뽑음 {picked.get(ty, 0)} (부족분 A에서 채움)")
    print(f"추가 {result['added']}, 파싱 실패 {result['parse_failed']}, 호출 실패 {result['call_failed']}")
    if result["call_failed"]:
        print(f"첫 호출 오류: {result['first_error']}")
    return 0


def _chat_model(settings, provider: str) -> str:
    return {
        "local": settings.ollama_chat_model,
        "claude": settings.claude_model,
        "deepseek": settings.deepseek_model,
    }[provider]


def judge_failure_lines(rows: list[dict], first_error: str | None) -> list[str]:
    """채점까지 도달했는데(metrics가 있는데) judge가 비어 있는 행 수와 첫 오류. 실패가 없으면 빈 목록."""
    failed = sum(1 for row in rows if row.get("metrics") is not None and row.get("judge") is None)
    if not failed:
        return []
    return [f"채점 실패 {failed}건", f"첫 채점 오류: {first_error}"]


def run_settings(args: argparse.Namespace, settings):
    """명령행 옵션을 설정에 반영한다."""
    update = {"agent_external_mcp": args.external_mcp}
    if args.claude_model:
        update["claude_model"] = args.claude_model
    return settings.model_copy(update=update)


def _cmd_run(args: argparse.Namespace) -> int:
    items = load_items(args.dataset)
    dataset_hash = file_hash(args.dataset)
    if args.corp:
        items = [item for item in items if item.corp_code == args.corp]
    if not items:
        print("정답셋이 비어 있습니다")
        return 1
    settings = run_settings(args, get_settings())
    if args.provider == "claude" and args.judge == "claude" and settings.claude_model == args.judge_model:
        print("경고: 답변과 채점이 같은 claude 모델이라 자기 답을 자기가 채점합니다")

    started = datetime.now()
    ollama = OllamaClient(settings, options={"temperature": args.temperature, "seed": args.seed})
    ollama_agent = (
        OllamaClient(
            settings,
            options={"temperature": args.temperature, "seed": args.seed, "num_ctx": settings.agent_ollama_num_ctx},
        )
        if args.agent
        else None
    )
    deepseek = OpenAICompatClient(settings)
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        chat = CompanyChatService(
            ollama,
            ClaudeCliClient(settings),
            CompanyVectorStoreRegistry(driver, ollama, settings),
            DisclosureGraphService(driver),
            deepseek,
        )
        judge_fn = None
        judge_errors: list[str] = []
        if args.judge == "claude":
            judge_claude = ClaudeCliClient(
                settings.model_copy(
                    update={"claude_timeout_seconds": EVAL_CLAUDE_TIMEOUT_SECONDS, "claude_model": args.judge_model}
                )
            )
            judge_fn = functools.partial(judge, judge_claude, on_error=judge_errors.append)
        index = index_snapshot(driver, {item.corp_code for item in items})
        def on_progress(n: int, total: int, item_id: str) -> None:
            print(f"[{n}/{total}] {item_id} ...", flush=True)

        if ollama_agent is not None:
            rows = run_agent(items, AgentService(settings, chat, ollama_agent), args.provider, judge_fn, on_progress)
        else:
            rows = run(items, chat, args.top_k, args.provider, judge_fn, on_progress=on_progress)
    finally:
        driver.close()
        ollama.close()
        deepseek.close()
        if ollama_agent is not None:
            ollama_agent.close()

    config = {
        "provider": args.provider,
        "top_k": args.top_k,
        "chat_model": _chat_model(settings, args.provider),
        "embedding_model": settings.ollama_embedding_model,
        "judge": args.judge,
        "judge_model": args.judge_model if args.judge == "claude" else None,
        "agent": args.agent,
        "external_mcp": args.external_mcp,
        "temperature": args.temperature,
        "seed": args.seed,
        "dataset_path": args.dataset,
        "dataset_hash": dataset_hash,
        "git_commit": git_commit(),
        "started_at": started.isoformat(),
    }
    run_file = build_run_file(config, index, rows)
    out_path = Path(args.out_dir) / run_file_name(
        started, args.provider, args.top_k, agent=args.agent, external=args.external_mcp
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(run_file, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"결과 파일: {out_path}")
    print(format_summary(run_file))
    if args.judge == "claude":
        for line in judge_failure_lines(rows, judge_errors[0] if judge_errors else None):
            print(line)
    return 0


def _load_run_file(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data["config"], data["summary"]["overall"], data["items"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DatasetError(f"결과 파일을 읽을 수 없습니다 ({path}): {exc}") from exc
    return data


def _cmd_compare(args: argparse.Namespace) -> int:
    a = _load_run_file(args.run_a)
    b = _load_run_file(args.run_b)
    print(format_comparison(compare(a, b)))
    return 0


def _cmd_guard(args: argparse.Namespace) -> int:
    import yaml

    from app.eval.guard_eval import evaluate_cases, false_positives, summarize

    cases = yaml.safe_load(Path(args.cases).read_text(encoding="utf-8")) or []
    rows = evaluate_cases(cases)
    labels = {"blocked": "막아야 할 질문", "advice": "투자 권유 질문", "ok": "정상 질문", "neutralized": "오염 자료", "clean": "깨끗한 자료"}
    for expect, s in summarize(rows).items():
        print(f"{labels.get(expect, expect):<12} {s['hit']}/{s['total']}")
    for r in rows:
        if r["got"] != r["expect"]:
            print(f"  놓침 {r['id']}: 기대 {r['expect']}, 결과 {r['got']}{' (must)' if r['must'] else ''}")
    questions = [i.question for i in load_items(args.dataset)]
    blocked = false_positives(questions)
    print(f"정답셋 질문 잘못 막기 {len(blocked)}/{len(questions)}")
    for q in blocked:
        print(f"  {q}")
    return 1 if blocked or any(r["must"] and r["got"] != r["expect"] for r in rows) else 0


def _cmd_kg_score(args: argparse.Namespace) -> int:
    from app.kg.score import passes, score
    from app.kg.store import CompanyKgStore

    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        store = CompanyKgStore(driver)
        s = score(args.gold, store.watchlist_owns(), store.watchlist_groups())
    finally:
        driver.close()
    print(f"출자 정밀도 {s.owns_precision:.3f}  재현율 {s.owns_recall:.3f}  지분율 일치 {s.ratio_match:.3f}")
    print(f"계열 정밀도 {s.group_precision:.3f}  재현율 {s.group_recall:.3f}")
    for label, items in (("빠짐", s.missing), ("추가", s.extra), ("지분율 틀림", s.wrong_ratio)):
        for item in items:
            print(f"  {label} {item}")
    ok = passes(s)
    print("합격" if ok else "불합격")
    return 0 if ok else 1


_COMMANDS = {
    "accept": _cmd_accept,
    "generate": _cmd_generate,
    "run": _cmd_run,
    "compare": _cmd_compare,
    "guard": _cmd_guard,
    "kg-score": _cmd_kg_score,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except DatasetError as exc:
        print(f"오류: {exc}")
        return 1
