package com.g1_3.cellsure.domain.cycle.service;

import java.util.List;
import java.util.Set;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.response.CursorPage;

/** 회차 선택 목록(API-SY-01). 경영기획은 전체, 조직 담당자는 자기 조직이 제출 대상인 회차만 본다. */
@Service
@Transactional(readOnly = true)
public class CycleService {

    private final CycleQueryRepository cycleQueryRepository;
    private final VersionAccessService versionAccessService;

    public CycleService(CycleQueryRepository cycleQueryRepository, VersionAccessService versionAccessService) {
        this.cycleQueryRepository = cycleQueryRepository;
        this.versionAccessService = versionAccessService;
    }

    public CursorPage<CycleResponse> list(long actorId, Long cursor, Integer pageSize) {
        CursorPage.fetchLimit(pageSize);
        Set<Long> visible = versionAccessService.visibleOrganizationIds(actorId).orElse(null);
        List<CycleResponse> fetched = cycleQueryRepository.findCycles(visible, cursor,
                pageSize == null ? null : pageSize + 1);
        return CursorPage.of(fetched, pageSize, CycleResponse::collectionCycleId);
    }
}
