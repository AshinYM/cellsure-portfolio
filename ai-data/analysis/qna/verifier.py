"""4.6.6(CELL-191) QnA Placeholder 치환 · 사후 검증기 · Fact-only Fallback (`qna/verifier.py`).

주요 검증 범위:
- LLM 초안(`QnAAnswerDraft`)의 `⟨F_xxxx⟩` 자리표시자를 `FactLedger` 원장 값으로 치환
- 자리표시자 밖 `숫자+단위`(억·조·만·천원·원·%·%p·배 등)를 마스킹 전에 선차단하고,
  `NON_METRIC_PATTERNS` + 원장 동적 `allow_tokens` 마스킹 후 `report_r_builder.RAW_NUMBER`로 미등록 숫자 탐지
  (`UNBOUND_NUMERAL`은 LLM 본문에만 적용, 서버 바인딩 `citations[].excerpt`는 제외)
- 원장 집합 포함 검사 + `base_version_id` 일치 검사 + 공용 `amount_parser.py` 기반 Half-ULP 표기값 역파싱 대조(`LEDGER_MISMATCH`)
- `EvidenceStore` 기반 `ref_alias(REF-nn) → doc_id` 매핑 및 `sentence_idx` 원문 발췌 서버 바인딩(`CITATION_GAP`)
- 승인본·조직 권한(`allowed_org_ids` 필수)·`[미승인]`/`[반려]` 라벨 정책 검증(`POLICY`)
- 검증 실패 시 산문 폐기 후 원장 사실 표만 반환하는 Fail-Closed Fallback(`build_fact_only_fallback`)
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from decimal import Decimal
import re

from amount_parser import extract_amounts, extract_percent_mentions
from contracts import ApprovalStatus
from qna.schemas import (
    APPROVAL_STATUS_LABELS,
    FACT_PLACEHOLDER_PREFIX,
    FACT_PLACEHOLDER_RE,
    FACT_PLACEHOLDER_SUFFIX,
    AnswerPayload,
    CitationItem,
    DataSourceItem,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FinalQnAResponse,
    FindingCategory,
    FindingItem,
    LedgerFact,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    RefusalCode,
    RefusalPayload,
    ResponseType,
    VerificationErrorCode,
    VerificationResult,
    VerificationViolation,
)
from report_r_builder import FORBIDDEN_TERMS, RAW_NUMBER, SAFE_NON_NUMERIC_WORDS

APPROVAL_LABEL_WINDOW_CHARS = 120
_HINT_INTERNAL_CODE_RE = re.compile(r"\s*\[[^\]]*\]")
_HALF = Decimal("0.5")
_HUNDRED = Decimal(100)
_BP_SCALE = Decimal("0.01")
_PERCENT_UNITS = frozenset({"%", "％", "퍼센트"})
_POINT_UNITS = frozenset({"%p", "%pt", "%포인트", "％포인트", "퍼센트포인트", "bp", "bps"})
_BP_UNIT_RE = re.compile(r"bp(?:s)?(?![A-Za-z])", re.IGNORECASE)
_NUM_TOKEN_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")

_NON_UNIT_WORD_START = (
    r"(?:원(?:가|장|문|인|칙)|조(?:정|직|치|건|사|기|율|합)|배(?:송|분|당|정|치|경|출)"
    r"|프로(?:모션|그램|젝트|세스|덕트))"
)
_METRIC_UNIT_SUFFIX = (
    rf"(?:\s*(?:억|%p|%|퍼센트|백만|만\s*원|천\s*원)"
    rf"|(?:조|만|원|배|프로)"
    rf"|\s+(?!{_NON_UNIT_WORD_START})(?:조|만|원|배|프로))"
)

# 자리표시자 밖에서 단위가 결합된 수치(금액·비율·배수)는 비재무 마스킹 전에 즉시 차단한다
METRIC_NUMERAL_RE = re.compile(
    rf"(?<![A-Za-z0-9.,\-])\d+(?:,\d{{3}})*(?:\.\d+)?{_METRIC_UNIT_SUFFIX}"
)
_DISPLAY_RAW_NUMBER = re.compile(r"\d+(?:[.,]\d+)*|" + RAW_NUMBER.pattern)

# 06 §4 비재무 숫자 예외 패턴(회계기준·물류·조직명·연월·버전·순위·인용 별칭)
NON_METRIC_PATTERNS = re.compile(
    r"(?:"
    r"(?:K-)?IFRS\s*\d+(?:-\d+)?"
    r"|\b(?:[34]PL|B2[BC]|O2O|Q[1-4])\b"
    r"|(?<!\d)\d+(?:사업부|본부|부문|팀|실|센터|공장|호기|분기)"
    r"|(?:19|20)\d{2}[-./년]\s*(?:0?[1-9]|1[0-2])(?:[-./월]\s*(?:0?[1-9]|[12]\d|3[01])일?|월)?"
    r"|(?:19|20)\d{2}년|(?:0?[1-9]|1[0-2])월"
    r"|(?<!\d)\d{1,3}\s*개월(?!\s*(?:억|%|퍼센트|만\s*원))"
    rf"(?!\s*(?!{_NON_UNIT_WORD_START})(?:조|원|배|프로))"
    r"|\bv\d+(?:\.\d+)*\b"
    r"|(?:상위|하위|Top|TOP)\s*\d+\s*(?:개|위|건)"
    r"|(?<!\d)\d+위"
    rf"|REF-\d{{2,}}(?!{_METRIC_UNIT_SUFFIX})"
    r")"
)


def _normalize_allowed_org_ids(allowed_org_ids: Collection[str]) -> frozenset[str]:
    if isinstance(allowed_org_ids, (str, bytes)):
        raise TypeError("allowed_org_ids는 단일 문자열이 아니라 조직 ID 컬렉션이어야 합니다")
    return frozenset(allowed_org_ids)


def _violation(code: VerificationErrorCode, field: str, detail: str) -> VerificationViolation:
    return VerificationViolation(code=code, field=field, detail=detail)


def _collect_allow_tokens(
    fact_ledger: FactLedger,
    evidence_store: EvidenceStore,
) -> re.Pattern[str] | None:
    tokens: set[str] = set()
    for fact in fact_ledger.facts:
        p = fact.provenance
        tokens.update((p.org_id, p.org_name, p.account_code, p.account_name, p.version_id, p.year_month))
    for doc in evidence_store.documents:
        tokens.update((doc.ref_alias, doc.org_id, doc.org_name, doc.account_code, doc.account_name, doc.version_id, doc.year_month))
    ordered = sorted((t for t in tokens if t), key=len, reverse=True)
    if not ordered:
        return None
    return re.compile(
        r"(?<![0-9A-Za-z])(?:"
        + "|".join(map(re.escape, ordered))
        + r")(?![0-9A-Za-z])(?!"
        + _METRIC_UNIT_SUFFIX
        + r")"
    )


def find_unbound_numerals(template: str, allow_pattern: re.Pattern[str] | None) -> tuple[str, ...]:
    """자리표시자·허용 토큰·비재무 패턴 밖에서 감지된 미등록 숫자·배수 토큰을 반환한다."""
    without_placeholders = FACT_PLACEHOLDER_RE.sub(" ", template)
    found: list[str] = [m.group(0).strip() for m in METRIC_NUMERAL_RE.finditer(without_placeholders)]
    # 이미 METRIC_NUMERAL_RE로 잡힌 수치 조각이 뒤쪽 RAW_NUMBER에 한 자리씩 재감지되지 않도록 먼저 지운다
    without_metrics = METRIC_NUMERAL_RE.sub(" ", without_placeholders)
    masked = allow_pattern.sub(" ", without_metrics) if allow_pattern else without_metrics
    masked = NON_METRIC_PATTERNS.sub(" ", masked)
    masked = SAFE_NON_NUMERIC_WORDS.sub(" ", masked)
    found.extend(m.group(0).strip() for m in _DISPLAY_RAW_NUMBER.finditer(masked))
    return tuple(dict.fromkeys(tok for tok in found if tok))


def has_unbound_numeral(template: str, allow_pattern: re.Pattern[str] | None) -> bool:
    """자리표시자·허용 토큰·비재무 패턴 밖의 미등록 숫자·배수 표현 존재 여부를 반환한다."""
    return bool(find_unbound_numerals(template, allow_pattern))


# 하위 호환 별칭 (PR #486 이전 내부 이름 유지)
_has_unbound_numeral = has_unbound_numeral


def _percent_half_ulp(raw_text: str) -> Decimal | None:
    match = _NUM_TOKEN_RE.search(raw_text)
    if match is None:
        return None
    token = match.group(0)
    decimals = len(token.split(".")[1]) if "." in token else 0
    scale = _BP_SCALE if _BP_UNIT_RE.search(raw_text) else Decimal(1)
    return _HALF * Decimal(1).scaleb(-decimals) * scale


def _apply_sign_and_check(
    magnitude: Decimal,
    explicit_sign: int | None,
    expected: Decimal,
) -> tuple[Decimal | None, str | None]:
    if explicit_sign == -1:
        if expected > 0:
            return None, "표기 부호(-)가 원장 양수 값과 불일치합니다"
        return -magnitude, None
    if explicit_sign == 1:
        if expected < 0:
            return None, "표기 부호(+)가 원장 음수 값과 불일치합니다"
        return magnitude, None
    return magnitude, None


def _verify_amount_slot(fact: LedgerFact, field: str) -> VerificationViolation | None:
    actual = fact.slot.amount_krw_thousand
    assert actual is not None
    extracted = extract_amounts(fact.slot.formatted)
    if len(extracted) != 1:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"금액 표기 역파싱 실패: {fact.slot.formatted!r}")
    item = extracted[0]
    if item.unit_ambiguous or item.is_range or item.krw_thousand_min is None:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"단위 모호 또는 범위 금액 표기: {fact.slot.formatted!r}")
    expected = Decimal(actual)
    signed_val, sign_err = _apply_sign_and_check(Decimal(item.krw_thousand_min), item.explicit_sign, expected)
    if sign_err is not None or signed_val is None:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"{sign_err}: {fact.slot.formatted!r}")
    half_ulp = Decimal(item.resolution_krw_thousand) * _HALF
    if abs(signed_val - expected) > half_ulp:
        return _violation(
            VerificationErrorCode.LEDGER_MISMATCH,
            field,
            f"금액 표기({fact.slot.formatted!r})가 원장 값({actual}천원)과 Half-ULP(±{half_ulp}천원) 초과 불일치",
        )
    return None


def _verify_rate_slot(
    fact: LedgerFact,
    field: str,
    *,
    expect_point: bool | None,
) -> VerificationViolation | None:
    actual_rate = fact.slot.rate_decimal
    assert actual_rate is not None
    extracted = extract_percent_mentions(fact.slot.formatted)
    if len(extracted) != 1:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"비율 표기 역파싱 실패: {fact.slot.formatted!r}")
    item = extracted[0]
    if item.is_range:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"범위 비율 표기 불허: {fact.slot.formatted!r}")
    if expect_point is not None and item.is_point != expect_point:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"비율 단위 유형 불일치({fact.slot.unit!r}): {fact.slot.formatted!r}")
    expected_pct = actual_rate * _HUNDRED
    signed_val, sign_err = _apply_sign_and_check(item.percent_min, item.explicit_sign, expected_pct)
    if sign_err is not None or signed_val is None:
        return _violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"{sign_err}: {fact.slot.formatted!r}")
    half_ulp = _percent_half_ulp(item.raw_text)
    if half_ulp is None or abs(signed_val - expected_pct) > half_ulp:
        return _violation(
            VerificationErrorCode.LEDGER_MISMATCH,
            field,
            f"비율 표기({fact.slot.formatted!r})가 원장 값({expected_pct}%)과 Half-ULP(±{half_ulp}%) 초과 불일치",
        )
    return None


def verify_fact_half_ulp(
    fact: LedgerFact,
    *,
    field: str | None = None,
) -> VerificationViolation | None:
    """단건 `LedgerFact.slot.formatted` 표기값을 역파싱해 원장 값과 Half-ULP 이내 일치 여부를 검증한다."""
    slot = fact.slot
    target_field = field or f"fact_ledger.{fact.fact_id}"
    norm_unit = slot.unit.strip().lower()
    if norm_unit in _PERCENT_UNITS or norm_unit in _POINT_UNITS:
        if slot.rate_decimal is not None:
            return _verify_rate_slot(fact, target_field, expect_point=(norm_unit in _POINT_UNITS))
        return None
    if slot.amount_krw_thousand is not None:
        return _verify_amount_slot(fact, target_field)
    if slot.rate_decimal is not None:
        return _verify_rate_slot(fact, target_field, expect_point=None)
    return None


def _verify_ledger_half_ulp(fact_ledger: FactLedger) -> list[VerificationViolation]:
    violations: list[VerificationViolation] = []
    for fact in fact_ledger.facts:
        violation = verify_fact_half_ulp(fact)
        if violation is not None:
            violations.append(violation)
    return violations


def _validate_template_syntax(
    cleaned: str,
    field: str,
    allow_pattern: re.Pattern[str] | None,
) -> list[VerificationViolation]:
    violations: list[VerificationViolation] = []
    if not cleaned or FORBIDDEN_TERMS.search(cleaned):
        violations.append(_violation(VerificationErrorCode.RENDER_INTEGRITY, field, "비어 있거나 금지 용어(KPI·매출 총이익)가 포함되었습니다"))
    if "[[" in cleaned or "]]" in cleaned:
        violations.append(_violation(VerificationErrorCode.RENDER_INTEGRITY, field, "QnA 본문에 P1 금지 슬롯 표기([[...]])가 포함되었습니다"))
    stripped_valid = FACT_PLACEHOLDER_RE.sub("", cleaned)
    if FACT_PLACEHOLDER_PREFIX in stripped_valid or FACT_PLACEHOLDER_SUFFIX in stripped_valid:
        violations.append(_violation(VerificationErrorCode.RENDER_INTEGRITY, field, "형식이 잘못되거나 미치환된 자리표시자(⟨...⟩)가 남아 있습니다"))
    if has_unbound_numeral(cleaned, allow_pattern):
        bad_tokens = find_unbound_numerals(cleaned, allow_pattern)[:5]
        tok_note = f" (감지: {', '.join(bad_tokens)})" if bad_tokens else ""
        violations.append(_violation(
            VerificationErrorCode.UNBOUND_NUMERAL, field,
            f"자리표시자 밖에 미등록 숫자 또는 배수 표현이 포함되었습니다{tok_note}",
        ))
    return violations


def _substitute_placeholders(
    cleaned: str,
    field: str,
    fact_map: dict[str, LedgerFact],
) -> tuple[str, list[str], list[tuple[LedgerFact, tuple[int, int]]], list[VerificationViolation]]:
    parts: list[str] = []
    used_ids: list[str] = []
    spans: list[tuple[LedgerFact, tuple[int, int]]] = []
    violations: list[VerificationViolation] = []
    cursor = 0
    out_len = 0
    for match in FACT_PLACEHOLDER_RE.finditer(cleaned):
        prefix = cleaned[cursor : match.start()]
        parts.append(prefix)
        out_len += len(prefix)
        fact_id = match.group(1)
        fact = fact_map.get(fact_id)
        if fact is None:
            violations.append(_violation(VerificationErrorCode.LEDGER_MISMATCH, field, f"FactLedger에 존재하지 않는 fact_id 참조: {fact_id}"))
            parts.append(match.group(0))
            out_len += len(match.group(0))
        else:
            used_ids.append(fact_id)
            formatted = fact.slot.formatted
            parts.append(formatted)
            spans.append((fact, (out_len, out_len + len(formatted))))
            out_len += len(formatted)
        cursor = match.end()
    parts.append(cleaned[cursor:])
    return "".join(parts), used_ids, spans, violations


def _check_fact_policy(
    fact: LedgerFact,
    rendered: str,
    span: tuple[int, int],
    *,
    field: str,
    include_unapproved: bool,
    allowed_org_ids: Collection[str],
) -> list[VerificationViolation]:
    violations: list[VerificationViolation] = []
    prov = fact.provenance
    if prov.org_id not in allowed_org_ids:
        violations.append(_violation(VerificationErrorCode.POLICY, field, f"허용되지 않은 조직({prov.org_id})의 Fact({fact.fact_id}) 참조"))
    status = prov.approval_status
    if status is not ApprovalStatus.APPROVED:
        if not include_unapproved:
            violations.append(_violation(VerificationErrorCode.POLICY, field, f"미승인 조회 비활성 상태에서 {status.value} Fact({fact.fact_id}) 사용"))
        label = APPROVAL_STATUS_LABELS[status]
        start = max(0, span[0] - APPROVAL_LABEL_WINDOW_CHARS)
        end = min(len(rendered), span[1] + APPROVAL_LABEL_WINDOW_CHARS)
        if label not in rendered[start:end]:
            violations.append(
                _violation(
                    VerificationErrorCode.POLICY,
                    field,
                    f"{status.value} Fact({fact.fact_id}) 주변 {APPROVAL_LABEL_WINDOW_CHARS}자 이내 {label} 라벨 누락",
                )
            )
    return violations


def _render_and_verify_template(
    template: str,
    *,
    field: str,
    fact_map: dict[str, LedgerFact],
    allow_pattern: re.Pattern[str] | None,
    include_unapproved: bool,
    allowed_org_ids: Collection[str],
) -> tuple[str, list[str], list[VerificationViolation]]:
    cleaned = " ".join(template.split())
    violations = _validate_template_syntax(cleaned, field, allow_pattern)
    rendered, used_ids, spans, sub_violations = _substitute_placeholders(cleaned, field, fact_map)
    violations.extend(sub_violations)
    for fact, span in spans:
        violations.extend(
            _check_fact_policy(
                fact,
                rendered,
                span,
                field=field,
                include_unapproved=include_unapproved,
                allowed_org_ids=allowed_org_ids,
            )
        )
    return rendered, used_ids, violations


def _build_citation_item(doc: EvidenceDocument, sentence_idx: int | None) -> CitationItem:
    status_label = APPROVAL_STATUS_LABELS.get(doc.approval_status)
    excerpt = ""
    if sentence_idx is not None:
        raw_sentence = doc.sentences[sentence_idx]
        excerpt = f"{status_label} {raw_sentence}" if status_label else raw_sentence
    return CitationItem(
        doc_id=doc.doc_id,
        ref_alias=doc.ref_alias,
        org_name=doc.org_name,
        account_code=doc.account_code,
        account_name=doc.account_name,
        year_month=doc.year_month,
        version_id=doc.version_id,
        approval_status=doc.approval_status,
        sentence_idx=sentence_idx,
        excerpt=excerpt,
        status_label=status_label,
    )


def _resolve_single_citation(
    sel: QnACitationSelection,
    field: str,
    evidence_store: EvidenceStore,
    *,
    include_unapproved: bool,
    allowed_org_ids: Collection[str],
) -> tuple[CitationItem | None, list[VerificationViolation]]:
    doc = evidence_store.get_by_ref(sel.ref_alias)
    if doc is None:
        return None, [_violation(VerificationErrorCode.CITATION_GAP, field, f"EvidenceStore에 없는 ref_alias 인용: {sel.ref_alias}")]
    violations: list[VerificationViolation] = []
    if doc.org_id not in allowed_org_ids:
        violations.append(_violation(VerificationErrorCode.POLICY, field, f"허용되지 않은 조직({doc.org_id}) 문서 인용: {sel.ref_alias}"))
    if not include_unapproved and doc.approval_status is not ApprovalStatus.APPROVED:
        violations.append(_violation(VerificationErrorCode.POLICY, field, f"미승인 조회 비활성 상태에서 {doc.approval_status.value} 문서 인용: {sel.ref_alias}"))
    if sel.sentence_idx is not None and doc.get_sentence(sel.sentence_idx) is None:
        violations.append(_violation(VerificationErrorCode.CITATION_GAP, field, f"문장 인덱스 범위 초과({sel.sentence_idx}, 총 {len(doc.sentences)}문장): {sel.ref_alias}"))
        return None, violations
    return _build_citation_item(doc, sel.sentence_idx), violations


def _resolve_citations(
    selections: tuple[QnACitationSelection, ...],
    evidence_store: EvidenceStore,
    *,
    include_unapproved: bool,
    allowed_org_ids: Collection[str],
) -> tuple[list[CitationItem], dict[str, CitationItem], list[VerificationViolation]]:
    resolved: list[CitationItem] = []
    by_ref: dict[str, CitationItem] = {}
    violations: list[VerificationViolation] = []
    for idx, sel in enumerate(selections):
        item, item_violations = _resolve_single_citation(
            sel,
            f"citations[{idx}]",
            evidence_store,
            include_unapproved=include_unapproved,
            allowed_org_ids=allowed_org_ids,
        )
        violations.extend(item_violations)
        if item is not None:
            resolved.append(item)
            by_ref[sel.ref_alias] = item
    return resolved, by_ref, violations


def _verify_findings(
    finding_drafts: tuple[QnAFindingDraft, ...],
    *,
    fact_map: dict[str, LedgerFact],
    citations_by_ref: dict[str, CitationItem],
    allow_pattern: re.Pattern[str] | None,
    include_unapproved: bool,
    allowed_org_ids: Collection[str],
) -> tuple[list[FindingItem], list[str], list[VerificationViolation]]:
    findings: list[FindingItem] = []
    used_ids: list[str] = []
    violations: list[VerificationViolation] = []
    for idx, f_draft in enumerate(finding_drafts):
        field = f"findings[{idx}]"
        f_text, f_ids, f_violations = _render_and_verify_template(
            f_draft.template,
            field=f"{field}.template",
            fact_map=fact_map,
            allow_pattern=allow_pattern,
            include_unapproved=include_unapproved,
            allowed_org_ids=allowed_org_ids,
        )
        used_ids.extend(f_ids)
        violations.extend(f_violations)
        if not f_draft.citation_refs:
            violations.append(_violation(VerificationErrorCode.CITATION_GAP, f"{field}.citation_refs", "세부 분석 항목에는 최소 1개 이상의 인용 참조가 필요합니다"))
            continue
        doc_ids: list[str] = []
        for ref in f_draft.citation_refs:
            cited = citations_by_ref.get(ref)
            if cited is None:
                violations.append(_violation(VerificationErrorCode.CITATION_GAP, f"{field}.citation_refs", f"citations 목록에 없거나 유효하지 않은 참조: {ref}"))
            elif cited.doc_id not in doc_ids:
                doc_ids.append(cited.doc_id)
        if doc_ids:
            findings.append(FindingItem(category=f_draft.category, text=f_text, citation_ids=tuple(doc_ids)))
    return findings, used_ids, violations


def _check_preconditions(
    base_version_id: str,
    fact_ledger: FactLedger,
    evidence_store: EvidenceStore,
    *,
    include_unapproved: bool,
    include_unapproved_reason: str | None,
) -> list[VerificationViolation]:
    violations: list[VerificationViolation] = []
    if include_unapproved and not (include_unapproved_reason and include_unapproved_reason.strip()):
        violations.append(_violation(VerificationErrorCode.POLICY, "include_unapproved_reason", "include_unapproved=True이면 포함 사유가 필수입니다"))
    known_versions = {f.provenance.version_id for f in fact_ledger.facts} | {d.version_id for d in evidence_store.documents}
    if known_versions and base_version_id not in known_versions:
        violations.append(_violation(VerificationErrorCode.LEDGER_MISMATCH, "base_version_id", f"원장·근거 저장소에 없는 base_version_id: {base_version_id}"))
    return violations


def _check_body_status_labels(
    statuses: list[ApprovalStatus],
    summary: str,
    findings: list[FindingItem],
) -> list[VerificationViolation]:
    combined = " ".join([summary, *(f.text for f in findings)])
    violations: list[VerificationViolation] = []
    for status, label in APPROVAL_STATUS_LABELS.items():
        if status in statuses and label not in combined:
            violations.append(_violation(VerificationErrorCode.POLICY, "included_statuses", f"{status.value} 자료가 포함되었으나 본문에 {label} 라벨이 없습니다"))
        elif status not in statuses and label in combined:
            violations.append(_violation(VerificationErrorCode.POLICY, "included_statuses", f"{status.value} 자료가 없는데 본문에 {label} 라벨이 있습니다"))
    return violations


def verify_and_render_answer(
    draft: QnAAnswerDraft,
    fact_ledger: FactLedger,
    evidence_store: EvidenceStore,
    *,
    allowed_org_ids: Collection[str],
    include_unapproved: bool = False,
    include_unapproved_reason: str | None = None,
) -> VerificationResult:
    """LLM QnA 초안을 검증하고 서버 원장·근거 저장소로 안전하게 렌더링한다."""
    allowed_orgs = _normalize_allowed_org_ids(allowed_org_ids)
    violations = _check_preconditions(
        draft.base_version_id, fact_ledger, evidence_store,
        include_unapproved=include_unapproved, include_unapproved_reason=include_unapproved_reason,
    )
    violations.extend(_verify_ledger_half_ulp(fact_ledger))
    fact_map = fact_ledger.by_id()
    allow_pattern = _collect_allow_tokens(fact_ledger, evidence_store)
    citations, citations_by_ref, cite_violations = _resolve_citations(
        draft.citations, evidence_store, include_unapproved=include_unapproved, allowed_org_ids=allowed_orgs,
    )
    summary, sum_ids, sum_violations = _render_and_verify_template(
        draft.summary_template, field="summary_template", fact_map=fact_map, allow_pattern=allow_pattern,
        include_unapproved=include_unapproved, allowed_org_ids=allowed_orgs,
    )
    findings, finding_ids, find_violations = _verify_findings(
        draft.findings, fact_map=fact_map, citations_by_ref=citations_by_ref, allow_pattern=allow_pattern,
        include_unapproved=include_unapproved, allowed_org_ids=allowed_orgs,
    )
    violations.extend((*cite_violations, *sum_violations, *find_violations))

    used_unique = tuple(dict.fromkeys((*sum_ids, *finding_ids)))
    statuses = list(dict.fromkeys([*(fact_map[f].provenance.approval_status for f in used_unique if f in fact_map), *(c.approval_status for c in citations)]))
    violations.extend(_check_body_status_labels(statuses, summary, findings))
    if violations:
        return VerificationResult(passed=False, violations=tuple(violations), used_fact_ids=used_unique)
    answer = AnswerPayload(
        summary=summary, base_version_id=draft.base_version_id,
        included_statuses=tuple(statuses) if statuses else (ApprovalStatus.APPROVED,),
        findings=tuple(findings), citations=tuple(citations),
        data_sources=_build_data_sources(fact_map[f] for f in used_unique if f in fact_map),
    )
    return VerificationResult(passed=True, rendered_answer=answer, used_fact_ids=used_unique)


def _build_data_sources(facts: Iterable[LedgerFact]) -> tuple[DataSourceItem, ...]:
    """답에 쓴 Fact의 출처를 조직·계정·연월·승인 상태별로 1건씩, 처음 나온 순서대로 모은다."""
    sources: dict[tuple[str, str, str, ApprovalStatus], DataSourceItem] = {}
    for fact in facts:
        p = fact.provenance
        sources.setdefault((p.org_id, p.account_code, p.year_month, p.approval_status), DataSourceItem(
            org_name=p.org_name, account_code=p.account_code, account_name=p.account_name,
            year_month=p.year_month, approval_status=p.approval_status,
        ))
    return tuple(sources.values())


def _build_fallback_finding(
    fact: LedgerFact,
    doc_ids_by_key: dict[tuple[str, str, str], str],
) -> FindingItem:
    prov = fact.provenance
    prefix = APPROVAL_STATUS_LABELS.get(prov.approval_status)
    label_part = f"{prefix} " if prefix else ""
    # semantic_hint는 LLM용 설명이라 [추천비교기준:…]·[OK/…] 같은 내부 코드가 섞일 수 있어 화면에는 지운다
    metric = _HINT_INTERNAL_CODE_RE.sub("", fact.slot.semantic_hint).strip()
    year_month_part = "" if prov.year_month in metric else f"({prov.year_month})"
    text = f"{label_part}{metric}{year_month_part}: {fact.slot.formatted}"
    matched_doc = doc_ids_by_key.get((prov.org_id, prov.account_code, prov.year_month))
    cite_ids = (matched_doc,) if matched_doc else ()
    return FindingItem(category=FindingCategory.VARIANCE_DRIVER, text=text, citation_ids=cite_ids)


def build_fact_only_fallback(
    fact_ledger: FactLedger,
    evidence_store: EvidenceStore,
    *,
    base_version_id: str,
    allowed_org_ids: Collection[str],
    include_unapproved: bool = False,
) -> FinalQnAResponse:
    """검증 실패 시 LLM 산문을 폐기하고 원장 사실 표만 안전 반환(Fail-Closed)."""
    allowed_orgs = _normalize_allowed_org_ids(allowed_org_ids)
    permitted_facts = [
        fact for fact in fact_ledger.facts
        if fact.provenance.org_id in allowed_orgs
        and (include_unapproved or fact.provenance.approval_status is ApprovalStatus.APPROVED)
        and verify_fact_half_ulp(fact) is None
    ]
    if not permitted_facts:
        return FinalQnAResponse(
            response_type=ResponseType.REFUSE,
            refusal=RefusalPayload(
                refusal_code=RefusalCode.VERIFICATION_BLOCKED,
                message="검증 가능한 승인 수치 원장이 없어 답변을 생성할 수 없습니다.",
            ),
        )

    fact_keys = {(f.provenance.org_id, f.provenance.account_code, f.provenance.year_month) for f in permitted_facts}
    permitted_docs = [
        doc for doc in evidence_store.documents
        if doc.org_id in allowed_orgs
        and (include_unapproved or doc.approval_status is ApprovalStatus.APPROVED)
        and (doc.org_id, doc.account_code, doc.year_month) in fact_keys
    ]
    citations = tuple(_build_citation_item(doc, None) for doc in permitted_docs)
    doc_ids_by_key = {(doc.org_id, doc.account_code, doc.year_month): doc.doc_id for doc in permitted_docs}
    statuses = tuple(dict.fromkeys(fact.provenance.approval_status for fact in permitted_facts))
    findings = tuple(_build_fallback_finding(fact, doc_ids_by_key) for fact in permitted_facts)
    status_tags = " ".join(APPROVAL_STATUS_LABELS[s] for s in statuses if s in APPROVAL_STATUS_LABELS)
    summary_prefix = f"{status_tags} " if status_tags else ""
    return FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary=f"{summary_prefix}응답 검증에 실패하여 확인된 원장 수치만 표시합니다.",
            base_version_id=base_version_id,
            included_statuses=statuses,
            findings=findings, citations=citations, data_sources=_build_data_sources(permitted_facts),
            is_fact_only_fallback=True,
        ),
    )


__all__ = [
    "APPROVAL_LABEL_WINDOW_CHARS",
    "METRIC_NUMERAL_RE",
    "NON_METRIC_PATTERNS",
    "build_fact_only_fallback",
    "has_unbound_numeral",
    "verify_and_render_answer",
    "verify_fact_half_ulp",
]
