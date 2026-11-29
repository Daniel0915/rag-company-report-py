"""도구 호출 기록(JSON Lines). 한 줄에 호출 하나."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ToolCallRecord:
    seq: int
    name: str
    arguments: dict
    ok: bool
    result_text: str
    sources: list[dict]


def append_record(path: str | Path, record: ToolCallRecord) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")


def append_start(path: str | Path, seq: int, name: str, arguments: dict) -> None:
    """도구 실행 직전의 한 줄. 흐름 패널이 Claude 경로에서 "실행 중"을 보여 주는 데만 쓴다."""
    line = {"phase": "start", "seq": seq, "name": name, "arguments": arguments}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def read_records(path: str | Path) -> list[ToolCallRecord]:
    """끝난 호출만 기록으로 센다(시작 줄은 건너뛴다)."""
    p = Path(path)
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    return [ToolCallRecord(**line) for line in lines if line.get("phase") != "start"]


class TraceFollower:
    """다른 프로세스가 쓰는 트레이스 파일을 따라 읽는다. 줄바꿈으로 끝난 줄만 돌려준다."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._offset = 0

    def poll(self) -> list[dict]:
        if not self._path.exists():
            return []
        with open(self._path, "rb") as f:
            f.seek(self._offset)
            chunk = f.read()
        end = chunk.rfind(b"\n")
        if end < 0:
            return []
        self._offset += end + 1
        return [json.loads(line) for line in chunk[: end + 1].decode("utf-8").splitlines() if line.strip()]
