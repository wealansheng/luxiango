<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { onBeforeRouteLeave } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { api } from '../api';
import { useAuth } from '../store';
import { display } from '../utils/format';

interface Tool { name: string; enabled: boolean; priority: number; prompt: string }
interface Policy { tools: Tool[]; planning_prompt: string; map_fallback_enabled: boolean }
interface RuntimeTool { name: string; description: string; available: boolean }
interface PolicyData {
  revision: number; config: Policy; defaults: Policy; updated_by: string; updated_at: string;
  catalog: { name: string; label: string; required: boolean }[];
  runtime?: { status: string; tools?: RuntimeTool[]; planning_prompt?: string };
}
const auth = useAuth();
const writable = computed(() => auth.allowed('service:manage:write'));
const data = ref<PolicyData>();
const draft = ref<Policy>();
const baseline = ref('');
const busy = ref(false), saving = ref(false), error = ref('');
const editing = ref<Tool>();
const promptDialog = ref(false);
const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== baseline.value);
const ordered = computed(() => [...(draft.value?.tools || [])].sort((a, b) => a.priority - b.priority));
const runtime = (name: string) => data.value?.runtime?.tools?.find(tool => tool.name === name);
const label = (name: string) => data.value?.catalog.find(tool => tool.name === name)?.label || name;
const required = (name: string) => data.value?.catalog.find(tool => tool.name === name)?.required;
const preferred = computed(() => ordered.value.find(tool => tool.enabled && ['plan_transit_route', 'plan_map_route'].includes(tool.name)));
const clone = (policy: Policy): Policy => JSON.parse(JSON.stringify(policy));
const validation = computed(() => {
  if (!draft.value) return '';
  const priorities = draft.value.tools.map(tool => tool.priority);
  if (priorities.some(value => !Number.isInteger(value) || value < 1 || value > 999) || new Set(priorities).size !== priorities.length)
    return '请为每个工具设置不同的优先级整数（1–999），数字越小越优先。';
  const enabled = (name: string) => draft.value!.tools.some(tool => tool.name === name && tool.enabled);
  if (enabled('search_transit') && !enabled('list_cities')) return '线路与站点查询依赖城市查询，请同时启用或先禁用线路查询。';
  return '';
});

function accept(result: PolicyData) {
  data.value = { ...result, runtime: result.runtime || data.value?.runtime };
  draft.value = clone(result.config);
  baseline.value = JSON.stringify(result.config);
}
async function discardable() {
  if (!dirty.value) return true;
  try {
    await ElMessageBox.confirm('当前修改尚未保存，是否放弃修改？', '未保存的配置', { confirmButtonText: '放弃修改', cancelButtonText: '继续编辑', type: 'warning' });
    return true;
  } catch { return false; }
}
async function load() {
  if (!await discardable()) return;
  busy.value = true; error.value = '';
  try { accept(await api<PolicyData>('/service-management')); }
  catch (ex) { error.value = (ex as Error).message; }
  finally { busy.value = false; }
}
async function save() {
  if (!data.value || !draft.value || validation.value) return;
  saving.value = true; error.value = '';
  try {
    accept(await api<PolicyData>('/service-management', { method: 'PUT', body: { revision: data.value.revision, config: draft.value } }));
    ElMessage.success('配置已保存，将用于下一次请求');
  } catch (ex) { error.value = (ex as Error).message; }
  finally { saving.value = false; }
}
async function restore() {
  try {
    await ElMessageBox.confirm('将工具启停、优先级及提示词恢复为默认草稿，点击保存后生效。', '恢复默认配置', { confirmButtonText: '恢复默认', cancelButtonText: '取消' });
    draft.value = clone(data.value!.defaults);
  } catch { /* Keep current draft on cancellation. */ }
}
function edit(tool: Tool) { editing.value = tool; promptDialog.value = true; }
onBeforeRouteLeave(discardable);
onMounted(load);
</script>

