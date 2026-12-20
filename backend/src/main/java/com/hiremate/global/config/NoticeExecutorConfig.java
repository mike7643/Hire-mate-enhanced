package com.hiremate.global.config;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 안내 메일을 요청 뒤에서 보내는 실행기. 발송 하나에 가상 스레드 하나다. */
@Configuration
public class NoticeExecutorConfig {

    @Bean(destroyMethod = "close")
    public ExecutorService noticeExecutor() {
        return Executors.newVirtualThreadPerTaskExecutor();
    }
}
