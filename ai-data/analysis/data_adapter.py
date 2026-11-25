"""데이터 어댑터 (담당 A): 로컬 합성 JSON을 계약 모델로 읽는다.

추후 BE API로 바꿀 때는 같은 메서드(`monthly_pnl`, `explanations`)를 가진 다른 클래스로 교체한다.
LLM·네트워크를 쓰지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from contracts import ExplanationDoc, MonthlyPnl

DEFAULT_DIR = Path(__file__).resolve().parent / "mock_data"

M = TypeVar("M", bound=BaseModel)


class DataSourceError(RuntimeError):
    """읽기·형식 오류. 파일 이름과 (가능하면) 행 번호를 메시지에 담는다."""


class LocalJsonSource:
    def __init__(self, directory: str | Path | None = None) -> None:
        self.directory = Path(directory) if directory is not None else DEFAULT_DIR

    def monthly_pnl(self) -> list[MonthlyPnl]:
        return self._load("monthly_pnl.json", MonthlyPnl)

    def explanations(self) -> list[ExplanationDoc]:
        return self._load("explanations.json", ExplanationDoc)

    def _load(self, filename: str, model: type[M]) -> list[M]:
        path = self.directory / filename
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise DataSourceError(f"{filename}: 파일을 찾을 수 없습니다 ({path})") from exc
        except json.JSONDecodeError as exc:
            raise DataSourceError(f"{filename}: JSON 형식이 아닙니다 ({exc})") from exc
        if not isinstance(raw, list):
            raise DataSourceError(f"{filename}: 최상위 값은 목록이어야 합니다")
        return [self._validate(filename, i, item, model) for i, item in enumerate(raw)]

    @staticmethod
    def _validate(filename: str, index: int, item: object, model: type[M]) -> M:
        try:
            return model.model_validate(item)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first["loc"]) or "행 전체"
            raise DataSourceError(f"{filename}[{index}]: {where} — {first['msg']}") from exc
