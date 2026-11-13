package com.g1_3.cellsure.global.auth;

import org.springframework.security.oauth2.client.oidc.userinfo.OidcUserRequest;
import org.springframework.security.oauth2.client.oidc.userinfo.OidcUserService;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.oidc.user.OidcUser;
import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.service.SignInService;
import com.g1_3.cellsure.domain.user.service.SignInService.GoogleAccount;

/** Google이 검증한 ID 토큰(서명·state·nonce는 Spring Security가 확인)으로 app_users를 찾거나 만든다. */
@Component
public class GoogleOidcUserService extends OidcUserService {

    private final SignInService signInService;

    public GoogleOidcUserService(SignInService signInService) {
        this.signInService = signInService;
    }

    @Override
    public OidcUser loadUser(OidcUserRequest userRequest) {
        OidcUser google = super.loadUser(userRequest);
        if (google.getEmail() == null) {
            throw new OAuth2AuthenticationException(new OAuth2Error("missing_email", "이메일 동의가 필요합니다.", null));
        }
        AppUser user = signInService.signIn(new GoogleAccount(google.getSubject(), google.getEmail(),
                Boolean.TRUE.equals(google.getEmailVerified()), google.getFullName()));
        return new CellsureOidcUser(user.getId(), google.getAuthorities(), google.getIdToken(), google.getUserInfo());
    }
}
