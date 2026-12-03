"""8장: 가드레일. Agent의 '말'이 아니라 실제 도구 호출 기록으로 결과를 확인한다.

7장 시연에서 Agent가 제안 도구를 부르지 않고 "제안했습니다, pending_id 2155"라고 답한 적이 있다(2155는 갭 셀 ID).
사람 확인 단계 덕에 피해는 없었지만, 담당자는 제안이 있다고 믿고 기다리게 된다.
→ 제안 여부·pending_id는 도구 결과에서만 꺼내고, 답에 적힌 pending_id가 실제와 다르면 경고한다.
"""

import json
import re

# 제안 도구는 이름이 propose_로 시작한다(MCP 서버 규칙). 목록을 손으로 두면 새 도구를 빠뜨린다
# (화이트보드 4 시연에서 propose_aggregate_decision을 빠뜨려 실제 제안을 '없음'으로 봤다).
def quoted_data(tag, text):
    """인용 데이터 속 태그가 신뢰 경계를 닫지 않도록 유니코드 이스케이프로 표시한다."""
    safe = text.replace("<", r"\u003c").replace(">", r"\u003e")
    return f"<{tag}>\n{safe}\n</{tag}>"


def is_propose_tool(name):
    return name.startswith("propose_")

def no_proposal_attempt(out):
    """완결 응답과 제안 호출 부재를 확인할 수 있을 때만 다시 시도한다."""
    return out.get("answer") is not None and not any(is_propose_tool(t["tool"]) for t in out["trace"])

def proposals(trace):
    """실제로 성공한 제안(pending_id)만."""
    found = []
    for t in trace:
        if not is_propose_tool(t["tool"]):
            continue
        try:
            result = json.loads(t.get("result") or "{}")
        except ValueError:
            continue
        if isinstance(result, dict) and result.get("pending_id") is not None:
            found.append({"tool": t["tool"], "pending_id": int(result["pending_id"]), "args": t["args"]})
    return found


def check_claims(answer, trace):
    """답에 나온 pending_id가 실제 제안과 맞는지. 문제 목록을 돌려준다(없으면 빈 목록)."""
    real = {p["pending_id"] for p in proposals(trace)}
    claimed = {int(x) for x in re.findall(r"pending[_ ]?id\D{0,5}(\d+)", answer or "", flags=re.I)}
    problems = [f"답에 적힌 pending_id {x}는 실제 제안 기록에 없습니다." for x in sorted(claimed - real)]
    if not real and re.search(r"제안(함|했|하였|을 만들)|제출 준비용 초안을 만들", answer or ""):
        problems.append("제안했다고 답했지만 제안 도구 호출 기록이 없습니다.")
    return problems


# ---- 10장: 인용 대조 -----------------------------------------------------------

def squash(text):
    """띄어쓰기·따옴표 차이는 같은 구절로 본다."""
    return "".join((text or "").split()).strip("\"'“”‘’「」")


TRAILING = ".,;。、"


def quote_found(quote, sources):
    """인용이 원문에 있는가. 통째로 있거나, 쉼표·빗금으로 나눈 조각이 모두 원문에 있으면 있다고 본다.
    10장 평가: Agent가 인용 앞에 'A4000 감소:' 같은 표시를 붙이거나 여러 구절을 이어 붙여 원문과 달라졌다.
    앞쪽 'xxx:' 표시는 떼고, 4글자 미만 조각은 우연히 맞기 쉬워 근거로 치지 않는다.
    14장 평가: 원문 '…선결제,'를 '…선결제.'로 인용해 막혔다. 인용 끝의 문장부호는 보지 않는다."""
    body = [squash(s) for s in sources]
    whole = squash(quote).rstrip(TRAILING)
    if len(whole) >= 4 and any(whole in b for b in body):
        return True
    pieces = [squash(re.sub(r"^[^:：]{1,20}[:：]", "", part.strip())) for part in re.split(r"[,/;·]|\s-\s", quote or "")]
    pieces = [x.rstrip(TRAILING) for x in pieces]
    pieces = [x for x in pieces if len(x) >= 4]
    return bool(pieces) and all(any(x in b for b in body) for x in pieces)


REASON_BASIS_ITEMS = {"cause": "원인", "persistence": "지속성(일시적/계속)", "plan_impact": "월·연간 계획 영향"}


