/** 캠퍼스 10월 회차 월간 원인 응답(합성 부서·합성 금액, 분석 담당 제공). 금액은 천원이다. */
import type { MonthlyCausesData } from '../api/monthlyCauses'

export const monthlyCausesOctober: MonthlyCausesData = {
  "year_month": "2026-10",
  "operating_profit": {
    "base_amount": 8550000,
    "curr_amount": 6550000,
    "profit_impact": -2000000
  },
  "causes": [
    {
      "cause_id": "CL_01",
      "name": "단말 경쟁 판촉",
      "profit_impact": -2600000,
      "scope": "ENTERPRISE_COMMON",
      "summary": "신규 플래그십 단말 경쟁 대응으로 대리점 판촉 프로모션 확대",
      "primary_tag": "#마케팅_프로모션",
      "impact_nature": "구조적_경상",
      "evidence_doc_ids": [
        "reason-102-고객기변지원금-2026-10",
        "reason-103-Data기본료-2026-10",
        "reason-120-판매촉진비-2026-10"
      ],
      "links": [
        {
          "org_id": "1",
          "org_name": "이동통신사업부",
          "account_code": "Data기본료",
          "account_name": "Data기본료",
          "sheet_type": "REVENUE",
          "profit_impact": 2800000,
          "plan_change": 2800000,
          "cell_base_amount": 22000000,
          "cell_curr_amount": 24800000,
          "doc_ids": [
            "reason-103-Data기본료-2026-10"
          ]
        },
        {
          "org_id": "1",
          "org_name": "이동통신사업부",
          "account_code": "고객기변지원금",
          "account_name": "고객기변지원금",
          "sheet_type": "OPEX",
          "profit_impact": -2200000,
          "plan_change": 2200000,
          "cell_base_amount": 5500000,
          "cell_curr_amount": 7700000,
          "doc_ids": [
            "reason-102-고객기변지원금-2026-10"
          ]
        },
        {
          "org_id": "3",
          "org_name": "마케팅본부",
          "account_code": "판매촉진비",
          "account_name": "판매촉진비",
          "sheet_type": "OPEX",
          "profit_impact": -3200000,
          "plan_change": 3200000,
          "cell_base_amount": 4000000,
          "cell_curr_amount": 7200000,
          "doc_ids": [
            "reason-120-판매촉진비-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_02",
      "name": "대형 수주 확대",
      "profit_impact": 2000000,
      "scope": "LOCAL_ISSUE",
      "summary": "공공 금융권 대형 클라우드와 AI 회선 신규 수주 확대",
      "primary_tag": "#매출_영업변동",
      "impact_nature": "구조적_경상",
      "evidence_doc_ids": [
        "reason-117-Biz Data-2026-10"
      ],
      "links": [
        {
          "org_id": "2",
          "org_name": "기업사업부",
          "account_code": "Biz Data",
          "account_name": "Biz Data",
          "sheet_type": "REVENUE",
          "profit_impact": 2000000,
          "plan_change": 2000000,
          "cell_base_amount": 8500000,
          "cell_curr_amount": 10500000,
          "doc_ids": [
            "reason-117-Biz Data-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_03",
      "name": "광고 단가 절감",
      "profit_impact": -1200000,
      "scope": "LOCAL_ISSUE",
      "summary": "옥외 전광판과 특수매체 광고 단가 협상으로 광고비 절감",
      "primary_tag": "#마케팅_프로모션",
      "impact_nature": "구조적_경상",
      "evidence_doc_ids": [
        "reason-121-특수매체광고비-2026-10"
      ],
      "links": [
        {
          "org_id": "3",
          "org_name": "마케팅본부",
          "account_code": "특수매체광고비",
          "account_name": "특수매체광고비",
          "sheet_type": "OPEX",
          "profit_impact": -1200000,
          "plan_change": 1200000,
          "cell_base_amount": 1500000,
          "cell_curr_amount": 2700000,
          "doc_ids": [
            "reason-121-특수매체광고비-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_04",
      "name": "가을 광고 캠페인",
      "profit_impact": -1200000,
      "scope": "LOCAL_ISSUE",
      "summary": "가을 시즌 일회성 디지털 브랜드 광고 캠페인 집행",
      "primary_tag": "#마케팅_프로모션",
      "impact_nature": "일회성",
      "evidence_doc_ids": [
        "reason-125-일반광고비-2026-10"
      ],
      "links": [
        {
          "org_id": "3",
          "org_name": "마케팅본부",
          "account_code": "일반광고비",
          "account_name": "일반광고비",
          "sheet_type": "OPEX",
          "profit_impact": -1200000,
          "plan_change": 1200000,
          "cell_base_amount": 2800000,
          "cell_curr_amount": 4000000,
          "doc_ids": [
            "reason-125-일반광고비-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_05",
      "name": "검수 지연 이연",
      "profit_impact": 900000,
      "scope": "LOCAL_ISSUE",
      "summary": "차세대 클라우드 SI 구축 검수 지연으로 외주 용역비 집행이 이연됨",
      "primary_tag": "#시점차_이연",
      "impact_nature": "시점차_이연",
      "evidence_doc_ids": [
        "reason-107-솔루션판매용역비-2026-10"
      ],
      "links": [
        {
          "org_id": "2",
          "org_name": "기업사업부",
          "account_code": "솔루션판매용역비",
          "account_name": "솔루션판매용역비",
          "sheet_type": "OPEX",
          "profit_impact": 900000,
          "plan_change": -900000,
          "cell_base_amount": 3000000,
          "cell_curr_amount": 2100000,
          "doc_ids": [
            "reason-107-솔루션판매용역비-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_06",
      "name": "원인 불명 비용변동",
      "profit_impact": -800000,
      "scope": "LOCAL_ISSUE",
      "summary": "원인을 특정할 근거가 부족한 단순 비용 변동 주장",
      "primary_tag": "#기타_보완필요",
      "impact_nature": "판단불가",
      "evidence_doc_ids": [
        "reason-119-마케팅비용-2026-10"
      ],
      "links": [
        {
          "org_id": "3",
          "org_name": "마케팅본부",
          "account_code": "마케팅비용",
          "account_name": "마케팅비용",
          "sheet_type": "OPEX",
          "profit_impact": -800000,
          "plan_change": 800000,
          "cell_base_amount": 1800000,
          "cell_curr_amount": 2600000,
          "doc_ids": [
            "reason-119-마케팅비용-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_07",
      "name": "조기 개통 매출",
      "profit_impact": 500000,
      "scope": "LOCAL_ISSUE",
      "summary": "전용회선 증설 계약 조기 개통으로 회선임대 매출 증가",
      "primary_tag": "#매출_영업변동",
      "impact_nature": "시점차_이연",
      "evidence_doc_ids": [
        "reason-118-회선임대-2026-10"
      ],
      "links": [
        {
          "org_id": "2",
          "org_name": "기업사업부",
          "account_code": "회선임대",
          "account_name": "회선임대",
          "sheet_type": "REVENUE",
          "profit_impact": 500000,
          "plan_change": 500000,
          "cell_base_amount": 5200000,
          "cell_curr_amount": 5700000,
          "doc_ids": [
            "reason-118-회선임대-2026-10"
          ]
        }
      ]
    },
    {
      "cause_id": "CL_08",
      "name": "정산 이연",
      "profit_impact": 400000,
      "scope": "LOCAL_ISSUE",
      "summary": "정산 시스템 교체로 대리점 유지수수료 지급이 이연됨",
      "primary_tag": "#시점차_이연",
      "impact_nature": "시점차_이연",
      "evidence_doc_ids": [
        "reason-101-고객유지수수료-2026-10"
      ],
      "links": [
        {
          "org_id": "1",
          "org_name": "이동통신사업부",
          "account_code": "고객유지수수료",
          "account_name": "고객유지수수료",
          "sheet_type": "OPEX",
          "profit_impact": 400000,
          "plan_change": -400000,
          "cell_base_amount": 4200000,
          "cell_curr_amount": 3800000,
          "doc_ids": [
            "reason-101-고객유지수수료-2026-10"
          ]
        }
      ]
    }
  ],
  "unexplained": [
    {
      "org_id": "1",
      "org_name": "이동통신사업부",
      "account_code": "음성기본료",
      "account_name": "음성기본료",
      "sheet_type": "REVENUE",
      "profit_impact": 10000
    },
    {
      "org_id": "2",
      "org_name": "기업사업부",
      "account_code": "폰빌/인증",
      "account_name": "폰빌/인증",
      "sheet_type": "REVENUE",
      "profit_impact": -10000
    }
  ],
  "orgs": [
    {
      "id": "1",
      "name": "이동통신사업부",
      "profit_impact": 1000000
    },
    {
      "id": "2",
      "name": "기업사업부",
      "profit_impact": 3400000
    },
    {
      "id": "3",
      "name": "마케팅본부",
      "profit_impact": -6400000
    }
  ],
  "accounts": [
    {
      "id": "Biz Data",
      "name": "Biz Data",
      "profit_impact": 2000000
    },
    {
      "id": "Data기본료",
      "name": "Data기본료",
      "profit_impact": 2800000
    },
    {
      "id": "고객기변지원금",
      "name": "고객기변지원금",
      "profit_impact": -2200000
    },
    {
      "id": "고객유지수수료",
      "name": "고객유지수수료",
      "profit_impact": 400000
    },
    {
      "id": "마케팅비용",
      "name": "마케팅비용",
      "profit_impact": -800000
    },
    {
      "id": "솔루션판매용역비",
      "name": "솔루션판매용역비",
      "profit_impact": 900000
    },
    {
      "id": "일반광고비",
      "name": "일반광고비",
      "profit_impact": -1200000
    },
    {
      "id": "특수매체광고비",
      "name": "특수매체광고비",
      "profit_impact": -1200000
    },
    {
      "id": "판매촉진비",
      "name": "판매촉진비",
      "profit_impact": -3200000
    },
    {
      "id": "회선임대",
      "name": "회선임대",
      "profit_impact": 500000
    }
  ],
  "input_coverage": {
    "approved_cells": 32,
    "gap_only_cells": 0,
    "overridden_cells": 4,
    "excluded_counts": {}
  }
}
