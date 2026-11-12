package com.g1_3.cellsure.domain.reason.service;

import static java.util.stream.Collectors.groupingBy;

import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.reason.dto.GapReasonResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonGapResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonRevisionResponse;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonGap;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.repository.ReasonCellQueryRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonGapRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonRevisionRepository;

/**
 * 소명 묶음의 개정·현재 연결 셀·계정별 금액을 모은다. 소명 수와 관계없이 테이블마다 한 번씩만 읽는다.
 * 현재 연결 셀은 가장 최근 원문 개정의 연결이다. 정리본(PLANNING)은 셀 연결을 바꾸지 않는다.
 */
@Component
public class ReasonViewAssembler {

    private final ReasonRevisionRepository reasonRevisionRepository;
    private final ReasonGapRepository reasonGapRepository;
    private final ReasonCellQueryRepository reasonCellQueryRepository;

    public ReasonViewAssembler(ReasonRevisionRepository reasonRevisionRepository,
            ReasonGapRepository reasonGapRepository, ReasonCellQueryRepository reasonCellQueryRepository) {
        this.reasonRevisionRepository = reasonRevisionRepository;
        this.reasonGapRepository = reasonGapRepository;
        this.reasonCellQueryRepository = reasonCellQueryRepository;
    }

    public List<ReasonView> views(List<GapReason> reasons) {
        if (reasons.isEmpty()) {
            return List.of();
        }
        Map<Long, List<ReasonRevision>> revisionsByReason = revisionsOf(reasons);
        Map<Long, List<ReasonGap>> linksByReason = currentLinks(revisionsByReason);
        Map<Long, ReasonCell> cellsById = reasonCellQueryRepository.findCells(linksByReason.values().stream()
                        .flatMap(List::stream).map(ReasonGap::getGapCellId).collect(Collectors.toSet()))
                .stream().collect(Collectors.toMap(ReasonCell::gapCellId, Function.identity()));

        return reasons.stream().map(reason -> {
            List<ReasonGap> links = linksByReason.getOrDefault(reason.getId(), List.of());
            List<ReasonCell> cells = links.stream().map(link -> cellsById.get(link.getGapCellId()))
                    .filter(Objects::nonNull).toList();
            return new ReasonView(
                    GapReasonResponse.from(reason),
                    revisionsByReason.getOrDefault(reason.getId(), List.of()).stream()
                            .map(ReasonRevisionResponse::from).toList(),
                    links.stream().map(ReasonGapResponse::from).toList(),
                    AccountAmountSummary.summarize(cells));
        }).toList();
    }

    /** 다른 소명이 지금 연결하고 있는 갭 셀. 한 셀 다중 소명 검사에 쓴다. */
    public Set<Long> linkedCellIds(List<GapReason> reasons) {
        if (reasons.isEmpty()) {
            return Set.of();
        }
        return currentLinks(revisionsOf(reasons)).values().stream()
                .flatMap(List::stream).map(ReasonGap::getGapCellId).collect(Collectors.toSet());
    }

    private Map<Long, List<ReasonRevision>> revisionsOf(List<GapReason> reasons) {
        return reasonRevisionRepository.findByGapReasonIdInOrderByGapReasonIdAscRevisionNoAsc(
                reasons.stream().map(GapReason::getId).toList())
                .stream().collect(groupingBy(ReasonRevision::getGapReasonId));
    }

    private Map<Long, List<ReasonGap>> currentLinks(Map<Long, List<ReasonRevision>> revisionsByReason) {
        Map<Long, Long> currentRevisionByReason = revisionsByReason.entrySet().stream()
                .flatMap(entry -> latestOriginal(entry.getValue())
                        .map(revision -> Map.entry(entry.getKey(), revision.getId())).stream())
                .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));
        if (currentRevisionByReason.isEmpty()) {
            return Map.of();
        }
        Map<Long, Long> reasonByRevision = currentRevisionByReason.entrySet().stream()
                .collect(Collectors.toMap(Map.Entry::getValue, Map.Entry::getKey));
        return reasonGapRepository.findByReasonRevisionIdInOrderByIdAsc(reasonByRevision.keySet()).stream()
                .collect(groupingBy(link -> reasonByRevision.get(link.getReasonRevisionId())));
    }

    private static Optional<ReasonRevision> latestOriginal(List<ReasonRevision> revisions) {
        return revisions.stream().filter(ReasonRevision::isOriginal)
                .max(Comparator.comparingInt(ReasonRevision::getRevisionNo));
    }
}