<template>
  <div class="page-heading">
    <div><p class="eyebrow">AGENT SERVICES</p><h1>服务管理</h1><p class="subtitle">配置 Agent 可用的工具、选择优先级和提示词</p></div>
    <div class="policy-actions">
      <el-button :disabled="busy || saving" @click="load">重新加载</el-button>
      <el-button v-if="writable" :disabled="!data || busy || saving" @click="restore">恢复默认</el-button>
      <el-button v-if="writable" type="primary" :loading="saving" :disabled="!dirty || busy || !!validation" @click="save">保存配置</el-button>
    </div>
  </div>
  <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="empty-error" />
  <div v-loading="busy">
    <template v-if="data && draft">
      <div class="panel policy-summary">
        <div><span class="muted">默认优先路线工具</span><h2>{{ preferred ? label(preferred.name) : '路线规划工具均已禁用' }}</h2><p class="subtitle">用户明确指定且工具可用时优先尊重用户选择；缺少信息时先确认。</p></div>
        <div class="policy-meta"><el-tag :type="dirty ? 'warning' : 'success'">{{ dirty ? '有未保存修改' : '已保存' }}</el-tag><p>版本 {{ data.revision }} · {{ data.updated_by || '系统默认' }}</p><p>{{ display(data.updated_at) }}</p></div>
      </div>
      <el-alert v-if="data.runtime?.status !== 'ok'" title="暂时无法读取 Agent 工具状态，仍可编辑配置；保存后需 Agent 恢复连接才能执行。" type="warning" show-icon :closable="false" class="empty-error" />
      <el-alert v-else-if="preferred && runtime(preferred.name)?.available === false" title="优先工具尚未在 Agent 配置中开放。运行时会选择其他已启用且可用的路线工具；用户指定此工具时会提示不可用。" type="warning" show-icon :closable="false" class="empty-error" />
      <el-alert v-if="validation" :title="validation" type="warning" show-icon :closable="false" class="empty-error" />
      <el-form :disabled="!writable || saving">
        <section class="panel">
          <h2 class="policy-title">工具列表 <span class="muted">{{ draft.tools.length }} 个工具</span></h2>
          <p class="subtitle policy-help">优先级数字越小越优先，同类任务优先使用适用工具。信息确认是必要工具；线路与站点查询依赖城市查询。</p>
          <el-table :data="ordered" row-key="name" empty-text="暂无工具">
            <el-table-column label="工具" min-width="230"><template #default="{ row }"><strong>{{ label(row.name) }}</strong><div class="mono muted">{{ row.name }}</div></template></el-table-column>
            <el-table-column label="Agent 配置" min-width="110"><template #default="{ row }"><el-tag :type="runtime(row.name)?.available ? 'success' : 'info'" size="small">{{ data.runtime?.status !== 'ok' ? '状态未知' : runtime(row.name)?.available ? '可用' : '未配置' }}</el-tag></template></el-table-column>
            <el-table-column label="启用" width="110"><template #default="{ row }"><el-switch v-model="row.enabled" :disabled="required(row.name) || !writable || saving" :aria-label="'启用' + label(row.name)" /><div v-if="required(row.name)" class="muted">必要工具</div></template></el-table-column>
            <el-table-column label="优先级" width="160"><template #default="{ row }"><el-input-number v-model="row.priority" :min="1" :max="999" :precision="0" controls-position="right" :aria-label="label(row.name) + '优先级'" style="width:120px" /></template></el-table-column>
            <el-table-column label="提示词" min-width="135"><template #default="{ row }"><el-button link type="primary" @click="edit(row)">{{ row.prompt ? '已自定义 · 编辑' : '使用内置 · 编辑' }}</el-button></template></el-table-column>
          </el-table>
        </section>
        <section class="panel">
          <h2 class="policy-title">路线规划策略</h2>
          <el-form-item label="自动地图兜底"><el-switch v-model="draft.map_fallback_enabled" aria-label="自动地图兜底" /></el-form-item>
          <p class="subtitle policy-help">交通路线规划无覆盖、无路线或服务异常时，允许自动尝试腾讯地图。腾讯地图工具同时需要启用且已配置；关闭兜底不影响直接调用腾讯地图工具。</p>
          <el-collapse><el-collapse-item title="规划 Agent 提示词" name="planning">
            <p class="subtitle policy-help">留空使用内置提示词。自定义后替换规划角色提示词；共同规则、参数校验、工具启停与路线优先级仍然生效。</p>
            <el-input v-model="draft.planning_prompt" type="textarea" :rows="10" :maxlength="8000" show-word-limit aria-label="规划 Agent 提示词" placeholder="留空使用内置规划提示词" />
            <el-button v-if="draft.planning_prompt" link type="primary" @click="draft.planning_prompt = ''">恢复内置提示词</el-button>
            <details v-if="data.runtime?.planning_prompt" class="policy-default"><summary>查看内置提示词</summary><pre>{{ data.runtime.planning_prompt }}</pre></details>
          </el-collapse-item></el-collapse>
        </section>
      </el-form>
      <p class="subtitle">保存从下一次聊天或信息确认恢复请求开始生效，正在执行的请求保持原配置。配置修改记录在登录与操作日志中。</p>
    </template>
    <el-empty v-else-if="!busy" description="无法加载服务配置"><el-button @click="load">重试</el-button></el-empty>
  </div>
  <el-dialog v-model="promptDialog" :title="editing ? label(editing.name) + ' · 工具提示词' : '工具提示词'" width="min(720px, 94vw)">
    <template v-if="editing">
      <p class="subtitle policy-help">工具提示词用于帮助 Agent 判断何时调用以及如何传参。留空使用内置描述，自定义后替换该工具描述。</p>
      <el-input v-model="editing.prompt" type="textarea" :rows="12" :maxlength="4000" show-word-limit :disabled="!writable || saving" aria-label="工具提示词" :placeholder="runtime(editing.name)?.description || '留空使用内置描述'" />
      <details v-if="runtime(editing.name)?.description" class="policy-default"><summary>查看内置描述</summary><pre>{{ runtime(editing.name)?.description }}</pre></details>
    </template>
    <template #footer><el-button v-if="editing && writable" @click="editing.prompt = ''">恢复内置描述</el-button><el-button type="primary" @click="promptDialog = false">完成编辑</el-button></template>
  </el-dialog>
</template>

<style scoped>
.policy-actions{display:flex;flex-wrap:wrap;gap:8px}.policy-actions .el-button{margin-left:0}.policy-summary{display:flex;justify-content:space-between;gap:24px}.policy-summary h2{font-size:20px;margin:10px 0 0}.policy-summary .muted,.policy-meta{font-size:12px}.policy-meta{text-align:right;color:var(--color-muted);flex-shrink:0}.policy-title{font-size:15px;margin:0 0 18px}.policy-title span{font-size:12px;font-weight:400;margin-left:10px}.policy-help{margin:0 0 18px}.policy-default{margin-top:16px;font-size:12px;color:var(--color-muted)}.policy-default summary{cursor:pointer}.policy-default pre{white-space:pre-wrap;overflow-wrap:anywhere;font-family:inherit;font-size:12px;line-height:1.8;background:#f7f9fc;padding:16px;border-radius:8px}.el-table .mono{margin-top:7px}.el-table strong{font-weight:500}@media(max-width:760px){.page-heading,.policy-summary{flex-direction:column}.policy-meta{text-align:left}.policy-actions{width:100%}}
</style>
