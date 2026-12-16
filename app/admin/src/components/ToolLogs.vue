<script setup lang="ts">
import { computed } from 'vue';
import { toolNames } from '../usage-view';

const props = defineProps<{ logs?: Record<string, any>[] }>();
const rows = computed(() => Array.isArray(props.logs) ? props.logs : []);
const statusLabels: Record<string, string> = { ok: '成功', error: '失败', invalid_arguments: '参数无效', skipped: '已跳过' };
function label(status: string) { return statusLabels[status] || status || '未知'; }
function tagType(status: string) { return status === 'ok' ? 'success' : status === 'error' ? 'danger' : 'info'; }
</script>

<template>
  <div v-if="rows.length" class="tool-logs">
    <div v-for="(log, index) in rows" :key="index" class="tool-log">
      <div class="tool-log-head">
        <span class="tool-log-index">#{{ index + 1 }}</span>
        <el-tag size="small" effect="plain">{{ toolNames[log.name] || log.name }}</el-tag>
        <el-tag size="small" :type="tagType(log.status)" effect="plain">{{ label(log.status) }}</el-tag>
        <span v-if="log.error_code" class="mono muted">{{ log.error_code }}</span>
        <span class="muted">{{ log.duration_ms ?? 0 }} ms</span>
      </div>
      <div v-if="log.args" class="tool-log-line">
        <span class="tool-log-label">参数</span>
        <pre class="detail-json">{{ log.args }}</pre>
      </div>
      <div v-if="log.result" class="tool-log-line">
        <span class="tool-log-label">结果</span>
        <pre class="detail-json">{{ log.result }}</pre>
      </div>
    </div>
  </div>
</template>