# 그 항목을 '말하는' 구절인지 보는 최소 단서. 원문에 있는 구절이라도 원인 문장을 지속성 근거로 돌려쓰면 걸린다(10장 R04).
ITEM_CUES = {
    # '일회성'은 CELL-187 한 바퀴에서 담당자가 흔히 쓰는 말인데 단서에 없어 지속성 근거가 주제 밖으로 막혔다.
    # '12개월 약정'·'재개 계획이 없다'도 지속성을 말한다(12/2 QA 재측정에서 주제 밖으로 막혔다)
    "persistence": re.compile(r"일시|일회|계속|지속|1회|한\s*번|반복|이후|미발생|정상화|재발|당분간|매월|약정|재개"),
    "plan_impact": re.compile(r"계획|연간|예산|분기|영향|절감|증액|감액"),
}


def check_reason_basis(basis, sources):
    """보완 소명의 원인·지속성·계획 영향마다 근거 인용이 담당자 보충 사실·이전 소명에 실제로 있는가.
    10장 평가(R04): 보완 Agent가 '이연'이라는 말만 보고 '일시적·연간 영향 없음'을 추론해 채웠다.
    12/2 화면 평가(U02·U05): 계정이 여럿이면 다른 계정 줄의 '계속되는 증가야'를 이 계정의 지속성 근거로 빌려 써도 통과했다.
    그래서 계정이 둘 이상이면 계정마다 세 항목이 있어야 하고, 인용은 원문에서 그 계정 이름이 나온 구간에 있어야 한다."""
    given, by_account = {}, {}
    for b in basis or []:
        given.setdefault(b.get("item"), []).append(b.get("quote") or "")
        if b.get("account"):
            by_account.setdefault(str(b["account"]).strip(), {}).setdefault(b.get("item"), []).append(b.get("quote") or "")
    for item, label in REASON_BASIS_ITEMS.items():
        quotes = given.get(item) or []
        if not quotes:
            return {"error": "BASIS_MISSING",
                    "message": f"{label}의 근거 인용(basis, item={item})이 없습니다. 담당자 보충 사실이나 이전 소명에 "
                               f"{label}이 적혀 있지 않으면 지어내지 말고 [확인 필요]로 남겨 담당자에게 물으세요."}
        bad = [q for q in quotes if not quote_found(q, sources)]
        cue = ITEM_CUES.get(item)
        off_topic = [q for q in quotes if cue and not cue.search(q)]
        # 원인 구절 '재사용 금지' 규칙도 넣어 봤지만, 한 문장에 원인과 일시성이 같이 있는 정상 사례(R05)를 막았다.
        # 재사용 꼼수(R04)는 이 단서 검사만으로도 걸리므로 재사용 규칙은 뺐다.
        if off_topic:
            return {"error": "BASIS_OFF_TOPIC",
                    "message": f"{label} 근거 {off_topic}는 {label}을 말하는 구절이 아닙니다. "
                               f"{label}을 직접 말하는 원문 구절이 없으면 [확인 필요: {label}]로 남기고 담당자에게 물으세요."}
        if bad:
            return {"error": "BASIS_NOT_FOUND",
                    "message": f"{label} 근거 {bad}가 담당자 보충 사실·이전 소명에 없습니다. quote에는 원문 구절만 그대로 "
                               f"넣고(계정 표시는 account 칸에), 정말 적혀 있지 않을 때만 [확인 필요]로 남기세요."}
    if len(by_account) > 1:
        return _check_accounts(by_account, sources)
    return None


def _check_accounts(by_account, sources):
    """계정이 여럿일 때: 계정마다 세 항목, 인용은 그 계정 구간(또는 어느 계정도 말하지 않는 원문·머리말)에서."""
    accounts = list(by_account)
    for account, items in by_account.items():
        for item, label in REASON_BASIS_ITEMS.items():
            if not items.get(item):
                return {"error": "BASIS_MISSING",
                        "message": f"{account}의 {label} 근거 인용이 없습니다. 계정마다 원인·지속성·계획 영향을 넣으세요. "
                                   f"{account}에 대한 {label}이 원문에 없으면 [확인 필요: {account} {label}]로 남기고 물으세요."}
    scoped = [_account_scopes(text, accounts) for text in sources]
    for account, items in by_account.items():
        if not any(account in text for text in sources):
            continue   # 계정을 원문과 다른 이름으로 적었다. 구간을 알 수 없어 원문 전체 대조(위)로 둔다
        allowed = [part for parts in scoped for part in parts.get(account, []) + parts.get(None, [])]
        for item, label in REASON_BASIS_ITEMS.items():
            wrong = [q for q in items[item] if not quote_found(q, allowed)]
            if wrong:
                return {"error": "BASIS_WRONG_ACCOUNT",
                        "message": f"{account}의 {label} 근거 {wrong}는 원문에서 다른 계정을 말하는 구절입니다. "
                                   f"{account}에 대한 {label} 구절이 없으면 [확인 필요: {account} {label}]로 남기고 물으세요."}
    return None


