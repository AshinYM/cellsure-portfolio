package com.g1_3.cellsure.domain.user.repository;

import java.util.Collection;
import java.util.List;

import org.springframework.data.domain.Limit;
import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.user.entity.Organization;

public interface OrganizationRepository extends JpaRepository<Organization, Long> {

    List<Organization> findByIdGreaterThanOrderByIdAsc(long cursor, Limit limit);

    List<Organization> findByIdInAndIdGreaterThanOrderByIdAsc(Collection<Long> ids, long cursor, Limit limit);
}
