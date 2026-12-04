package com.g1_3.cellsure.domain.user.repository;

import java.util.List;
import java.util.Optional;

import jakarta.persistence.LockModeType;

import org.springframework.data.domain.Limit;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;

public interface AppUserRepository extends JpaRepository<AppUser, Long> {

    List<AppUser> findByIdGreaterThanOrderByIdAsc(long cursor, Limit limit);

    Optional<AppUser> findByOauthSubject(String oauthSubject);

    /** 역할의 활성 사용자, id 순(검토 요청 도착 알림 수신자 등) */
    List<AppUser> findByRoleAndActiveTrueOrderByIdAsc(UserRole role);

    /** 같은 사용자의 배정 변경 요청이 동시에 와도 온 순서대로 반영되도록 사용자 행을 잠근다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from AppUser u where u.id = :id")
    Optional<AppUser> findByIdForUpdate(@Param("id") Long id);

    /**
     * 역할의 사용자 행을 id 순으로 잠근다. 모든 배정 변경이 경영기획 행을 먼저 잠가 한 줄로 서므로,
     * 두 경영기획이 서로를 바꿔도 최소 인원 검사가 앞 변경을 본 뒤에 한다(API-AUTH-05, D-20).
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from AppUser u where u.role = :role order by u.id")
    List<AppUser> findByRoleForUpdate(@Param("role") UserRole role);
}
