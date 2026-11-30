"""Gateway 비용 한도와 분당 토큰 한도. 액수는 실제 응답의 usage로 적립한다."""

import asyncio
import math
import json
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from . import obs

PER_MILLION = 1_000_000
SECONDS_PER_MINUTE = 60


def estimate_tokens(payload):
    # shortcut: ASCII 4자·비ASCII 1자당 2토큰 근사치다. 정확한 TPM 산정이 필요하면 모델 토크나이저로 교체한다.
    text = json.dumps(payload, ensure_ascii=False)
    ascii_chars = sum(ord(char) < 128 for char in text)
    return math.ceil(ascii_chars / 4) + (len(text) - ascii_chars) * 2


class SpendLimit:
    def __init__(self, db, daily, monthly, warning, prices, tpm):
        self.db, self.daily, self.monthly, self.warning = db, daily, monthly, warning
        self.prices, self.tpm = prices, tpm
        self.tokens = deque()
        self.lock = asyncio.Lock()
        if not all(math.isfinite(v) and v >= 0 for v in (daily, monthly, tpm)) or not 0 < warning < 1:
            raise ValueError("Gateway 비용 및 토큰 한도 설정을 확인해 주세요.")

    def prices_for(self, model):
        rates = self.prices.get(model)
        if not isinstance(rates, list) or len(rates) != 2:
            raise ValueError("Gateway 모델의 입력·출력 단가를 설정해 주세요.")
        rates = tuple(map(float, rates))
        if not all(math.isfinite(v) and v >= 0 for v in rates):
            raise ValueError("Gateway 모델 단가를 확인해 주세요.")
        return rates

    def check(self, model, estimated_tokens):
        try:
            self.prices_for(model)
        except (TypeError, ValueError):
            return 503, "pricing_not_configured", "Gateway 모델의 입력·출력 단가를 설정해 주세요."
        now = datetime.now(timezone.utc).date().isoformat()
        totals = self.db.execute(
            "SELECT COALESCE(SUM(CASE WHEN day = ? THEN usd ELSE 0 END), 0) AS day, "
            "COALESCE(SUM(usd), 0) AS month FROM llm_spend WHERE month = ?", (now, now[:7])
        )[0]
        for key, cap in (("day", self.daily), ("month", self.monthly)):
            if cap and totals[key] >= cap:
                return 429, "budget_exceeded", "Gateway 호출 비용 한도에 도달했습니다."
            if cap and totals[key] >= cap * self.warning:
                obs.log("gateway", "budget_warning", level="warn", period=key, used_usd=totals[key], limit_usd=cap)
        if self.tpm:
            if estimated_tokens > self.tpm:
                return 400, "request_exceeds_tpm", "요청 하나가 분당 토큰 한도보다 큽니다. 내용을 줄여 주세요."
            now = time.monotonic()
            while self.tokens and now - self.tokens[0][0] >= SECONDS_PER_MINUTE:
                self.tokens.popleft()
            if sum(tokens for _, tokens in self.tokens) + estimated_tokens > self.tpm:
                return 429, "token_rate_limited", "Gateway 분당 토큰 한도에 도달했습니다."
        return None

    def record(self, model, agent, usage):
        prompt = usage.get("prompt_tokens") or 0
        completion = usage.get("completion_tokens") or 0
        input_rate, output_rate = self.prices_for(model)
        cost = (prompt * input_rate + completion * output_rate) / PER_MILLION
        at = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT INTO llm_spend (id, at, day, month, agent, usd) VALUES (?, ?, ?, ?, ?, ?)",
                        (uuid.uuid4().hex, at, at[:10], at[:7], agent, cost))
        if self.tpm:
            self.tokens.append((time.monotonic(), prompt + completion))
