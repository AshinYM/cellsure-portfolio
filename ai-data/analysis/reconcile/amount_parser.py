"""호환용 재노출(re-export) 모듈.

본체는 최상위 공용 모듈 `amount_parser.py`로 승격되었다(`AGENTS.md` 4장 3번).
신규 호출부(F5 `masking.py`, `4.6.6` `qna/verifier.py` 등)는 `from amount_parser import ...`를 직접 사용한다.
"""
from amount_parser import (
    ExtractedAmount,
    ExtractedPercent,
    extract_amounts,
    extract_percent_mentions,
)

__all__ = [
    "ExtractedAmount",
    "ExtractedPercent",
    "extract_amounts",
    "extract_percent_mentions",
]
