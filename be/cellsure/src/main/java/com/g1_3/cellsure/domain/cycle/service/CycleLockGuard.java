package com.g1_3.cellsure.domain.cycle.service;

import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.repository.CycleLockRepository;
import com.g1_3.cellsure.domain.cycle.repository.CycleLockRepository.EarlierCycle;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 마감된 회차의 쓰기 차단(PingPong 계약 B, 11/27 PM: 집계 확정 = 실제 회차 마감·잠금).
 * 쓰기 서비스는 자기 트랜잭션 안에서 이 가드를 먼저 부른다. 회차 행을 공유 잠금하므로 마감과 엇갈리지 않는다.
 * 회차에 속하지 않는 대상(회차 없는 기준선 버전 등)은 막지 않는다. 읽기(조회·집계·내보내기)는 부르지 않는다.
 */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class CycleLockGuard {

    public static final String CLOSED = "CLOSED";
    public static final String CLOSED_MESSAGE = "마감된 회차입니다";
    public static final String CLOSED_REASON = "CYCLE_CLOSED";

    private final CycleLockRepository repository;

    public CycleLockGuard(CycleLockRepository repository) {
        this.repository = repository;
    }

    public void requireOpen(long collectionCycleId) {
        requireOpen(repository.lockStatus(collectionCycleId));
    }

    /** 업로드: 제출 대상이 없으면(기준선) 막지 않는다. */
    public void requireOpenForTarget(Long cycleTargetId) {
        if (cycleTargetId != null) {
            requireOpen(repository.lockStatusByTarget(cycleTargetId));
        }
    }

    public void requireOpenForVersion(long documentVersionId) {
        requireOpen(repository.lockStatusByVersion(documentVersionId));
    }

    public void requireOpenForReason(long gapReasonId) {
        requireOpen(repository.lockStatusByReason(gapReasonId));
    }

    /**
     * 월별 회차는 1월부터 한 달씩 진행한다(12/3 PM 가드레일 1·5). 같은 계획 연도에 앞선 달 회차가 열려 있으면
     * (예: 지난 달 승인을 철회해 다시 연 동안) 뒷달 업로드·승인·마감을 보류한다. 앞선 회차 행을 공유 잠금해
     * 앞선 달의 재개·마감과 엇갈리지 않는다. 회차가 없으면(기준선) 막지 않는다.
     */
    public void requireEarlierClosed(long collectionCycleId) {
        requireEarlierClosed(repository.lockEarlierCycles(collectionCycleId, null, null));
    }

    public void requireEarlierClosedForTarget(Long cycleTargetId) {
        if (cycleTargetId != null) {
            requireEarlierClosed(repository.lockEarlierCycles(null, cycleTargetId, null));
        }
    }

    public void requireEarlierClosedForVersion(long documentVersionId) {
        requireEarlierClosed(repository.lockEarlierCycles(null, null, documentVersionId));
    }

    private static void requireEarlierClosed(List<EarlierCycle> earlier) {
        earlier.stream().filter(c -> !CLOSED.equals(c.status())).findFirst().ifPresent(open -> {
            throw new BusinessException(ErrorCode.CONFLICT, "앞선 " + YearMonth.from(open.collectionMonth())
                    + " 회차가 아직 마감되지 않았습니다. 먼저 마감해 주세요.");
        });
    }

    public static BusinessException closed() {
        return new BusinessException(ErrorCode.CONFLICT, CLOSED_MESSAGE,
                List.of(new ErrorDetail.CycleClosed(CLOSED_REASON)));
    }

    private static void requireOpen(Optional<String> status) {
        if (status.filter(CLOSED::equals).isPresent()) {
            throw closed();
        }
    }
}
