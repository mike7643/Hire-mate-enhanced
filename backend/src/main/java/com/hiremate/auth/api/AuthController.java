package com.hiremate.auth.api;

import com.hiremate.auth.AuthAccess;
import com.hiremate.auth.MemberPrincipal;
import com.hiremate.auth.application.LoginAttempts;
import com.hiremate.auth.application.RegistrationService;
import com.hiremate.global.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final RegistrationService registrations;
    private final AuthenticationManager authenticationManager;
    private final SessionAuthenticationStrategy sessionStrategy;
    private final SecurityContextRepository contexts;
    private final AuthAccess access;
    private final LoginAttempts attempts;

    public AuthController(RegistrationService registrations, AuthenticationManager authenticationManager,
            SessionAuthenticationStrategy sessionStrategy, SecurityContextRepository contexts, AuthAccess access,
            LoginAttempts attempts) {
        this.registrations = registrations;
        this.authenticationManager = authenticationManager;
        this.sessionStrategy = sessionStrategy;
        this.contexts = contexts;
        this.access = access;
        this.attempts = attempts;
    }

    @GetMapping("/csrf")
    public CsrfResponse csrf(CsrfToken token) {
        return new CsrfResponse(token.getToken(), token.getHeaderName(), token.getParameterName());
    }

    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.CREATED)
    public MemberResponse signup(@Valid @RequestBody SignupRequest request) {
        return MemberResponse.from(registrations.register(
                request.companyName(), request.name(), request.email(), request.password()));
    }

    /**
     * 틀리면 계정이 있든 없든 같은 401(INVALID_CREDENTIALS)이다. 같은 이메일을 같은 IP에서 5번 틀리면 15분 동안
     * 429(LOGIN_LOCKED)이고, 그동안은 비밀번호가 맞아도 들어가지 못한다.
     */
    @PostMapping("/login")
    public MemberResponse login(@Valid @RequestBody LoginRequest input, HttpServletRequest request,
            HttpServletResponse response) {
        if (!attempts.allow(input.email(), request.getRemoteAddr())) {
            throw new ApiException(HttpStatus.TOO_MANY_REQUESTS, "LOGIN_LOCKED", "Too many failed logins.");
        }
        Authentication authentication;
        try {
            authentication = authenticationManager.authenticate(
                    UsernamePasswordAuthenticationToken.unauthenticated(input.email(), input.password()));
        } catch (AuthenticationException exception) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_CREDENTIALS", "Invalid credentials.");
        }
        attempts.reset(input.email(), request.getRemoteAddr());
        sessionStrategy.onAuthentication(authentication, request, response);
        SecurityContext context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(authentication);
        SecurityContextHolder.setContext(context);
        contexts.saveContext(context, request, response);
        return MemberResponse.from((MemberPrincipal) authentication.getPrincipal());
    }

    @GetMapping("/me")
    public MemberResponse me() {
        return MemberResponse.from(access.currentMember());
    }
}
