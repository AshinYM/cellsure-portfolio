package com.g1_3.cellsure.domain.cycle.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.Year;
import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.PlanningYearOpenRequest;
import com.g1_3.cellsure.domain.cycle.dto.PlanningYearResponse;
import com.g1_3.cellsure.domain.cycle.repository.PlanningYearRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/**
 * API-SY-07 계획연도 개설(12/3 Infra 제안, PM 위임 결정). 새 연도가 필요할 때마다 DB를 직접 고치던 일을 경영기획 업무로 옮긴다.
 * 활성 TEAM 조직마다 첨부1 원장, 1~12월 미개시 회차, 제출 대상을 만들고 감사 기록을 남긴다. 이미 있는 것은 건드리지 않고
 * 빠진 것만 채우며(SQL로 넣은 연도 포함), 새로 만들 것이 하나도 없으면 409다.
 * 개설 뒤에는 회차 규칙을 그대로 따른다: 그해 원장의 계획 기준선이 모두 승인되면 1월이 열리고, 마감하면 다음 달이 열린다.
 * 받는 연도는 서버 시각 기준 올해와 다음 해뿐이다(12/3 Infra 확인 뒤 결정). 지난 해를 열면 남은 달이 미개시로 들어가
 * 진행 중이던 회차 마감을 막을 수 있어서다. 지난 해 이력 등록은 D-14 미결로 따로 정한다.
 */
@Service
public class PlanningYearService {

    private final PlanningYearRepository repository;
    private final UserQueryService userQueryService;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public PlanningYearService(PlanningYearRepository repository, UserQueryService userQueryService,
            JsonMapper jsonMapper, Clock clock) {
        this.repository = repository;
        this.userQueryService = userQueryService;
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    @Transactional
    public PlanningYearResponse open(long actorId, PlanningYearOpenRequest request) {
        userQueryService.requirePlanner(actorId);
        Integer year = request == null ? null : request.planningYear();
        int thisYear = Year.now(clock).getValue();
        if (year == null || year < thisYear || year > thisYear + 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "planning_year는 올해(" + thisYear + ")나 다음 해(" + (thisYear + 1) + ")만 개설할 수 있습니다.");
        }
        repository.lockYear(year);
        if (!repository.hasGapPolicy()) {
            throw new BusinessException(ErrorCode.CONFLICT, "갭 기준이 없어 회차를 만들 수 없습니다. 갭 기준을 먼저 설정해 주세요.");
        }
        if (!repository.hasFullReviewTemplate()) {
            throw new BusinessException(ErrorCode.CONFLICT, "첨부1 양식이 없어 원장을 만들 수 없습니다.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        int ledgers = repository.insertLedgers(year, now);
        int cycles = repository.insertCycles(year, now);
        int targets = repository.insertTargets(year);
        if (ledgers + cycles + targets == 0) {
            throw new BusinessException(ErrorCode.CONFLICT, "이미 개설된 계획연도입니다.");
        }
        Map<String, Object> detail = new LinkedHashMap<>();
        detail.put("ledgers_created", ledgers);
        detail.put("cycles_created", cycles);
        detail.put("cycle_targets_created", targets);
        repository.insertAudit(actorId, year, jsonMapper.writeValueAsString(detail), now);
        return new PlanningYearResponse(year, ledgers, cycles, targets);
    }
}
