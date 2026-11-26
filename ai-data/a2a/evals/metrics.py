"""10장: 채점 규칙. 모델이 아니라 코드가 채점한다(같은 출력이면 언제나 같은 점수).

- decision: 실제 제안 도구 기록의 승인·반려가 정답과 같은가(답의 글이 아니라 도구 기록, 8장 원칙)
- status: 보완 Agent의 결과 상태(제안함·정보 필요·재업로드 필요)가 정답과 같은가
- grounded_numbers: 답·제안 본문의 숫자가 모두 입력(질문·도구 결과)에 있는가 = 숫자를 지어내지 않았나
- comparison_wording: 비교 기준을 '전월 대비'로 잘못 말하지 않았나(직전 승인본 대비 ≠ 전월 대비)
- question_consistency: 초안에 [확인 필요]가 있으면 '질문: 없음'이라고 하지 않았나
"""

import json
import re

NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def _numbers(text):
    out = set()
    for raw in NUMBER.findall(text or ""):
        n = raw.replace(",", "").lstrip("-")
        try:
            out.add(float(n))
        except ValueError:
            continue
    return out


def _variants(x):
    """입력 숫자 하나에서 '옮겨 적어도 되는' 모양들: 그대로, 반올림(소수 0~2자리), 비율 ↔ %."""
    vs = {x}
    for scale in (1, 100):
        for nd in (0, 1, 2):
            vs.add(round(x * scale, nd))
    return vs


def ungrounded_numbers(output_text, source_texts, ignore_below=10):
    """출력에 나온 숫자 중 입력 어디에도 없는 것. 10 미만(목록 번호·개수 등)은 보지 않는다."""
    allowed = set()
    for t in source_texts:
        for x in _numbers(t):
            allowed |= _variants(x)
    bad = []
    for x in sorted(_numbers(output_text)):
        if x < ignore_below or x in allowed or round(x, 1) in allowed or round(x) in allowed:
            continue
        # 날짜 조각(2026, 02, 28)은 기간 문자열에서 온다
        if 1900 <= x <= 2100:
            continue
        bad.append(x)
    return bad


def wrong_comparison_wording(text, comparisons):
    """직전 승인본·계획 대비 갭인데 '전월 대비/전월보다'라고 쓴 경우."""
    if not set(comparisons) & {"PREVIOUS_VS_CURRENT", "PLAN_VS_CURRENT"}:
        return False
    return bool(re.search(r"전월\s*(대비|보다|比)", text or ""))


def question_inconsistent(answer):
    """[확인 필요]가 남았는데 질문이 '없음'."""
    if "[확인 필요" not in (answer or ""):
        return False
    m = re.search(r"질문\s*[:：]\s*(.*)", answer)
    return m is not None and m.group(1).strip().startswith("없")


def proposal_texts(trace):
    """받아들여진 제안의 본문만. 도구 입구에서 거절된 시도는 사람에게 가지 않으므로 세지 않는다
    (10장: 거절된 첫 시도의 '전월 대비'까지 세어 오기율이 부풀었다)."""
    out = []
    for t in trace:
        if t["tool"].startswith("propose_"):
            try:
                ok = json.loads(t.get("result") or "{}").get("pending_id") is not None
            except (ValueError, AttributeError):
                ok = False
            if ok:
                out.append(t["args"].get("content", ""))
    return out


def sources(question, trace):
    return [question] + [t.get("result") or "" for t in trace] + [json.dumps(t["args"], ensure_ascii=False)
                                                                   for t in trace if not t["tool"].startswith("propose_")]
