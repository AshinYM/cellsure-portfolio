package com.g1_3.cellsure.domain.notification.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.notification.entity.Notification;

public interface NotificationRepository extends JpaRepository<Notification, Long> {

    List<Notification> findByIdempotencyKeyIn(Collection<String> idempotencyKeys);

    /** 제출 현황의 알림 이력(API-SY-02) */
    List<Notification> findByDocumentVersionIdInOrderByIdAsc(Collection<Long> documentVersionIds);
}
