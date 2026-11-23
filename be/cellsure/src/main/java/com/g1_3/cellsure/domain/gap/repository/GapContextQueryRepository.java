package com.g1_3.cellsure.domain.gap.repository;

import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;

/**
 * 갭 계산에 필요한 회차 정책과 확인 필요 칸을 읽기만 한다.
 * gap_policies·collection_cycles(설정·회차)와 parse_issues(파싱 검증)는 다른 작업 소관이라 엔티티를 만들지 않는다.
 * SQL은 resources/mapper/gap/GapContextQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface GapContextQueryRepository {

    /** 갭 기준은 월 수집 회차 단위로 적용한다(FR-M2-11). 버전이 귀속된 회차의 정책을 읽는다. */
    Optional<GapPolicyResponse> findPolicyForCycleTarget(@Param("cycleTargetId") Long cycleTargetId);

    /** 회차에 걸린 정책 */
    Optional<GapPolicyResponse> findPolicyForCycle(@Param("collectionCycleId") Long collectionCycleId);

    List<ParseIssueResponse> findIssues(@Param("parseRunId") Long parseRunId);
}
