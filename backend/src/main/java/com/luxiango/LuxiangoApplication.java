package com.luxiango;

import com.luxiango.config.ChatProperties;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.scheduling.annotation.EnableScheduling;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** 后端启动入口：装配聊天配置和用于读取上游流的虚拟线程执行器。 */
@SpringBootApplication
@EnableScheduling
@EnableConfigurationProperties(ChatProperties.class)
public class LuxiangoApplication {
    public static void main(String[] args) {
        SpringApplication.run(LuxiangoApplication.class, args);
    }

    @Bean(destroyMethod = "close")
    ExecutorService streamReaders() {
        // 每条上游连接独占读取任务，避免阻塞响应线程发送心跳；容器退出时统一关闭。
        return Executors.newVirtualThreadPerTaskExecutor();
    }
}
