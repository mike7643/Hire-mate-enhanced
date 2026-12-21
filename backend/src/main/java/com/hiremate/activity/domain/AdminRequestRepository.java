package com.hiremate.activity.domain;

import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AdminRequestRepository extends JpaRepository<AdminRequest, UUID> {
}
