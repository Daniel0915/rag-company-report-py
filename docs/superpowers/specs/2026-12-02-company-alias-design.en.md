# Company Alias Normalization (Reversal Curse Prevention) Design

[한국어 버전](2026-12-02-company-alias-design.md)

Date: 2026-12-02 · Size: small change

## Intent

Users should get the same answer when they refer to a company by an alias such as "삼전", "하닉", or "현차" as when they use its official name.
Right now no code resolves company names in a question. Even if the LLM learned "삼성전자 = 삼전", there is no guarantee it will reliably
recall the "삼전 → 삼성전자" direction (the reversal curse). Local Ollama models are especially weak here, and even when the model gets it right,
putting `name:'삼전'` into Cypher returns 0 results. So alias resolution is done with a fixed dictionary in code, not with model memory.

## Goals

- Replace aliases with official names at the question's entry point. The rewritten question goes in the same form into query rewriting, vector search, Text2Cypher, answer generation,
  and agent input.
- On the agent path, attach a note with the corp_code of any **other** watchlist company mentioned in the question to the system prompt,
  so the agent can pass that company's code to tools.

## Non-goals

- Removing the company selection box, or automatically determining the target company from the question (the user excluded this from the current scope).
- Expanding search terms in the reverse direction (official name → alias). Filings and the graph use official names, so only the question needs to match.
- Looking up other companies through external MCP tools (opendart, KRX). These tools are bound to the current company via `external_scope`, and stay that way.
- Guessing aliases with an LLM. That is exactly the problem we are trying to prevent.

## Anti-goals (failures even if it works)

- An ambiguous alias ("삼성", "현대", "LG") being replaced with a single company.
- Part of another word being replaced (e.g., "하이닉스" inside "SK하이닉스" being replaced again, producing "SKSK하이닉스").

## Approach

Three options considered:

| Approach | Description | Verdict |
|---|---|---|
| A. Replace + agent code note | Rewrite the question text to official names, and attach a corp_code note for other companies for the agent | **Adopted** |
| B. Replace only | Smallest | For questions about other companies, the agent doesn't know the corp_code and can't use tools |
| C. Keep original + note only | Preserves the user's sentence | Vector search still embeds "삼전", so the effect is weak |

## Design

### Alias dictionary (builder's call: new module `app/company_alias.py`)

`WATCHLIST_ALIASES` in `app/kg/names.py` serves a different purpose: official notation in report tables. Market aliases go in a new module
as corp_code → list of aliases. Match candidates are all of the official names + `WATCHLIST_ALIASES` + market aliases.
Of these, **only market aliases are replaced with official names**; official names and filing-style notations ("삼성생명보험", "KB금융지주", "에스케이하이닉스",
"네이버") are left as-is in the original text and only counted as mentions. Filings contain those notations verbatim, so shortening them could hurt search
(a rule changed during implementation after running against the answer set).

Draft (reviewed and extended by the user):

| Company | Aliases |
|---|---|
| 삼성전자 | 삼전 |
| SK하이닉스 | 하이닉스, 하닉, 에스케이하이닉스 |
| 현대자동차 | 현대차, 현차 |
| LG에너지솔루션 | LG엔솔, 엔솔, 엘지에너지솔루션 |
| 삼성바이오로직스 | 삼바, 삼성바이오 |
| 한화에어로스페이스 | 한화에어로 |
| 두산에너빌리티 | 두산에너 |
| 신한지주 | 신한금융, 신한금융지주 |
| KB금융 | KB금융지주, 케이비금융지주 |
| HD현대중공업 | 현대중공업 |
| 현대모비스 | 모비스 |
| 하나금융지주 | 하나금융 |
| 기아 | 기아차, 기아자동차 |
| 삼성전기 | 삼전기 |
| LG전자 | 엘지전자 |
| NAVER | 네이버 |
| 엘에스일렉트릭 | LS일렉트릭, LS ELECTRIC |
| F&F | 에프앤에프 |

When the module is loaded, raise an exception if a single alias maps to two companies (blocks ambiguous aliases).

### Matching rules

- Combine all official names and aliases into a single regex alternation and match **longest first**. Since official names are also candidates,
  "SK하이닉스" is captured as a whole and replaced with itself, and the "하이닉스" inside it is not captured separately.
- Leading boundary: the character immediately before must not be Hangul, a Latin letter, or a digit.
- Trailing boundary: what follows must be end of sentence, a character that is not Hangul, a Latin letter, or a digit, or one of a predefined set of particles (not followed by further Hangul).
  "삼전이" and "삼전의 매출" are replaced, while other company names that begin with an alias, such as "현대차증권", "삼성바이오에피스", "하나금융투자", and "네이버파이낸셜",
  are not. Run-together words like "삼전실적" fail on the side of not being replaced
  (safer than a wrong replacement). This rule was changed during planning after seeing "현대차증권" in the answer set.
- Latin letters are matched case-insensitively.
- Result: `resolve(text) -> (rewritten sentence, list of mentioned WatchedCompany (in order of appearance, no duplicates))`.

### Application points

- `CompanyChatService.chat`, `AgentService.chat`: normalize `question` right after the input guardrail.
  Also normalize the `rewrite_query` result once more (aliases may remain in the conversation history).
  Pass the normalized question as the output guardrail's `question`.
- `AgentService.run`: if any mentioned company is not the current company, append the line
  "질문에 언급된 다른 기업: 삼성전자(corp_code=00126380)" ("Other companies mentioned in the question: …") to the end of the system prompt. The Claude CLI path uses the same prompt.
  The note is attached only to the prompt, not to the search sentence.
- The user question shown on screen and the stored conversation history are left unchanged.

### Verification

- Unit tests: aliases with particles attached, substrings inside official names, Latin case, leading boundary (after other Hangul), ambiguous alias exception,
  and that the other-company note goes into the prompt while the current company is excluded.
- Add a change row to `docs/rag-quality-history.md`.

## Left to the builder

- Internal module structure, function names, test placement.
- Aliases beyond the draft are added after user confirmation.
