package com.hiremate.apply.domain;

import jakarta.persistence.LockModeType;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;

public interface ApplicationReadingRepository extends JpaRepository<ApplicationReading, UUID> {

    Optional<ApplicationReading> findByIdAndPostingId(UUID id, UUID postingId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select r from ApplicationReading r where r.id = ?1")
    Optional<ApplicationReading> findLockedById(UUID id);

    List<ApplicationReading> findByPostingId(UUID postingId);

    @Modifying
    @Query("delete from ApplicationReading r where r.startedAt < ?1")
    int deleteStartedBefore(Instant before);
}
