<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Search, Refresh } from '@element-plus/icons-vue';
import { api } from '../api';
import { useAuth } from '../store';
import { display } from '../utils/format';
import UsageDetails from '../components/UsageDetails.vue';
import ToolLogs from '../components/ToolLogs.vue';
import { serviceStatusLabels, tencentEndpoints } from '../constants/usage';

// 运营监控页按路由资源复用：系统概览、会话记录、用量统计、请求记录、日志、在线会话和服务状态。
const props = defineProps<{ resource: string }>();
const auth = useAuth();
const route = useRoute();
const router = useRouter();

const titles: Record<string, string> = {
  dashboard: '系统概览',
  conversations: '会话记录',
  usage: '用量统计',
  requests: '请求记录',
  logs: '登录与操作日志',
  online: '在线会话',
  services: '服务状态',
};

const subtitles: Record<string, string> = {
  dashboard: '从用户到服务，掌握公共交通助手的运行情况',
  conversations: '回看对话过程，追踪路线与信息确认',
  usage: '查看模型 Token、工具执行与腾讯地图 API 调用统计',
  requests: '按请求追踪执行状态、耗时与异常原因',
  logs: '追踪登录、权限操作与聊天内容访问',
  online: '查看当前有效的管理员登录会话',
  services: '检查基础设施与上游服务就绪状态',
};

// 查询筛选条件；user_id / status 支持从其他页面通过路由参数带入。
const filter = reactive({
  q: '',
  user_id: String(route.query.user_id || ''),
  status: String(route.query.status || ''),
  model: '',
  category: '',
  group_by: 'date',
});
const dates = ref<string[]>([]);
const page = ref(1);
const total = ref(0);
const busy = ref(false);
const error = ref('');
const rows = ref<Record<string, any>[]>([]);
const summary = ref<Record<string, any>>({});
const services = ref<Record<string, any>>({});

// 概览和用量页展示指标卡与趋势图，其他资源展示分页表格。
const analytic = computed(() => ['dashboard', 'usage'].includes(props.resource));

const statuses: Record<string, string> = {
  complete: '已完成',
  waiting_input: '等待确认',
  streaming: '回复中',
  failed: '失败',
  interrupted: '已中断',
  timeout: '超时',
  error: '全部异常',
};

// 表格列定义：每项为 [字段名, 中文表头]，按当前资源类型选择。
const columns = computed(() => ({
  conversations: [
    ['title', '会话标题'],
    ['user_id', '用户 ID'],
    ['status', '最近状态'],
    ['updated_at', '最近活动'],
  ],
  requests: [
    ['id', '请求 ID'],
    ['user_id', '用户 ID'],
    ['status', '状态'],
    ['error_code', '错误码'],
    ['failure_stage', '失败阶段'],
    ['duration_ms', '耗时 / ms'],
    ['total_token', 'Token'],
    ['model_calls', '模型调用'],
    ['tool_calls', '工具执行'],
    ['tencent_api_calls', '腾讯 API'],
    ['usage_status', '用量状态'],
    ['usage_partial', '用量完整性'],
    ['created_at', '请求时间'],
  ],
  logs: [
    ['created_at', '时间'],
    ['category', '类型'],
    ['realm', '身份'],
    ['actor_name', '操作者'],
    ['action', '操作'],
    ['success', '结果'],
    ['ip', 'IP'],
    ['request_id', '请求 ID'],
  ],
  online: [
    ['name', '管理员'],
    ['ip', '登录 IP'],
    ['created_at', '登录时间'],
    ['id', '会话标识'],
  ],
} as Record<string, string[][]>)[props.resource] || []);

