package com.g1_3.cellsure.domain.user.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.user.entity.OrganizationMember;

public interface OrganizationMemberRepository extends JpaRepository<OrganizationMember, Long> {

    List<OrganizationMember> findByAppUserIdOrderByIdAsc(Long appUserId);

    List<OrganizationMember> findByAppUserIdInOrderByIdAsc(Collection<Long> appUserIds);

    List<OrganizationMember> findByAppUserIdAndActiveTrue(Long appUserId);

    /** 그 조직에 활성 배정됐는지(소명·검토 요청 권한). 목록을 읽지 않고 있는지만 묻는다. */
    boolean existsByAppUserIdAndOrganizationIdAndActiveTrue(Long appUserId, Long organizationId);

    /** Ping·알림 수신자: 그 조직의 활성 배정 중 Ping 수신을 켠 책임 정·부 */
    List<OrganizationMember> findByOrganizationIdAndActiveTrueAndReceivePingTrueOrderByIdAsc(Long organizationId);

    List<OrganizationMember> findByOrganizationIdInOrderByIdAsc(Collection<Long> organizationIds);
}
