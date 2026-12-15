package com.luxiango;

import com.luxiango.common.ChatProperties;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@SpringBootApplication
@EnableConfigurationProperties(ChatProperties.class)
public class LuxiangoApplication {
    public static void main(String[] args) {
        SpringApplication.run(LuxiangoApplication.class, args);
    }

    @Bean(destroyMethod = "close")
    ExecutorService streamReaders() {
        return Executors.newVirtualThreadPerTaskExecutor();
    }
}