// 概览与用量页共用指标卡；值来自后端 statistics 返回的 summary。
const cards = computed(() => [
  { label: '请求量', value: summary.value.requests, note: '所选日期范围' },
  { label: '活跃用户', value: summary.value.active_users, note: '发起过请求的去重用户' },
  {
    label: '成功率',
    value: summary.value.requests
      ? (100 * (summary.value.successes || 0) / summary.value.requests).toFixed(1) + '%'
      : '—',
    note: '包含等待用户确认的请求',
  },
  {
    label: '平均耗时',
    value: summary.value.avg_duration_ms == null
      ? '—'
      : (summary.value.avg_duration_ms / 1000).toFixed(2) + 's',
    note: '已结束请求的完整耗时',
  },
  {
    label: '已报告 Token',
    value: summary.value.total_token,
    note: `${summary.value.reported_requests || 0} 条请求已回传用量`,
  },
  {
    label: '腾讯地图 API 调用次数',
    value: summary.value.tencent_api_calls,
    note: summary.value.tool_counts == null
      ? '腾讯地图工具调用次数：未报告'
      : `腾讯地图工具调用次数：${number(summary.value.tool_counts.plan_map_route ?? 0)} 次`,
  },
  { label: '注册用户', value: summary.value.users, note: `期间新增 ${summary.value.new_users || 0} 人` },
  { label: '新增会话', value: summary.value.conversations, note: '所选日期内创建的会话' },
]);

function number(value: any) {
  return value == null ? '—' : typeof value === 'number' ? value.toLocaleString('zh-CN') : value;
}

// 按当前资源加载列表；services 接口直接返回服务状态对象，其余接口返回分页数据。
async function load() {
  busy.value = true;
  error.value = '';
  try {
    const data = await api('/' + props.resource, {
      query: {
        ...filter,
        from: dates.value?.[0],
        to: dates.value?.[1],
        page: page.value,
        size: 20,
      },
    });
    if (props.resource === 'services') {
      services.value = data;
    } else {
      rows.value = data.items || [];
      total.value = data.total || rows.value.length;
      summary.value = data.summary || {};
    }
  } catch (ex) {
    error.value = (ex as Error).message;
  } finally {
    busy.value = false;
  }
}

// 会话详情抽屉：管理员可查看完整轮次、路线、确认卡片和工具调用日志。
const detail = ref<Record<string, any> | null>(null);
const detailBusy = ref(false);
const detailError = ref('');
const drawer = ref(false);

async function show(row: Record<string, any>) {
  drawer.value = true;
  detail.value = null;
  detailError.value = '';
  detailBusy.value = true;
  try {
    detail.value = await api('/conversations/' + row.id);
  } catch (ex) {
    detailError.value = (ex as Error).message;
  } finally {
    detailBusy.value = false;
  }
}

async function remove(row: Record<string, any>) {
  try {
    await ElMessageBox.confirm('会话正文与卡片将立即清除，确认删除？', '删除会话', {
      type: 'warning',
      confirmButtonText: '删除会话',
      cancelButtonText: '取消',
    });
    await api('/conversations/' + row.id, { method: 'DELETE' });
    ElMessage.success('会话已删除');
    await load();
  } catch (ex) {
    if (ex instanceof Error) {
      ElMessage.error(ex.message);
    }
  }
}

async function kick(row: Record<string, any>) {
  try {
    await ElMessageBox.confirm(`确认结束「${row.name}」的这次登录？`, '强制下线', { type: 'warning' });
    await api('/online/' + row.id, { method: 'DELETE' });
    await load();
  } catch (ex) {
    if (ex instanceof Error) {
      ElMessage.error(ex.message);
    }
  }
}

// 把接口返回的枚举值翻译成管理端可读文字。
function cell(key: string, value: any) {
  if (key === 'usage_partial') {
    return value == null ? '—' : value ? '部分报告' : '完整报告';
  }
  if (key === 'usage_status') {
    return ({ pending: '待回传', reported: '已回传', unreported: '未报告' } as Record<string, string>)[value] || value;
  }
  if (key === 'category') {
    return value === 'login' ? '登录' : '操作';
  }
  if (key === 'realm') {
    return value === 'admin' ? '管理员' : '用户';
  }
  return display(value);
}

// 把每日请求量映射到 SVG 折线图坐标。
const chartPoints = computed(() => {
  const max = Math.max(1, ...rows.value.map(row => Number(row.requests)));
  return rows.value.map((row, index) =>
    `${50 + index * 580 / Math.max(1, rows.value.length - 1)},${180 - Number(row.requests) / max * 150}`
  ).join(' ');
});

