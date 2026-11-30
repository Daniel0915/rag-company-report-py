"""비밀값 가리기. 의존성이 없어야 어디서든(흐름 이벤트, 가드레일, 수집 알림) 순환 없이 쓸 수 있다."""
from __future__ import annotations

import re
from typing import Iterable

_DART_KEY = re.compile(r"crtfc_key=[^&\s\"']+")


def redact(text: str) -> str:
    """DART API 키(`crtfc_key=...`)를 `***`로 가린다. 로그와 알림에 키가 남지 않게 한다."""
    return _DART_KEY.sub("crtfc_key=***", text)


MIN_SECRET_LEN = 8  # 짧은 값(예: 짧은 아이디)을 그대로 바꾸면 평범한 글자까지 망가진다


def redact_all(text: str, secrets: Iterable[str], min_len: int = MIN_SECRET_LEN) -> str:
    """crtfc_key 패턴과 주어진 비밀값 문자열을 가린다. min_len보다 짧은 값은 바꾸지 않는다.
    답변처럼 사람이 읽는 글에는 기본값(8자)을, 화면 진단용 흐름 세부처럼 안전이 우선인 곳에는 1을 쓴다."""
    text = redact(text)
    for secret in secrets:
        if secret and len(secret) >= min_len:
            text = text.replace(secret, "***")
    return text
