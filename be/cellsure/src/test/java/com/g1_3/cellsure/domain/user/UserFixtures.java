package com.g1_3.cellsure.domain.user;

import java.time.OffsetDateTime;

import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.Organization;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;

/** 사용자·조직 엔티티는 운영 코드에서 만들지 않으므로(로그인·조직 등록이 만든다) 테스트에서 직접 채운다. */
final class UserFixtures {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");

    private UserFixtures() {
    }

    static AppUser user(long id, UserRole role, boolean active, int rowVersion) {
        AppUser user = BeanUtils.instantiateClass(AppUser.class);
        ReflectionTestUtils.setField(user, "id", id);
        ReflectionTestUtils.setField(user, "email", "user" + id + "@example.com");
        ReflectionTestUtils.setField(user, "displayName", "사용자" + id);
        ReflectionTestUtils.setField(user, "role", role);
        ReflectionTestUtils.setField(user, "active", active);
        ReflectionTestUtils.setField(user, "createdAt", AT);
        ReflectionTestUtils.setField(user, "updatedAt", AT);
        ReflectionTestUtils.setField(user, "rowVersion", rowVersion);
        return user;
    }

    static Organization organization(long id) {
        Organization organization = BeanUtils.instantiateClass(Organization.class);
        ReflectionTestUtils.setField(organization, "id", id);
        ReflectionTestUtils.setField(organization, "key", "ORG-" + id);
        ReflectionTestUtils.setField(organization, "kind", "TEAM");
        ReflectionTestUtils.setField(organization, "name", "조직" + id);
        ReflectionTestUtils.setField(organization, "active", true);
        ReflectionTestUtils.setField(organization, "createdAt", AT);
        ReflectionTestUtils.setField(organization, "updatedAt", AT);
        ReflectionTestUtils.setField(organization, "rowVersion", 1);
        return organization;
    }

    static OrganizationMember membership(long id, long organizationId, long appUserId,
            MemberResponsibility responsibility, boolean active, int rowVersion) {
        OrganizationMember member = OrganizationMember.create(organizationId, appUserId, responsibility, active, AT);
        ReflectionTestUtils.setField(member, "id", id);
        ReflectionTestUtils.setField(member, "rowVersion", rowVersion);
        return member;
    }
}
