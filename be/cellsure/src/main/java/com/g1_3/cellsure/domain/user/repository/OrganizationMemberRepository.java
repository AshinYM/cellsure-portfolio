package com.g1_3.cellsure.domain.user.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.user.entity.OrganizationMember;

public interface OrganizationMemberRepository extends JpaRepository<OrganizationMember, Long> {

    List<OrganizationMember> findByAppUserIdOrderByIdAsc(Long appUserId);

    List<OrganizationMember> findByAppUserIdInOrderByIdAsc(Collection<Long> appUserIds);

    List<OrganizationMember> findByAppUserIdAndActiveTrue(Long appUserId);
}
