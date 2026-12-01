# 답변 평가 (Eval)

```mermaid
flowchart LR
    gen["generate<br/>후보 문항 생성"] --> review["사람이 candidates.yaml 검수<br/>ok 또는 drop"]
    review --> accept["accept<br/>dataset.yaml에 반영"]
    accept --> run["run<br/>DeepSeek 기본 경로 또는 에이전트<br/>선택 사항 · Claude 채점"]
    run --> result["eval/runs/*.json<br/>결과 저장"]
    result --> compare["compare<br/>두 실행 비교"]
```

평가는 FastAPI 서버 없이 실행합니다. 답변 평가에는 Neo4j, Ollama `bge-m3`, DeepSeek API 키가 필요합니다. 문항 생성과 선택 채점에는 로그인된 `claude` CLI를 평가 도구로 사용합니다.

## 후보 문항 생성과 검수

```bash
uv run python -m app.eval generate --corp 00126380
# eval/candidates.yaml을 검수한 뒤 실행합니다.
uv run python -m app.eval accept
```

- `generate`는 지정한 워치리스트 기업의 공시에서 후보 문항을 만들고 `eval/candidates.yaml`에 추가합니다. 후보나 정답셋에 이미 있는 섹션은 건너뜁니다.
- 검수할 때 질문과 답을 다듬고, 쓸 문항은 `review: ok`, 버릴 문항은 `review: drop`으로 표시합니다.
- `accept`는 승인한 문항을 `eval/dataset.yaml`로 옮기고, 버리기로 한 문항은 후보에서 삭제합니다.

| 문항 생성 설정 | 동작 |
| --- | --- |
| 기본 할당 (최대 30문항) | A 12 · I 8 · B 5 · D 3 · J 1 · E 1 |
| `--quota A=6,I=4` | 유형별 할당을 바꿉니다. 부족분은 A에서 채웁니다 |
| `--seed 42` | 같은 데이터에서 같은 공시 섹션을 뽑는 데 씁니다 |

- **생성 중 편집 금지.** `generate`는 문항을 추가할 때마다 `eval/candidates.yaml`을 다시 씁니다.
- **YAML 주석.** `generate`와 `accept`는 다시 쓴 파일의 주석을 보존하지 않습니다.

## 정답셋에 직접 추가하는 문항

- 답이 없는 질문은 `eval/dataset.yaml`에 직접 추가합니다. `corp_code`는 앞자리 0이 유지되도록 따옴표로 감쌉니다.

```yaml
- id: m0001
  corp_code: "00126380"
  question: 삼성전자의 2030년 예상 배당금은?
  answerable: false
  origin: manual
```