// 用量回传诊断状态说明，对应后端 UsageStorage.status 的返回值。
const reportingLabels: Record<string, string> = {
  ok: '正常，存储配置一致',
  configuration_mismatch: '两端 Redis 配置不一致，请检查数据库编号和命名空间',
  unavailable: 'Agent 无法连接用量存储，请检查 Redis 连接',
  unsupported: 'Agent 未提供诊断信息，请重启更新后的服务',
};

// 服务状态卡片显示名称，未知 key 回退显示原始 key。
const serviceNames: Record<string, string> = {
  backend: '业务后端',
  mysql: 'MySQL',
  redis: 'Redis',
  agent: 'AI Agent',
  chelaile: 'Agent 内置交通能力',
  tencent_map: '腾讯地图服务',
  wechat: '微信登录',
};

onMounted(load);
</script>
<template>
  <div class="page-heading"><div><p class="eyebrow">{{ ['dashboard', 'usage'].includes(resource) ? 'OPERATION INSIGHTS' : 'WORKSPACE MONITOR' }}</p><h1>{{ titles[resource] }}</h1><p class="subtitle">{{ subtitles[resource] }}</p></div><el-button :icon="Refresh" :loading="busy" @click="load">刷新数据</el-button></div>
  <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="empty-error"><template #default><el-button text @click="load">重新加载</el-button></template></el-alert>
  <div v-if="!['services','online'].includes(resource)" class="panel"><div class="toolbar" style="margin:0"><el-date-picker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" /><el-input v-if="!analytic" v-model="filter.q" :prefix-icon="Search" placeholder="搜索关键词或请求 ID" clearable @keyup.enter="page = 1; load()" /><el-input v-if="['requests','conversations','usage'].includes(resource)" v-model="filter.user_id" placeholder="用户完整 ID" clearable /><el-select v-if="['requests','conversations'].includes(resource)" v-model="filter.status" clearable placeholder="全部状态"><el-option v-for="(label, status) in statuses" :key="status" :label="label" :value="status" /></el-select><el-select v-if="resource === 'logs'" v-model="filter.category" clearable placeholder="全部日志"><el-option label="登录日志" value="login" /><el-option label="操作日志" value="operation" /></el-select><el-select v-if="resource === 'usage'" v-model="filter.group_by"><el-option label="按日期统计" value="date" /><el-option label="按用户统计" value="user" /><el-option label="按模型统计" value="model" /></el-select><el-input v-if="resource === 'usage'" v-model="filter.model" placeholder="模型名称" clearable /><el-button type="primary" @click="page = 1; load()">查询</el-button></div></div>
  <template v-if="analytic"><div v-loading="busy" class="metrics"><div v-for="card in cards" :key="card.label" class="metric"><div class="metric-label">{{ card.label }}</div><div class="metric-value">{{ number(card.value) }}</div><div class="metric-note">{{ card.note }}</div></div></div><div class="charts"><div class="panel"><div class="chart-title">{{ filter.group_by === 'date' ? '请求趋势' : '分组请求量' }}</div><svg v-if="rows.length && filter.group_by === 'date'" class="chart" viewBox="0 0 680 220" role="img" aria-label="所选日期每日请求量趋势"><line v-for="y in [30,80,130,180]" :key="y" x1="50" :y1="y" x2="630" :y2="y" stroke="#e8edf4" /><polyline :points="chartPoints" fill="none" stroke="#2d63d6" stroke-width="3" stroke-linejoin="round" /><text x="50" y="210" class="chart-label">{{ rows[0]?.bucket }}</text><text x="630" y="210" text-anchor="end" class="chart-label">{{ rows[rows.length-1]?.bucket }}</text><text x="40" y="35" text-anchor="end" class="chart-label">{{ Math.max(...rows.map(row => Number(row.requests))) }}</text><text x="40" y="184" text-anchor="end" class="chart-label">0</text></svg><el-empty v-else-if="!rows.length" description="所选范围暂无请求" :image-size="80" /><el-table v-else :data="rows"><el-table-column prop="bucket" label="分组" /><el-table-column prop="requests" label="请求量" /></el-table></div><div class="panel"><div class="chart-title">运行摘要</div><el-descriptions :column="1" direction="vertical"><el-descriptions-item label="异常请求"><el-button v-if="auth.allowed('request:read')" link type="danger" @click="router.push('/requests?status=error')">{{ number(summary.failures || 0) }} 条 · 查看明细</el-button><span v-else>{{ number(summary.failures || 0) }} 条</span></el-descriptions-item><el-descriptions-item label="平均首字耗时">{{ summary.avg_first_token_ms == null ? '—' : (summary.avg_first_token_ms / 1000).toFixed(2) + 's' }}</el-descriptions-item><el-descriptions-item label="用量口径">仅统计供应商已报告的 Token；未报告的用量显示为「—」，不估算费用。</el-descriptions-item><el-descriptions-item label="工具执行次数">{{ number(summary.tool_calls) }} 次</el-descriptions-item><el-descriptions-item label="模型调用次数">{{ number(summary.model_calls) }} 次</el-descriptions-item><el-descriptions-item label="调用明细"><UsageDetails :stats="summary" /></el-descriptions-item><el-descriptions-item label="统计时区">Asia/Shanghai</el-descriptions-item></el-descriptions></div></div><div v-if="resource === 'usage'" class="panel"><el-table :data="rows" empty-text="暂无用量记录"><el-table-column prop="bucket" label="分组" min-width="240" /><el-table-column prop="requests" label="请求量" /><el-table-column prop="successes" label="成功请求" /><el-table-column label="已报告 Token"><template #default="{ row }">{{ number(row.total_token) }}</template></el-table-column><el-table-column label="工具执行"><template #default="{ row }">{{ number(row.tool_calls) }}</template></el-table-column><el-table-column label="腾讯地图 API"><template #default="{ row }">{{ number(row.tencent_api_calls) }}</template></el-table-column><el-table-column label="调用明细"><template #default="{ row }"><UsageDetails :stats="row" /></template></el-table-column><el-table-column prop="reported_requests" label="已回传请求" /><el-table-column v-if="auth.allowed('request:read')" label="操作"><template #default="{ row }"><el-button link type="primary" @click="router.push({ path: '/requests', query: { user_id: filter.group_by === 'user' ? row.bucket : filter.user_id } })">请求明细</el-button></template></el-table-column></el-table></div></template>
  <div v-else-if="resource === 'services'" v-loading="busy" class="panel"><div class="service-grid"><div v-for="(service, key) in services" :key="key" class="service-card"><h3>{{ serviceNames[key] || key }}</h3><el-tag :type="service.status === 'ok' || !service.status && service.configured ? 'success' : ['quota_exceeded','unavailable','not_configured'].includes(service.status) ? 'danger' : 'info'" effect="plain">{{ ['tencent_map','chelaile'].includes(String(key)) ? (serviceStatusLabels[service.status] || '状态未知') : service.status === 'ok' ? '运行正常' : service.configured ? '已配置' : service.status === 'unavailable' ? '连接不可用' : '尚未就绪' }}</el-tag><template v-if="key === 'tencent_map'"><p v-for="(label, endpoint) in tencentEndpoints" :key="endpoint" class="subtitle">{{ label }}：{{ serviceStatusLabels[service.endpoints?.[endpoint]?.status] || '尚无近期调用结果' }}<span v-if="service.endpoints?.[endpoint]?.provider_code != null">（状态码 {{ service.endpoints[endpoint].provider_code }}）</span></p><p v-if="service.checked_at" class="subtitle">最近调用：{{ display(service.checked_at) }}</p><p class="subtitle">按最近 15 分钟实际调用结果展示；读取状态不发起地图请求。</p></template><p v-if="service.usage_reporting" class="subtitle" :style="{ color: service.usage_reporting.status === 'ok' ? undefined : 'var(--el-color-danger)' }">用量回传：{{ reportingLabels[service.usage_reporting.status] || '状态未知' }}</p><p v-if="service.model_configured !== undefined" class="subtitle">模型：{{ service.model_configured ? '已配置' : '缺少配置' }}</p></div></div><p class="subtitle">检查不会调用付费模型或路线规划接口。人机确认状态在单 Agent 进程内保存，重启后需要重新发起。</p></div>
  <div v-else class="panel"><el-table v-loading="busy" :data="rows" empty-text="暂无记录"><el-table-column v-for="[key,label] in columns" :key="key" :label="label" :min-width="key.endsWith('_id') || key === 'id' ? 220 : 130" show-overflow-tooltip><template #default="{ row }"><el-tag v-if="key === 'status'" :type="['failed','timeout','interrupted'].includes(row[key]) ? 'danger' : row[key] === 'complete' ? 'success' : 'info'" effect="plain" size="small">{{ statuses[row[key]] || row[key] || '新会话' }}</el-tag><el-tag v-else-if="key === 'success'" :type="row[key] ? 'success' : 'danger'" effect="plain" size="small">{{ row[key] ? '成功' : '失败' }}</el-tag><span v-else :class="key.endsWith('_id') || key === 'id' ? 'mono' : ''">{{ cell(key,row[key]) }}</span></template></el-table-column><el-table-column v-if="['conversations','online','requests'].includes(resource)" label="操作" width="155" fixed="right"><template #default="{ row }"><template v-if="resource === 'conversations'"><el-button v-if="auth.allowed('chat:content:read')" link type="primary" @click="show(row)">查看内容</el-button><el-button v-if="auth.allowed('chat:session:delete')" link type="danger" @click="remove(row)">删除</el-button></template><el-button v-if="resource === 'online' && auth.allowed('online:kick')" link type="danger" @click="kick(row)">强制下线</el-button><UsageDetails v-if="resource === 'requests'" :stats="row" /><el-button v-if="resource === 'requests' && auth.allowed('chat:content:read')" link type="primary" @click="show({ id: row.conversation_id })">关联会话</el-button></template></el-table-column></el-table><div class="table-bottom"><span>共 {{ total }} 条记录</span><el-pagination v-if="resource !== 'online'" v-model:current-page="page" :total="total" :page-size="20" layout="prev, pager, next" @current-change="load" /></div></div>
  <!-- 会话详情抽屉：按轮次展示对话、工具调用日志、路线和确认卡片。 -->
  <el-drawer
    v-model="drawer"
    :title="detail?.conversation?.title || '会话详情'"
    size="min(780px, 96vw)"
  >
    <div v-loading="detailBusy">
      <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
      <template v-if="detail">
        <p class="mono muted">{{ detail.conversation.id }}</p>
        <el-empty v-if="!detail.turns.length" description="该会话暂无消息" />

        <!-- 每一轮对话是一个 article，工具日志直接展开在当前轮次下。 -->
        <article v-for="turn in detail.turns" :key="turn.id" class="detail-turn">
          <div class="detail-label">用户 · {{ display(turn.created_at) }}</div>
          <div class="detail-text">{{ turn.user_text }}</div>

          <div class="detail-label">路享 Go · {{ statuses[turn.status] }}</div>
          <div class="detail-text">{{ turn.assistant_text || '暂无回复内容' }}</div>
          <el-alert
            v-if="turn.error_message"
            :title="turn.error_message"
            type="warning"
            style="margin-top:15px"
          />

          <!-- 工具调用日志：仅管理后台会话详情接口返回，展示工具名、状态、耗时、参数和结果摘要。 -->
          <template v-if="turn.artifacts.tool_logs?.length">
            <div class="detail-label">工具调用 · {{ turn.artifacts.tool_logs.length }} 次</div>
            <ToolLogs :logs="turn.artifacts.tool_logs" />
          </template>

          <el-collapse style="margin-top:15px">
            <el-collapse-item v-for="(route, leg) in (turn.artifacts.routes || (turn.artifacts.route ? [turn.artifacts.route] : []))" :key="`route-${leg}`" :title="`路线规划 · 第 ${Number(leg) + 1} 段`">
              <pre class="detail-json">{{ JSON.stringify(route, null, 2) }}</pre>
            </el-collapse-item>
            <el-collapse-item v-if="turn.artifacts.input_required" title="信息确认卡片">
              <pre class="detail-json">{{ JSON.stringify(turn.artifacts.input_required, null, 2) }}</pre>
            </el-collapse-item>
            <el-collapse-item v-if="turn.human_submission" title="用户提交结果">
              <pre class="detail-json">{{ JSON.stringify(turn.human_submission, null, 2) }}</pre>
            </el-collapse-item>
          </el-collapse>
        </article>
      </template>
    </div>
  </el-drawer>
</template>
