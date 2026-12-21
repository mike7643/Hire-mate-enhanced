package com.hiremate.activity.domain;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** [관리자에게 확인 요청] 한 줄. 누가, 언제, 어느 화면에서, 무슨 오류로 눌렀는지만 담는다. */
@Entity
@Table(name = "admin_requests")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AdminRequest {

    @Id
    private UUID id;

    @Column(nullable = false)
    private UUID companyId;

    @Column(nullable = false)
    private UUID memberId;

    @Column(nullable = false, length = 20)
    private String memberRole;

    @Column(nullable = false, length = 300)
    private String page;

    @Column(length = 50)
    private String errorCode;

    @Column(length = 500)
    private String message;

    @Column(nullable = false)
    private Instant createdAt;

    public AdminRequest(UUID companyId, UUID memberId, String memberRole, String page, String errorCode,
            String message) {
        this.id = UUID.randomUUID();
        this.companyId = companyId;
        this.memberId = memberId;
        this.memberRole = memberRole;
        this.page = page;
        this.errorCode = errorCode;
        this.message = message;
        this.createdAt = Instant.now();
    }
}
