package com.hiremate.global.error;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.sql.SQLException;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.ProblemDetail;

class ApiExceptionHandlerTests {

    private final ApiExceptionHandler handler = new ApiExceptionHandler();

    @Test
    @DisplayName("유일 제약 위반은 409 DUPLICATE_REQUEST로 알린다")
    void reportsUniqueViolationsAsConflict() {
        var violation = new DataIntegrityViolationException("duplicate",
                new IllegalStateException(new SQLException("duplicate key value", "23505")));

        ProblemDetail problem = handler.handleDuplicate(violation);

        assertThat(problem.getStatus()).isEqualTo(409);
        assertThat(problem.getProperties()).containsEntry("code", "DUPLICATE_REQUEST");
    }

    @Test
    @DisplayName("다른 제약 위반은 코드 오류라 그대로 던진다")
    void rethrowsOtherViolations() {
        var violation = new DataIntegrityViolationException("null value",
                new SQLException("null value in column", "23502"));

        assertThatThrownBy(() -> handler.handleDuplicate(violation)).isSameAs(violation);
    }
}
