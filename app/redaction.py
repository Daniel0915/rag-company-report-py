"""비밀값 가리기. 의존성이 없어야 어디서든(흐름 이벤트, 가드레일, 수집 알림) 순환 없이 쓸 수 있다."""
from __future__ import annotations

import re
from typing import Iterable

_DART_KEY = re.compile(r"crtfc_key=[^&\s\"']+")


def redact(text: str) -> str:
    """DART API 키(`crtfc_key=...`)를 `***`로 가린다. 로그와 알림에 키가 남지 않게 한다."""
    return _DART_KEY.sub("crtfc_key=***", text)


def redact_all(text: str, secrets: Iterable[str]) -> str:
    """crtfc_key 패턴과 주어진 비밀값 문자열을 모두 가린다."""
    text = redact(text)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text
