# 답변 평가 (Eval)

README에서 옮겨 온 평가 안내입니다. 정답셋, 실행·비교 명령, 지표의 뜻을 다룹니다.

## 답변 평가

정답셋으로 검색과 답변의 품질을 재고, 설정이나 프롬프트를 바꾼 전후를 비교합니다.
`python -m app.eval` CLI를 쓰며 FastAPI 서버는 필요 없습니다.
[RAG 품질 개선 이력](../rag-quality-history.md)에서 변경 시각과 평가 결과를 확인할 수 있습니다.

**필요 조건**: Neo4j와 Ollama가 켜져 있어야 하고, 문항 생성과 `--judge claude`에는
로그인된 `claude` CLI가 필요합니다. API 키는 쓰지 않습니다.

```bash
source .venv/bin/activate

# 1. 후보 문항 생성 (기본 30문항). 결과는 eval/candidates.yaml에 추가됩니다.
python -m app.eval generate --corp 00126380

# 2. VS Code에서 eval/candidates.yaml을 검수합니다.
#    문항을 고치고, 쓸 문항은 review: ok, 버릴 문항은 review: drop으로 바꿉니다.

# 3. 검수한 문항을 정답셋(eval/dataset.yaml)으로 옮깁니다. drop은 버립니다.
python -m app.eval accept

# 4. 평가 실행 (provider: local | deepseek | claude)
python -m app.eval run --provider local --top-k 6
python -m app.eval run --provider deepseek --judge claude   # 채점은 claude CLI(기본 opus)
python -m app.eval run --provider claude --claude-model haiku --judge claude

# 5. 두 실행 비교
python -m app.eval compare eval/runs/A.json eval/runs/B.json
```

**문항 생성**: 유형별 기본 할당은 정기공시 A 12, 거래소공시 I 8, 주요사항 B 5, 지분공시 D 3,
기타 J 1·E 1입니다. `--quota A=6,I=4`처럼 쓰면 지정한 유형만 그 개수로 뽑습니다.
`--seed`로 무작위 선택을 재현할 수 있습니다. 워치리스트에 있는 기업만 지정할 수 있고,
이미 정답셋이나 후보에 있는 섹션은 피해서 뽑습니다.

**답이 없는 질문**은 자동으로 만들 수 없어 `eval/dataset.yaml`에 직접 씁니다. 5~10개를
권장합니다. `corp_code`는 반드시 따옴표로 감쌉니다. 따옴표가 없으면 숫자로 읽혀
앞의 0이 사라지므로 거부됩니다.

```yaml
- id: m0001
  corp_code: "00126380"
  question: 삼성전자의 2030년 예상 배당금은?
  answerable: false
  origin: manual
```

**기대 도구(`expected_tools`)**는 에이전트 평가용 선택 필드입니다. 문항을 풀 때 쓰면 맞는
도구 이름을 목록으로 적으며, 이 중 하나라도 쓰면 `tool_selection`이 1이 됩니다. 비워 두면 그
문항은 `tool_selection`, `unnecessary_web` 집계에서 빠지고, 고정 경로 평가에서는 쓰지 않습니다.
도구 이름은 아래 에이전트 모드의 도구 6개와 외부 MCP 도구 목록에서 골라야 하며, 다른 이름이면
정답셋을 읽을 때 거부됩니다. 근거가 공시 원문에 없는 문항(주가, DART가 계산한 재무지표 등)은
`expected_tools`를 적으면 `expected_sections`를 비울 수 있고, 이런 문항은 검색 지표(`hit_*`, `mrr`)에서 빠집니다.

```yaml
- id: m0002
  corp_code: "00126380"
  question: 삼성전자 2024년 영업이익은?
  answerable: true
  expected_tools: [get_financials]
  # expected_answer, must_include, expected_sections 등은 기존과 같습니다
```

