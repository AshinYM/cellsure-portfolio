package com.g1_3.cellsure.domain.user.repository;

import java.util.Collection;
import java.util.List;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Limit;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.g1_3.cellsure.domain.user.entity.Organization;

public interface OrganizationRepository extends JpaRepository<Organization, Long> {

    List<Organization> findByIdGreaterThanOrderByIdAsc(long cursor, Limit limit);

    List<Organization> findByIdInAndIdGreaterThanOrderByIdAsc(Collection<Long> ids, long cursor, Limit limit);

    /**
     * 배정을 바꿀 조직 행을 id 순으로 잠근다. 같은 조직의 정·부 자리를 두 요청이 동시에 채우려 하면
     * 뒤 요청은 앞 요청이 끝난 뒤에 저장 후 상태를 검사한다(API-AUTH-05, FN-SY-01).
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select o from Organization o where o.id in :ids order by o.id")
    List<Organization> findAllByIdForUpdate(@Param("ids") Collection<Long> ids);
}