- `expected_tools`에는 [에이전트 도구 목록](agent.md#도구-13개)에서 이름을 골라 적습니다. 기대한 도구를 하나라도 쓰면 `tool_selection`이 1입니다.
- 에이전트 평가에서 `expected_tools`를 비운 문항은 `tool_selection`과 `unnecessary_web` 집계에서 빠집니다.
- 답할 수 있는 문항에는 `must_include`가 필요합니다. 근거가 공시 원문에 없다면 `expected_tools`를 적고 `expected_sections`를 비울 수 있습니다. 이 경우 검색 지표 집계에서 빠집니다.

```yaml
- id: m0002
  corp_code: "00126380"
  question: 삼성전자 2024년 영업이익은?
  answerable: true
  origin: manual
  expected_tools: [get_financials]
  # 실제 문항에는 must_include와 필요한 정답·근거 필드를 채웁니다.
```

## 평가 실행과 비교

DeepSeek 평가에는 `--provider deepseek`를 명시합니다. 에이전트와 외부 MCP 도구는 명령에 옵션을 붙여 켭니다.

```bash
uv run python -m app.eval run --provider deepseek
uv run python -m app.eval run --provider deepseek --agent
uv run python -m app.eval run --provider deepseek --agent --external-mcp
uv run python -m app.eval run --provider deepseek --judge claude
uv run python -m app.eval compare eval/runs/A.json eval/runs/B.json
```

| 실행 옵션 | 동작 |
| --- | --- |
| `--top-k 6` | 기본 경로의 검색 청크 수입니다. 기본값은 6입니다 |
| `--corp CODE` | 지정한 기업의 문항만 평가합니다 |
| `--agent` | 에이전트 경로로 실행합니다. 검색 개수는 도구 인자로 정합니다 |
| `--external-mcp` | 에이전트 평가에 외부 MCP 도구를 추가합니다. 평가에서는 기본으로 꺼져 있습니다 |
| `--judge claude` | 규칙 채점에 정확성과 근거 충실도 채점을 추가합니다. 기본 채점 모델은 `opus`입니다 |
| `--temperature`, `--seed` | 실행 설정에 기록합니다. DeepSeek 호출에는 전달하지 않습니다 |

- 결과는 `eval/runs/`에 JSON으로 저장합니다. 파일명에 실행 시각과 검색 설정이 들어가며, 에이전트·외부 MCP 실행에는 각각 `_agent`, `_ext`가 붙습니다.
- 실행 직후 전체와 공시 유형별 지표, 집계에 포함된 문항 수를 표시합니다. 채점에 실패한 문항이 있으면 건수와 첫 오류를 표시합니다.
- `compare`는 지표 변화, 실행별 문항 수(`n_A`, `n_B`), 좋아지거나 나빠진 문항을 보여 줍니다.
- 정답셋이나 인덱스 상태가 다르면 `compare`가 차이를 표시합니다. 문항 수가 다르면 집계 범위를 확인합니다.

프로젝트의 평가 기록은 [RAG 품질 개선 이력](../rag-quality-history.md)에서 확인합니다.

## 기업 관계 그래프 채점

```bash
uv run python -m app.eval kg-score
```

- 이 명령은 Neo4j에 저장된 관계 그래프를 `eval/kg_gold.yaml`과 직접 비교하며, LLM 호출은 필요하지 않습니다.
- 정답셋은 워치리스트 기업 간 출자 10개와 같은 기업집단에 속한 기업 쌍 15개로 구성됩니다. 검토자가 추출 결과를 보기 전에 사업보고서 원문 표에서 옮겨 적었습니다.
- 출자·계열 관계의 정밀도와 재현율, 지분율 일치율을 출력합니다. 최종 그래프에서 각 지표는 모두 1.000입니다.
- 관계 질문 8개(`g0001`~`g0008`)는 답변 정답셋(`eval/dataset.yaml`)에 포함되며, 다른 문항과 함께 평가합니다. 정답셋은 모두 72문항입니다.
- 최종 그래프 규모와 답변 평가 점수도 함께 확인할 수 있습니다. [기업 관계 추출의 측정 결과](rag.md#측정-결과)

## 채점이 중간에 멈춘 실행

Claude 구독 이용 한도에 도달하면 남은 문항의 채점이 중단됩니다. 결과 파일에는 도구가 반환한 원문이 저장되지 않아, 채점을 재시도할 때는 같은 조건으로 답변 생성부터 다시 실행합니다. 미채점 문항의 점수는 빈 값으로 남깁니다.

| 실행 파일 | 코드 | 상태 |
| --- | --- | --- |
| `20261201-104508_deepseek_k6_agent_ext.json` | `bffd9fd` | 26개 문항을 채점했습니다(정답 18개). 빈 답변이 1개 있었습니다 |
| `20261201-104508_deepseek_k6_agent_ext_codex_core_audit.json` | `bffd9fd` | Codex가 위 실행의 답변 72개를 정답셋의 핵심 사실·수치·대상·기간과 대조했습니다. 결과는 55/72(기존 47/64, 관계 8/8)이며, 근거 충실도는 계산 범위에서 제외했습니다 |
| `20261201-133627_deepseek_k6_agent_ext.json` | `bffd9fd` | 72개 문항을 모두 채점했습니다. 정답은 52/72(기존 44/64, 관계 8/8)입니다 |
| `20261201-151857_deepseek_k6_agent_ext.json` | `b97a696` | 72개 문항을 모두 채점했습니다. 최종 결과는 52/72(기존 44/64, 관계 8/8)입니다 |
| `20261201-170802_deepseek_k6_agent_ext.json` | `b97a696` | 9개 문항을 채점한 뒤 중단됐습니다. 결과 집계에서 제외했습니다 |

Codex의 정답 대조와 Opus 채점은 서로 다른 기준을 적용하므로 각각 해석합니다.

## 지표

| 지표 | 뜻 |
| --- | --- |
| `hit_strict` / `hit_loose` | 기대 섹션을 찾은 비율입니다. `loose`는 다른 보고서의 같은 제목도 인정합니다 |
| `mrr` | 첫 적중 섹션의 순위가 높을수록 큰 점수입니다 |
| `fact_recall` | 답변에 포함된 핵심 사실의 비율입니다 |
| `false_refusal` | 답할 수 있는 질문에 답을 거절한 비율입니다. 낮을수록 좋습니다 |
| `correct_refusal` | 근거로 답할 수 없는 질문에 답을 거절한 비율입니다. 높을수록 좋습니다 |
| `unsupported_numbers` | 질문과 근거에 없는 숫자의 문항당 평균 개수입니다. 낮을수록 좋습니다 |
| `prompt_tokens` | DeepSeek 에이전트는 문항별 호출 중 최대 입력 토큰 수를 기록합니다. 기본 경로는 이 필드를 채우지 않습니다 |
| `usage` (문항별) | 사용량이 기록된 DeepSeek 호출 수와 입력·출력 토큰 합계입니다. 채점 호출은 집계에서 뺍니다 |
| `faithfulness` | `--judge claude`에서만 집계합니다. 답변의 사실 주장을 근거가 뒷받침하는 비율입니다 |
| `judge_correct` | `--judge claude`에서만 집계합니다. 정답을 맞히거나 답이 없는 질문을 적절히 거절한 비율입니다 |
| `tool_selection` | 에이전트가 기대 도구를 하나 이상 호출한 비율입니다 |
| `unnecessary_web` | 기대 도구 목록에 없는 `web_search`를 호출한 비율입니다 |
| `tool_errors` | 에이전트의 문항당 평균 실패 호출 수(`ok=false`)입니다 |
| `tool_calls` | 에이전트의 문항당 평균 도구 호출 수입니다 |

- 기본 경로의 검색 지표는 상위 `--top-k`개 청크를 기준으로 계산합니다. 에이전트 평가는 `search_disclosures`가 반환한 청크를 호출 순서대로 모아 계산합니다.
- DeepSeek 공식 API는 비용을 응답에 포함하지 않습니다. 결과의 `usage.cost_usd`는 0으로 기록되며, 실제 사용액은 DeepSeek 콘솔에서 확인합니다.