**실행 옵션**: `--provider`는 `local`(기본), `claude`입니다. `--corp CODE`는 그 기업의
문항만 돌립니다. Ollama는 결과가 흔들리지 않도록 기본으로 temperature 0, seed 42로 호출하며
`--temperature`, `--seed`로 바꿀 수 있습니다. 쓴 값은 결과 파일에 남고, 채팅 API의 호출에는
영향이 없습니다. Claude는 seed를 고정할 수 없어 비교 결과가 조금 흔들립니다.
`--judge claude`는 Claude가 답변의 근거 충실도와 정확성을 추가로 채점하는 옵션입니다(기본은
규칙 채점만). 답변 provider도 `claude`이면 자기 답을 자기가 채점한다는 경고가 나옵니다.

**결과**: `eval/runs/<시각>_<provider>_k<topK>.json`에 저장되며 git에 올라가지 않습니다.
터미널 요약표에는 지표별 값과 대상 문항 수가 전체와 공시 유형별로 나옵니다.
`compare`는 지표 변화와 좋아지거나 나빠진 문항을 보여 주고, 두 실행의 정답셋이나 인덱스
상태가 다르면 경고합니다. 지표표에는 실행별 분모(`n_A`, `n_B`)와, 값이 달라진 지표의
좋아짐/나빠짐 표시가 붙습니다(`false_refusal`, `unsupported_numbers`는 낮을수록 좋고,
`prompt_tokens`는 컨텍스트를 일부러 늘렸을 수 있어 표시하지 않습니다). 분모가 다르면 같은
문항에 대한 비교가 아닐 수 있으니 확인하세요. `--judge claude`로 채점이 실패한 문항이 있으면
실행 끝에 `채점 실패 N건`과 첫 오류가 출력됩니다.

`generate`는 문항을 하나 만들 때마다 `eval/candidates.yaml`을 다시 쓰므로, 실행 중에는
VS Code로 그 파일을 편집하지 마세요. `accept`와 `generate`는 파일을 새로 쓰기 때문에
YAML 주석은 보존되지 않습니다.

| 지표 | 뜻 |
|---|---|
| `hit_strict` / `hit_loose` | 상위 k개(`--top-k`) 검색 결과에 기대한 공시 섹션이 있는 비율(hit@k). loose는 같은 제목의 다른 보고서 섹션도 인정 |
| `mrr` | 기대한 섹션이 검색 결과 앞쪽에 나올수록 높은 점수 |
| `fact_recall` | 핵심 사실(숫자 등)이 답변에 들어 있는 비율 |
| `false_refusal` | 답이 있는데 "모른다"고 한 비율. 낮을수록 좋음 |
| `correct_refusal` | 답이 없는 질문에 "모른다"고 한 비율. 높을수록 좋음 |
| `unsupported_numbers` | 문항당 평균. 답변 속 숫자 중 모델이 본 근거(본문과 출처 머리말)와 질문에 없는 숫자의 수(지어낸 숫자 신호). 낮을수록 좋음 |
| `prompt_tokens` | 문항당 평균. Ollama가 실제로 읽은 입력 토큰 수(local만) |
| `usage`(문항별) | 답을 만드는 동안 쓴 외부 LLM(claude, deepseek)의 호출 수, 입력/출력 토큰, 비용(USD). 채점 호출은 뺀다. claude CLI 비용은 API 단가로 계산한 참고값이다 |
| `faithfulness` | `--judge claude`일 때. 답변의 사실 주장 중 근거로 뒷받침되는 비율(0~1) |
| `judge_correct` | `--judge claude`일 때. 답변이 기대 답과 일치하는(답 없는 질문은 적절히 거절한) 문항의 비율 |
| `tool_selection` | 에이전트 평가에서 `expected_tools`가 있는 문항 중, 기대한 도구를 하나라도 쓴 비율. 높을수록 좋음 |
| `unnecessary_web` | 에이전트 평가에서 `expected_tools`가 있는 문항 중, `web_search`가 기대 목록에 없는데 쓴 비율. 낮을수록 좋음 |
| `tool_errors` | 에이전트 평가에서 문항당 평균 실패한 도구 호출 수(`ok=false`). 낮을수록 좋음 |
| `tool_calls` | 에이전트 평가에서 문항당 평균 도구 호출 수. 좋고 나쁨의 방향은 매기지 않음 |
