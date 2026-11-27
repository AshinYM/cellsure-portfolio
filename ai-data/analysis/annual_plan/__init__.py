"""F8 (CELL-208, WBS 4.16.1·4.16.2): 연간 반복 원인 정리 & 내년 계획 제언.

공개 함수는 `generate_next_year_plan_advice` 하나다(4.6.6 Agent 도구 래퍼 진입점).
수치는 DB 조회·Python 계산만 쓰고, LLM은 숫자를 가린 정성 제언 문장만 만든다. 계획값은 자동 수정하지 않는다.
"""
from .advisor import generate_next_year_plan_advice

__all__ = ["generate_next_year_plan_advice"]
