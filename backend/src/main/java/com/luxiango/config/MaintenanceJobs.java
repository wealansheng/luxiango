package com.luxiango.config;

import com.luxiango.common.CallUsage;
import com.luxiango.mapper.ConversationMapper;
import com.luxiango.mapper.Db;
import com.luxiango.mapper.OperationsMapper;
import com.luxiango.service.Sessions;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * 后台维护任务：
 * <ol>
 *   <li>每 5 秒把 Agent 写入 Redis 的用量快照幂等写入 MySQL；</li>
 *   <li>标记超时未回传用量的请求，并把超过 3 分钟仍标记为执行中的请求收敛为中断；</li>
 *   <li>每天凌晨 4 点按保留策略分批清理过期会话、请求和日志。</li>
 * </ol>
 */
@Component
public class MaintenanceJobs {
    private final OperationsMapper mapper;
    private final ConversationMapper conversations;
    private final Sessions sessions;

    public MaintenanceJobs(OperationsMapper mapper, ConversationMapper conversations, Sessions sessions) {
        this.mapper = mapper;
        this.conversations = conversations;
        this.sessions = sessions;
    }

    @Scheduled(fixedDelay = 5000, initialDelay = 5000)
    public void usage() {
        for (var row : mapper.pendingUsage()) {
            String id = (String) row.get("id");
            String value = sessions.redis().opsForValue().get("lx:usage:" + id);
            if (value == null) {
                continue;
            }
            try {
                var report = mapper.object(value);
                boolean reported = Db.flag(report.get("token_reported"));
                Long tokens = reported && report.get("total_token") instanceof Number n ? n.longValue() : null;
                String model = String.valueOf(report.getOrDefault("model", ""));
                // 负数 token 或超长模型名视为无效快照，不写入数据库。
                if (tokens != null && tokens < 0 || model.length() > 120) {
                    continue;
                }

                // 只有 CallUsage 校验通过（工具/地图总数与明细一致）才落库，避免写入伪造或损坏统计。
                mapper.usage(id, tokens, model, reported, Db.flag(report.get("partial")), CallUsage.from(report));
                sessions.redis().delete("lx:usage:" + id);
            } catch (IllegalArgumentException | ClassCastException ignored) {
                // 非法用量快照不生成虚假数据；保留 Redis 中原始值便于排查或过期清理。
            }
        }
        mapper.expireUsage();

        // 服务重启等情况可能留下 streaming 请求；会话锁不存在时说明执行已中断，收敛状态。
        for (var execution : conversations.staleExecutions()) {
            if (!Boolean.TRUE.equals(sessions.redis().hasKey("lx:chat:lock:" + execution.get("conversation_id")))) {
                conversations.interruptStale((String) execution.get("id"));
            }
        }
    }

    @Scheduled(cron = "0 0 4 * * *", zone = "Asia/Shanghai")
    public void retention() {
        // 分批删除，单条语句最多 1000 行，避免长时间持锁。
        for (String resource : List.of("turns", "requests", "conversations", "logs")) {
            for (int batch = 0; batch < 1000 && mapper.purge(resource) == 1000; batch++) {
                // 每次 purge 都是独立语句，循环继续处理下一批。
            }
        }
    }
}
