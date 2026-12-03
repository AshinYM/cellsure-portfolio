package com.g1_3.cellsure.domain.audit.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;

public interface AuditEventRepository extends JpaRepository<AuditEvent, Long> {

    List<AuditEvent> findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc(String action, String targetType,
            Collection<String> targetKeys);

    List<AuditEvent> findByActionInOrderByIdAsc(Collection<String> actions);
}
