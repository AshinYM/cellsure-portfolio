package com.g1_3.cellsure.domain.version.repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.domain.Limit;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.g1_3.cellsure.domain.version.entity.ReviewAction;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;

public interface ReviewEventRepository extends JpaRepository<ReviewEvent, Long> {

    List<ReviewEvent> findByDocumentVersionIdInOrderByIdAsc(Collection<Long> documentVersionIds);

    List<ReviewEvent> findByDocumentVersionIdOrderByIdAsc(Long documentVersionId);

    boolean existsByRevokedReviewEventId(Long revokedReviewEventId);

    boolean existsByDocumentVersionIdAndAction(Long documentVersionId, ReviewAction action);

    /**
     * 이전 달 최종 승인(12/2 PM 결정): 새 제출 회차보다 앞선 마감 회차 중 가장 최근 달에서, 철회되지 않은 마지막 승인.
     * 마감 전(재개 포함)인 회차의 승인은 보지 않는다. 없으면 비어 있다.
     */
    @Query(value = """
            select e.review_event_id
            from review_events e
            join document_versions v on v.document_version_id = e.document_version_id
            join cycle_targets t on t.cycle_target_id = v.cycle_target_id
            join collection_cycles c on c.collection_cycle_id = t.collection_cycle_id
            where v.ledger_id = :ledgerId
              and e.review_event_action = 'APPROVE'
              and c.collection_cycle_status = 'CLOSED'
              and c.collection_cycle_collection_month < (
                  select nc.collection_cycle_collection_month
                  from cycle_targets nt join collection_cycles nc on nc.collection_cycle_id = nt.collection_cycle_id
                  where nt.cycle_target_id = :cycleTargetId)
              and not exists (select 1 from review_events r where r.revoked_review_event_id = e.review_event_id)
            order by c.collection_cycle_collection_month desc, e.review_event_id desc
            limit 1
            """, nativeQuery = true)
    Optional<Long> findPreviousMonthFinalApproval(@Param("ledgerId") Long ledgerId,
            @Param("cycleTargetId") Long cycleTargetId);

    /** 원장의 승인 사건을 최신순으로. cursor가 있으면 그보다 오래된 것만 읽는다. */
    @Query("""
            select e from ReviewEvent e
            where e.action = :action
              and e.documentVersionId in (select v.id from DocumentVersion v where v.ledgerId = :ledgerId)
              and (:cursor is null or e.id < :cursor)
            order by e.id desc
            """)
    List<ReviewEvent> findLedgerEvents(@Param("ledgerId") Long ledgerId, @Param("action") ReviewAction action,
            @Param("cursor") Long cursor, Limit limit);
}
