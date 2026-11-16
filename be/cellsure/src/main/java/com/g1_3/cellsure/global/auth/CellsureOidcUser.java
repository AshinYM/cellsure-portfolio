package com.g1_3.cellsure.global.auth;

import java.util.Collection;

import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.security.oauth2.core.oidc.OidcUserInfo;
import org.springframework.security.oauth2.core.oidc.user.DefaultOidcUser;

/** Google OIDC 사용자에 우리 app_user_id를 붙인 세션 주체. 세션에 직렬화되어 저장된다. */
public class CellsureOidcUser extends DefaultOidcUser implements AuthenticatedUser {

    private final long appUserId;

    public CellsureOidcUser(long appUserId, Collection<? extends GrantedAuthority> authorities, OidcIdToken idToken,
            OidcUserInfo userInfo) {
        super(authorities, idToken, userInfo);
        this.appUserId = appUserId;
    }

    @Override
    public long appUserId() {
        return appUserId;
    }
}
