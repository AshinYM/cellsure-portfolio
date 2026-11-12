package com.g1_3.cellsure.domain.version.repository;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;

public interface DocumentVersionRepository extends JpaRepository<DocumentVersion, Long> {

    Optional<DocumentVersion> findTopByLedgerIdOrderByVersionNoDesc(Long ledgerId);

    List<DocumentVersion> findByLedgerIdOrderByVersionNoAsc(Long ledgerId);
}