def _account_scopes(text, accounts):
    """원문 하나를 계정 이름이 나오는 문장마다 잘라 {계정: [구간…], None: [어느 계정도 아닌 부분]}으로.
    구간은 계정 이름이 든 문장의 처음부터 다음 계정 문장 앞까지다('OpEx 64910은 …'처럼 이름 앞에 말이 붙어도 한 구간).
    계정 이름이 하나도 없는 원문은 통째로 None(모든 계정에 공통인 말)이다. 첫 계정 문장 앞의 머리말도 공통이다."""
    text = text or ""
    def sentence_start(pos):
        boundary = max(text.rfind(ch, 0, pos) for ch in ".!?\n。")
        return boundary + 1
    marks = sorted({(sentence_start(m.start()), a) for a in accounts for m in re.finditer(re.escape(a), text)})
    if not marks:
        return {None: [text]}
    # '(4) …'처럼 번호로 시작하는 줄은 새 항목이다. 계정 이름이 없는 항목 줄이 앞 계정 구간에 붙지 않게 끊는다
    # (12/2 실제 BE: '(4) SMS기본료: …'가 계정 이름 '메시징기본료'를 안 써서 바로 위 '(3) 제휴상품' 구간에 묶였다)
    items = [m.start() for m in ITEM_LINE.finditer(text)]
    starts = sorted({p for p, _ in marks} | set(items))
    scopes = {None: [text[:min(starts)]]}
    for pos in starts:
        end = next((p for p in starts if p > pos), len(text))
        owners = [a for p, a in marks if p == pos] or [None]
        for account in owners:
            scopes.setdefault(account, []).append(text[pos:end])
    return scopes


ITEM_LINE = re.compile(r"(?m)^[ \t]*(?:\(\d+\)|\d+[.)]|[-*•])[ \t]")


def amounts_in(text):
    """글 속 금액 숫자(쉼표 무시, 부호 무시)."""
    out = set()
    for raw in re.findall(r"\d[\d,]*(?:\.\d+)?", text or ""):
        try:
            out.add(abs(float(raw.replace(",", ""))))
        except ValueError:
            pass
    return out


def missing_gap_amounts(gaps, reason_text):
    """소명 본문에 증감액이 그대로 적히지 않은 갭. 금액 정합은 판단이 아니라 사실이라 코드가 본다(10장 P04)."""
    found = amounts_in(reason_text)
    missing = []
    for g in gaps:
        try:
            amount = abs(float(g["delta_thousand_krw"]))
        except (KeyError, TypeError, ValueError):
            continue
        if amount not in found:
            missing.append({"gap_cell_id": g["gap_cell_id"], "delta_thousand_krw": g["delta_thousand_krw"]})
    return missing


UP_WORDS = re.compile(r"증가|늘었|늘어|상승|확대")
DOWN_WORDS = re.compile(r"감소|줄었|줄어|하락|축소")


def wrong_gap_directions(gaps, reason_text):
    """금액 바로 뒤(같은 문장, 30자 안)의 첫 방향 말이 갭 부호와 반대인 갭. 방향도 판단이 아니라 사실이다.
    CELL-187 평가: P03(감소 갭을 '22,949천원(-6.0%) 증가'로 쓴 소명)을 검토 Agent가 절반쯤 승인 제안했다."""
    text = reason_text or ""
    wrong = []
    for g in gaps:
        try:
            delta = float(g["delta_thousand_krw"])
        except (KeyError, TypeError, ValueError):
            continue
        if delta == 0:
            continue
        for m in re.finditer(r"(?<![\d,.])\d[\d,]*(?:\.\d+)?(?![\d.])", text):
            try:
                if abs(float(m.group().replace(",", ""))) != abs(delta):
                    continue
            except ValueError:
                continue
            # 문장 끝('. ' 또는 줄바꿈)까지만 본다. '-6.0%'의 소수점은 문장 끝이 아니다.
            window = re.split(r"\.(?:\s|$)|\n", text[m.end():m.end() + 30], maxsplit=1)[0]
            up, down = UP_WORDS.search(window), DOWN_WORDS.search(window)
            said = None if not (up or down) else ("UP" if not down or (up and up.start() < down.start()) else "DOWN")
            if said and said != ("UP" if delta > 0 else "DOWN"):
                wrong.append({"gap_cell_id": g["gap_cell_id"], "delta_thousand_krw": g["delta_thousand_krw"],
                              "written": "증가" if said == "UP" else "감소"})
                break
    return wrong
