package com.g1_3.cellsure.domain.version.service;

import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장 단위 잠금(ERD README 9장, 11/9). 승인·반려·철회·업로드·소명·검토 요청·Ping은 같은 원장 행을
 * SELECT … FOR UPDATE로 잠근 트랜잭션에서 처리한다. 버전을 다룰 때는 이걸로 그 버전의 원장을 먼저 잠근다.
 * 잠근 뒤에 버전을 읽어야 동시에 들어온 업로드의 대체 처리가 반영된 상태를 본다.
 */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class LedgerLocks {

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;

    public LedgerLocks(DocumentVersionRepository documentVersionRepository, LedgerRepository ledgerRepository) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
    }

    /** 버전이 속한 원장을 잠근다. 버전이나 원장이 없으면 404. */
    public Ledger lockOfVersion(Long documentVersionId) {
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return ledgerRepository.findByIdForUpdate(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
    }
}
