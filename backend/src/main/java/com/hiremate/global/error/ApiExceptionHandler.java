package com.hiremate.global.error;

import com.hiremate.global.ApiException;
import com.hiremate.global.ProblemResponses;
import java.sql.SQLException;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class ApiExceptionHandler {

    /** PostgreSQL의 unique_violation. */
    private static final String UNIQUE_VIOLATION = "23505";

    @ExceptionHandler(ApiException.class)
    ProblemDetail handleApiException(ApiException exception) {
        return ProblemResponses.problem(exception.status(), exception.code(), exception.getMessage());
    }

    @ExceptionHandler(OptimisticLockingFailureException.class)
    ProblemDetail handleConcurrentUpdate(OptimisticLockingFailureException exception) {
        return ProblemResponses.problem(HttpStatus.CONFLICT, "UPDATE_CONFLICT", "Reload the latest record.");
    }

    /**
     * 같은 요청이 동시에 들어와 유일 제약에 걸렸다. 먼저 들어온 요청이 이미 처리했으므로 500 대신 409로 알린다.
     * 다른 제약 위반(null, 외래 키)은 코드 오류라 그대로 500이다.
     */
    @ExceptionHandler(DataIntegrityViolationException.class)
    ProblemDetail handleDuplicate(DataIntegrityViolationException exception) {
        for (Throwable cause = exception; cause != null; cause = cause.getCause()) {
            if (cause instanceof SQLException sql && UNIQUE_VIOLATION.equals(sql.getSQLState())) {
                return ProblemResponses.problem(HttpStatus.CONFLICT, "DUPLICATE_REQUEST",
                        "The same request was already processed.");
            }
        }
        throw exception;
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
    ProblemDetail handleInvalidInput(Exception exception) {
        return ProblemResponses.problem(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Check the request values.");
    }
}
