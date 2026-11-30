"""4.6.6(CELL-191) QnA 정성 근거 문장 분리 및 `[AMT_nn]` 마스킹 엔진 (`qna/evidence_masking.py`, 담당 A).

핵심 규칙:
- `reconcile`·`audit`·`openai`·`llm_client`를 import하지 않는다.
- 모든 마스킹 문장은 `orchestrator._is_safely_masked` (`_has_unbound_numeral(..., _MASKED_TOKEN_RE) == False`)
  통과를 보장한다.
- 천 단위 쉼표 수량(`1,200개`, `1,200건` 등)은 깨진 치환(`[AMT_01],200개`)을 방지하고
  `orchestrator._MASKED_TOKEN_RE` 호환을 보장하기 위해 단일 `[AMT_nn]` 스팬으로 마스킹한다.
"""
from __future__ import annotations

from collections.abc import Sequence
import re

from amount_parser import extract_amounts, extract_percent_mentions
from qna.orchestrator import _MASKED_TOKEN_RE
from qna.verifier import METRIC_NUMERAL_RE, NON_METRIC_PATTERNS, _has_unbound_numeral
from report_r_builder import RAW_NUMBER, SAFE_NON_NUMERIC_WORDS

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[가-힣A-Za-z)\]}][.!?])\s+")
_COMMA_QUANTITY_RE = re.compile(
    r"(?<![A-Za-z0-9])\d{1,3}(?:,\d{3})+(?:"
    r"(?:건|명|개월|곳)(?:당|씩|간|째|이|은|을|의|에|도|만|과|으로)?"
    r"|(?:회|차|개)(?:당|씩|간|째|가|는|를|의|에|도|만|와|로)?"
    r")(?![가-힣])"
)
_BARE_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])[-+−△▲]?\d+(?:,\d{3})*(?:\.\d+)?"
    r"(?:\s*[~∼〜]\s*\d+(?:,\d{3})*(?:\.\d+)?)?"
)
_AMT_PLACEHOLDER_RE = re.compile(r"\[AMT_\d+\]")
_SIGN_CHARS = frozenset({"+", "-", "−", "△", "▲"})


def split_sentences(text: str) -> tuple[str, ...]:
    """소명 본문을 소수점·버전(`12.5억원`, `v2.1`)을 깨뜨리지 않고 문장 단위로 분리한다."""
    parts: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        for piece in _SENTENCE_SPLIT_RE.split(stripped):
            cleaned = piece.strip()
            if cleaned:
                parts.append(cleaned)
    return tuple(parts) if parts else ((text.strip(),) if text.strip() else ())


def _extend_sign(text: str, start: int) -> int:
    if start > 0 and text[start - 1] in _SIGN_CHARS:
        if start == 1 or not text[start - 2].isalnum():
            return start - 1
    return start


def _overlaps_any(span: tuple[int, int], ranges: Sequence[tuple[int, int]]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in ranges)


def _merge_spans(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    ordered = sorted(spans)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _replace_spans(text: str, spans: Sequence[tuple[int, int]], start_index: int = 1) -> str:
    if not spans:
        return text
    parts: list[str] = []
    cursor = 0
    seq = start_index
    for start, end in spans:
        parts.append(text[cursor:start])
        parts.append(f"[AMT_{seq:02d}]")
        seq += 1
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def _collect_initial_mask_spans(text: str) -> list[tuple[int, int]]:
    primary: list[tuple[int, int]] = []
    for item in extract_amounts(text):
        primary.append((_extend_sign(text, item.start), item.end))
    for pct in extract_percent_mentions(text):
        primary.append((_extend_sign(text, pct.start), pct.end))
    for match in METRIC_NUMERAL_RE.finditer(text):
        primary.append((_extend_sign(text, match.start()), match.end()))
    for match in _COMMA_QUANTITY_RE.finditer(text):
        primary.append((match.start(), match.end()))
    merged_primary = _merge_spans(primary)

    protected: list[tuple[int, int]] = []
    for pattern in (NON_METRIC_PATTERNS, _MASKED_TOKEN_RE, SAFE_NON_NUMERIC_WORDS):
        for match in pattern.finditer(text):
            span = (match.start(), match.end())
            if not _overlaps_any(span, merged_primary):
                protected.append(span)

    extra: list[tuple[int, int]] = []
    for pattern in (_BARE_NUMBER_RE, RAW_NUMBER):
        for match in pattern.finditer(text):
            span = (match.start(), match.end())
            if not _overlaps_any(span, protected):
                extra.append(span)
    return _merge_spans((*merged_primary, *extra))


def _fallback_mask_leaks(masked: str, next_seq: int) -> str:
    amt_spans = [(m.start(), m.end()) for m in _AMT_PLACEHOLDER_RE.finditer(masked)]
    leak_spans: list[tuple[int, int]] = []
    for pattern in (METRIC_NUMERAL_RE, _COMMA_QUANTITY_RE, _BARE_NUMBER_RE, RAW_NUMBER):
        for match in pattern.finditer(masked):
            span = (match.start(), match.end())
            if not _overlaps_any(span, amt_spans):
                leak_spans.append(span)
    return _replace_spans(masked, _merge_spans(leak_spans), start_index=next_seq)


def mask_evidence_sentence(sentence: str) -> str:
    """근거 문장의 금액·비율·배수·미등록 숫자를 `[AMT_nn]`으로 마스킹한다."""
    spans = _collect_initial_mask_spans(sentence)
    masked = _replace_spans(sentence, spans, start_index=1)
    if _has_unbound_numeral(masked, _MASKED_TOKEN_RE):
        masked = _fallback_mask_leaks(masked, next_seq=len(spans) + 1)
    return masked


__all__ = [
    "mask_evidence_sentence",
    "split_sentences",
]
