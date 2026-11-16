package com.g1_3.cellsure.domain.user.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/**
 * 로그인 사용자(ERD app_users). 계정은 첫 Google 로그인 때 만들고(CELL-133), Google sub로 다시 찾는다.
 */
@Entity
@Table(name = "app_users")
public class AppUser {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "app_user_id")
    private Long id;

    @Column(name = "app_user_oauth_subject", nullable = false, unique = true, updatable = false)
    private String oauthSubject;

    @Column(name = "app_user_email", nullable = false)
    private String email;

    @Column(name = "app_user_display_name", nullable = false)
    private String displayName;

    @Enumerated(EnumType.STRING)
    @Column(name = "app_user_role", nullable = false)
    private UserRole role;

    @Column(name = "app_user_active", nullable = false)
    private boolean active;

    @Column(name = "app_user_created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Column(name = "app_user_updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    @Version
    @Column(name = "app_user_row_version", nullable = false)
    private int rowVersion;

    protected AppUser() {
    }

    /** 첫 Google 로그인으로 계정을 만든다. 역할은 호출하는 쪽이 정한다(기본 UNASSIGNED). */
    public static AppUser signUp(String oauthSubject, String email, String displayName, UserRole role,
            OffsetDateTime now) {
        AppUser user = new AppUser();
        user.oauthSubject = oauthSubject;
        user.email = email;
        user.displayName = displayName;
        user.role = role;
        user.active = true;
        user.createdAt = now;
        user.updatedAt = now;
        return user;
    }

    /** 역할이 같으면 아무것도 바꾸지 않는다(row_version도 그대로). */
    public void changeRole(UserRole newRole, OffsetDateTime now) {
        if (role == newRole) {
            return;
        }
        role = newRole;
        updatedAt = now;
    }

    public boolean isPlanner() {
        return role == UserRole.PLANNER;
    }

    public Long getId() {
        return id;
    }

    public String getEmail() {
        return email;
    }

    public String getDisplayName() {
        return displayName;
    }

    public UserRole getRole() {
        return role;
    }

    public boolean isActive() {
        return active;
    }

    public OffsetDateTime getCreatedAt() {
        return createdAt;
    }

    public OffsetDateTime getUpdatedAt() {
        return updatedAt;
    }

    public int getRowVersion() {
        return rowVersion;
    }
}
