<script setup lang="ts">
import { computed } from 'vue';
import { callDetails } from '../utils/usage';
const props = defineProps<{ stats: Record<string, unknown> }>();
const rows = computed(() => callDetails(props.stats));
</script>

<template>
  <el-popover placement="left" :width="390" trigger="click">
    <template #reference><el-button link type="primary">调用明细</el-button></template>
    <p class="subtitle" style="margin:0 0 12px">模型调用：{{ stats.model_calls ?? '未报告' }} 次；工具执行：{{ stats.tool_calls ?? '未报告' }} 次</p>
    <el-table :data="rows" size="small" empty-text="暂无已报告的工具或 API 调用">
      <el-table-column prop="category" label="类型" width="90" />
      <el-table-column prop="name" label="工具 / 接口" />
      <el-table-column prop="count" label="次数" width="65" />
    </el-table>
    <p class="subtitle">腾讯 API 按实际请求尝试计数，包含失败与取消；与外层工具执行次数分别统计。</p>
  </el-popover>
</template>
