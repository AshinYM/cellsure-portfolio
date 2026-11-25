package com.g1_3.cellsure.domain.user.service;

import java.time.Clock;
import java.time.OffsetDateTime;

import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 경영기획이 역할 미지정 사용자를 삭제한다(API-AUTH-07, FR-M8-08, 11/25 PM 결정).
 * - 역할이 지정된 사용자는 지우지 않는다(역할을 먼저 UNASSIGNED로 바꿔야 한다)
 * - 배정(비활성 포함)·업로드·소명·판단·감사 행위자 등 FK로 참조하는 행이 있으면 FK 위반을 CONFLICT로 바꾼다.
 *   감사 기록의 대상 칸(audit_event_target_key)은 FK가 아니라 막지 않는다(PM 확인)
 * - 감사 기록에는 행위자와 대상 ID만 남긴다(이메일·표시명 없음)
 * 삭제된 사람이 같은 Google 계정으로 다시 로그인하면 새 UNASSIGNED 계정이 생긴다(PM 확인, 의도한 동작).
 */
@Service
public class UserDeletionService {

    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_ACTION = "USER_DELETED";
    static final String AUDIT_TARGET_TYPE = "APP_USER";

    private final UserQueryService userQueryService;
    private final AppUserRepository appUserRepository;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;

    public UserDeletionService(UserQueryService userQueryService, AppUserRepository appUserRepository,
            AuditEventRepository auditEventRepository, Clock clock) {
        this.userQueryService = userQueryService;
        this.appUserRepository = appUserRepository;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
    }

    @Transactional
    public long delete(long actorId, long targetUserId) {
        userQueryService.requirePlanner(actorId);
        AppUser target = appUserRepository.findByIdForUpdate(targetUserId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (target.getRole() != UserRole.UNASSIGNED) {
            throw new BusinessException(ErrorCode.CONFLICT, "역할이 지정된 사용자는 삭제할 수 없습니다.");
        }
        try {
            appUserRepository.delete(target);
            // 감사 기록보다 먼저 반영해 FK 위반을 여기서 잡는다. 위반 뒤에는 트랜잭션이 중단되어 더 쓸 수 없다.
            appUserRepository.flush();
        } catch (DataIntegrityViolationException e) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "배정·업로드·소명 등 이 사용자를 참조하는 자료가 있어 삭제할 수 없습니다.");
        }
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_ACTION, AUDIT_TARGET_TYPE,
                String.valueOf(targetUserId), OffsetDateTime.now(clock)));
        return targetUserId;
    }
}
