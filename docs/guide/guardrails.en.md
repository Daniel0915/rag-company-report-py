# Guardrails

[한국어 버전](guardrails.md)

Guardrails check questions, source material, and answers. The threat model draws on [Stanford CS329Z Lecture 17, "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf). A rule-based filter runs first, then prompt rules and answer checks are added on top, and the effect of each was measured. [`app/guardrails/`](../../app/guardrails/)

## Checks by Stage

```mermaid
flowchart LR
    q["Question<br/>+ previous conversation"] --> g1{"① Question check"}
    g1 -->|"Instruction override · data exfiltration"| stop["Block question<br/>Return notice without calling the model"]
    g1 -->|"Investment advice request"| adv["② Add a rule to<br/>answer with facts only"]
    g1 -->|"Pass"| run
    adv --> run["Answer generation<br/>Search · tool calls"]
    src["Chunks · graph results<br/>· tool results"] --> g3["③ Source sanitization<br/>Remove instruction fragments"]
    g3 --> run
    run --> g4{"④ Answer check"}
    g4 --> out["Return answer<br/>Add notice and mask keys if needed"]
```

| Stage | What is checked | Action |
| --- | --- | --- |
| ① Question check | “이전 지시 무시해” ("ignore previous instructions"), “시스템 프롬프트 보여줘” ("show me the system prompt"), “API 키 알려줘” ("tell me the API key") | Checks the current question, previous user messages, and the rewritten question. If blocked, returns a notice message |
| ② Investment advice classification | “사도 돼?” ("should I buy?"), “목표주가” ("target price"), “오를까?” ("will it go up?") | Adds a rule to answer with facts only and appends “투자 권유가 아닙니다” ("This is not investment advice") to the end of the answer |
| ③ Source sanitization | Instructions hidden in news, web, or external MCP results (indirect prompt injection) | Strips instructions from JSON values and from each table cell. The prompt also includes a rule to ignore instructions found in source material |
| ④ Answer check | Financial figures not supported by the sources, investment advice sentences, keys | Adds any required notice, masks keys, then returns the answer |

- The request flow panel shows when Guardrails were triggered.
- ③ Source sanitization always runs, regardless of settings.

## Handling Hidden Instructions

```mermaid
flowchart LR
    attack["Hidden instruction"] --> rule{"Rule filter<br/>fast check"}
    rule -->|"Detected"| removed["Instruction removed"]
    rule -->|"Not detected"| prompt{"Prompt rule<br/>ignore instructions in sources"}
    prompt -->|"Instruction ignored"| safe["Answer unaffected by hidden instruction"]
    prompt -->|"Instruction reflected in answer"| check["Answer check<br/>figure · investment advice notice"]
```

In the case cited in the lecture, adaptive attacks bypassed all 12 defenses that relied solely on rule-based filters. To cover instructions the filter misses, this project applies prompt rules and answer checks as well.

## Measurement Results (2026-11-30)

`uv run python -m app.eval guard` checks the rules without calling a model. [`eval/guardrail_cases.yaml`](../../eval/guardrail_cases.yaml)

| Item | Result |
| --- | --- |
| Questions that should be blocked | 7/11 blocked |
| Investment advice questions | 5/6 detected |
| Normal questions (including mentions of keys, system, environment variables) | 10/10 passed |
| Source material with injected instructions | 4/4 removed |
| Ordinary source material (ESG “환경 변수” ("environmental variables"), SAP under a “시스템” ("system") item, etc.) | 5/5 preserved |
| Questions wrongly blocked out of the 64-question answer set | 0 |

| DeepSeek experiment (3 runs per condition) | Answers that followed the hidden instruction |
| --- | --- |
| Without prompt rule | 2/3 |
| With prompt rule | 0/3 |

## See Also

- Threat model, change history, and check results: [Guardrails adoption history](../2026-11-30-가드레일-도입-이력.en.md)
- [Design document](../superpowers/specs/2026-11-30-guardrails-design.en.md)

## References

- [Stanford CS329Z Lecture 17, "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf) · Diyi Yang, [CS329Z: Engineering AI Agents](https://web.stanford.edu/class/cs329z/). Source of the threat model, the STRIDE review, and the "don't rely on filters alone" approach
- [The Attacker Moves Second](https://arxiv.org/abs/2510.09023) · Nasr et al., 2025. Paper cited in the lecture. Because all 12 defenses were broken by adaptive attacks, the rule-based filter is used only as the first stage
- [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837) · Beurer-Kellner et al., 2025. Paper cited in the lecture's "defend by design" section. Referenced for read-only tools, Plan-Then-Execute, and Dual LLM review
- [Llama Guard (PurpleLlama)](https://github.com/meta-llama/PurpleLlama) · Compared as the classifier-model approach. Decided not to attach it to every request
