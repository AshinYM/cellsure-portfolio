package com.g1_3.cellsure.domain.audit.repository;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;

public interface AuditEventRepository extends JpaRepository<AuditEvent, Long> {
}
