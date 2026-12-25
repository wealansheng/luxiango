<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue';
import { onLoad, onHide, onUnload, onShow } from '@dcloudio/uni-app';
import { ChatSession } from '../../api/session';
import { openChatStream } from '../../platform/stream';
import HumanInputCard from '../../components/HumanInputCard.vue';
import RouteCard from '../../components/RouteCard.vue';
import MarkdownContent from '../../components/MarkdownContent.vue';
import { cardFor } from '../../api/human';
import { account, ApiError, requireAccount, restoreAccount } from '../../api/account';
import { createConversation, getConversation } from '../../api/conversations';
import { currentLocation } from '../../platform/location';
import { wechatTopInset } from '../../platform/navigation';
import type { HumanValues, RequestLocation } from '../../types/chat';

const session = reactive(new ChatSession(openChatStream));
const draft = ref('');
const bottom = ref('');
const topInsetStyle = ref<Record<string, string>>({});
function updateTopInset() {
  // #ifdef MP-WEIXIN
  let windowInfo = {};
  try { windowInfo = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync(); }
  catch { /* Use the default native navigation height. */ }
  let menu;
  try { menu = uni.getMenuButtonBoundingClientRect(); } catch { /* Some clients cannot report menu bounds. */ }
  topInsetStyle.value = { '--chat-top-inset': `${wechatTopInset(windowInfo, menu)}px` };
  // #endif
}
const preparing = ref(true), pageError = ref('');
const locating = ref(false), manualPlace = ref(false), locationHint = ref('');
const nearbyCity = ref(''), nearbyPlace = ref('');
let locationGeneration = 0;
let initialized = false;
const canSend = computed(() => !!draft.value.trim() && !session.busy && !preparing.value && !locating.value);
const waitingLabel = computed(() => session.showHumanInput && session.humanInput ? cardFor(session.humanInput).fields
  .filter(field => !field.visible_when).map(field => field.label).join('、') : '');
const suggestions = ['查询上海 71 路公交', '人民广场有哪些站点？', '支持查询哪些城市？'];

async function withChatAccount(action: () => void | Promise<void>) {
  if (preparing.value || session.busy) return;
  preparing.value = true; pageError.value = '';
  try {
    const previousAccountId = account.user?.id;
    try {
      await restoreAccount(false);
      if (previousAccountId && account.user?.id !== previousAccountId) session.reset();
    }
    catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        session.reset();
        uni.navigateTo({ url: '/pages/login/index?return_to=chat' });
        return;
      }
      throw error;
    }
    if (requireAccount()) await action();
  } catch (error) { pageError.value = (error as Error).message; }
  finally { preparing.value = false; }
}
async function sendAuthenticated(text: string, location?: RequestLocation) {
  if (!session.conversationId) session.conversationId = (await createConversation()).id;
  if (session.send(text, location)) draft.value = '';
}
async function send(text = draft.value, location?: RequestLocation) {
  if (preparing.value || session.busy || locating.value && !location || !text.trim()) return;
  draft.value = text;
  await withChatAccount(() => sendAuthenticated(text, location));
}
async function retry(id: number) { await withChatAccount(() => { session.retry(id); }); }
async function submitHuman(values: HumanValues, custom: Record<string, string> = {}) {
  await withChatAccount(() => { session.submitHuman(values, custom); });
}
async function cancelHuman() { await withChatAccount(() => { session.cancelHuman(); }); }
async function locateNearby() {
  if (preparing.value || session.busy || locating.value) return;
  await withChatAccount(async () => {
    const generation = ++locationGeneration;
    locating.value = true; locationHint.value = '';
    try {
      const location = await currentLocation();
      if (generation !== locationGeneration) return;
      manualPlace.value = false;
      await sendAuthenticated('查询我附近的站点', location);
    } catch (error) {
      if (generation !== locationGeneration) return;
      locationHint.value = (error as Error).message;
      manualPlace.value = true;
    } finally { if (generation === locationGeneration) locating.value = false; }
  });
}
async function queryPlace() {
  if (!nearbyCity.value.trim() || !nearbyPlace.value.trim()) return;
  await send(`查询${nearbyCity.value.trim()}市内${nearbyPlace.value.trim()}附近的站点`);
  manualPlace.value = false;
}
function clearLocation() { locationGeneration++; locating.value = false; locationHint.value = ''; }
function newChat() { clearLocation(); manualPlace.value = false; session.reset(); draft.value = ''; }
function history() { uni.navigateTo({ url: '/pages/history/index' }); }
function myAccount() { uni.navigateTo({ url: '/pages/account/index' }); }
async function restoreSavedConversation(id: string, loadAccount = false) {
  try {
    if (loadAccount) await restoreAccount(false);
    const detail = await getConversation(id, false);
    if (!session.busy && (!initialized || session.conversationId === id)) session.restore(detail);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) { session.reset(); return; }
    pageError.value = (error as Error).message;
  }
}
onLoad(async options => {
  updateTopInset();
  try {
    if (options?.conversation_id) await restoreSavedConversation(String(options.conversation_id), true);
  } finally { initialized = true; preparing.value = false; }
});
onShow(async () => {
  updateTopInset();
  if (!initialized || preparing.value || session.busy || !session.conversationId) return;
  await restoreSavedConversation(session.conversationId);
});
watch(() => [session.turns.map(turn => `${turn.assistant}${turn.status}${turn.stage}${turn.routes.length}`).join(''), session.humanInput?.resume_token], async () => {
  bottom.value = '';
  await nextTick();
  bottom.value = 'chat-bottom';
});
onHide(() => { clearLocation(); session.dispose(); });
onUnload(() => { clearLocation(); session.dispose(); });
</script>

<template>
  <view class="chat-page" :style="topInsetStyle">
    <view class="topbar">
      <view class="brand">
        <image class="brand-mark" src="/static/luxiango-icon.png" mode="aspectFit" aria-hidden="true" />
        <view><text class="brand-name">路享 Go</text><text class="brand-caption">公共交通助手</text></view>
      </view>
      <view class="chat-actions"><button aria-label="查看历史会话" @tap="history">历史</button><button aria-label="查看我的账号" @tap="myAccount">账号</button><button :disabled="session.busy || preparing" aria-label="开始新对话" @tap="newChat">＋ 新对话</button></view>
    </view>
    <view v-if="pageError" class="page-error" role="alert">{{ pageError }}</view>

    <scroll-view class="conversation" scroll-y :scroll-into-view="bottom" :scroll-with-animation="false">
      <view v-if="!session.turns.length" class="welcome">
        <view class="eyebrow"><view class="small-line" /> 每一程，都从这里开始</view>
        <text class="welcome-title">{{ '下一站，\n想去哪里？' }}</text>
        <text class="welcome-copy">{{ '找线路、查站点，\n和我聊聊你的出行。' }}</text>
        <view class="route-art" aria-hidden="true"><view class="art-origin" /><view class="art-track" /><view class="art-end" /></view>
        <view class="suggestions">
          <text class="suggestions-label">你可以这样问</text>
          <button v-for="(suggestion, index) in suggestions" :key="suggestion" class="suggestion" :disabled="preparing" @tap="send(suggestion)">
            <text class="suggestion-index">0{{ index + 1 }}</text><text class="suggestion-text">{{ suggestion }}</text><text class="suggestion-arrow" aria-hidden="true">↗</text>
          </button>
        </view>
      </view>

      <view v-else class="messages">
        <view class="conversation-start"><view class="start-dot" /> 这次出行，一起想想</view>
        <view v-for="(turn, index) in session.turns" :key="turn.id" class="turn">
          <view class="user-message"><text selectable>{{ turn.user }}</text></view>
          <view class="assistant-message">
            <view class="assistant-label"><image class="assistant-mark" src="/static/luxiango-icon.png" mode="aspectFit" aria-hidden="true" /> 路享 Go</view>
            <MarkdownContent v-if="turn.assistant" :content="turn.assistant" />
            <view v-if="turn.status === 'streaming'" class="replying" role="status"><view class="typing-dot" /><text>{{ turn.stage || (turn.assistant ? '正在回复' : '正在想一想') }}</text></view>
            <template v-if="turn.status === 'complete'">
              <RouteCard v-for="(route, leg) in turn.routes" :key="leg" :route="route" :leg="turn.routes.length > 1 ? leg + 1 : undefined" />
            </template>
            <view v-if="turn.status === 'failed'" class="failure" role="alert">
              <text>{{ turn.error }}</text>
              <button v-if="index === session.turns.length - 1" class="retry" :disabled="session.busy || preparing" @tap="retry(turn.id)">重新发送 ↗</button>
            </view>
          </view>
        </view>
      </view>
      <view id="chat-bottom" class="scroll-anchor" />
    </scroll-view>

    <view class="composer-area">
      <view class="nearby-actions">
        <button :disabled="session.busy || preparing || locating" @tap="locateNearby">{{ locating ? '正在定位…' : '定位查附近' }}</button>
        <button :disabled="session.busy || preparing || locating" @tap="manualPlace = !manualPlace">输入城市和地点</button>
      </view>
      <view v-if="manualPlace" class="nearby-form">
        <text v-if="locationHint" role="status">{{ locationHint }}</text>
        <input v-model="nearbyCity" aria-label="查询城市" placeholder="城市，如上海" :maxlength="40" :disabled="session.busy" :focus="manualPlace" />
        <input v-model="nearbyPlace" aria-label="查询地点" placeholder="地点，如人民广场" :maxlength="100" :disabled="session.busy" />
        <button :disabled="session.busy || preparing || !nearbyCity.trim() || !nearbyPlace.trim()" @tap="queryPlace">查询该地点附近</button>
      </view>
      <HumanInputCard v-if="session.humanInput" v-show="session.showHumanInput" :key="session.humanInput.resume_token" :request="session.humanInput" :busy="session.busy || preparing" :error="session.humanError" @submit="submitHuman($event.values, $event.custom_values)" @cancel="cancelHuman" />
      <view class="composer-label">
        <text>{{ waitingLabel ? `请补充${waitingLabel}` : '聊聊你的出行' }}</text><text v-if="session.busy" class="composer-status">回复中…</text>
        <!-- #ifdef MP-WEIXIN -->
        <button v-else class="reset-mini" aria-label="开始新对话" @tap="newChat">新对话 ＋</button>
        <!-- #endif -->
      </view>
      <view class="composer" :class="{ 'is-busy': session.busy }">
        <textarea v-model="draft" class="input" aria-label="输入消息" placeholder="想查哪条线路、哪个站点？" placeholder-class="input-placeholder" :disabled="session.busy" :maxlength="8000" auto-height :show-confirm-bar="false" confirm-type="send" @confirm="send()" />
        <button class="send" :disabled="!canSend" aria-label="发送消息" @tap="send()"><text aria-hidden="true">↑</text></button>
      </view>
      <text class="footnote">交通信息仅供参考，请以实际运营情况为准</text>
    </view>
  </view>
</template>

<style scoped>
.nearby-actions { display:flex; gap:12px; margin-bottom:10px; }
.nearby-actions button { margin:0; background:transparent; color:var(--primary); font-size:12px; line-height:36px; padding:0 8px; }
.nearby-actions button::after { border:0; }
.nearby-form { display:flex; flex-direction:column; gap:10px; margin-bottom:12px; padding:12px; border:1px solid var(--border); border-radius:12px; font-size:13px; }
.nearby-form input { padding:8px; min-height:36px; }
.nearby-form button { margin:0; font-size:13px; }
.new-chat, .suggestion, .retry, .send, .reset-mini { margin: 0; }
.new-chat::after, .suggestion::after, .retry::after, .send::after, .reset-mini::after { border: none; }
.reset-mini { background: transparent; color: var(--muted); font-size: 12px; line-height: 44px; padding: 0 4px; }
.chat-page { height: 100vh; height: 100dvh; max-width: 860px; margin: 0 auto; display: flex; flex-direction: column; padding-top: var(--chat-top-inset, max(var(--status-bar-height, 0px), env(safe-area-inset-top, 0px))); }
.topbar { flex-shrink: 0; min-height: 88px; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 20px 32px; border-bottom: 1px solid var(--border); }
.brand { display: flex; align-items: center; gap: 12px; }
.brand-mark { display: block; flex-shrink: 0; width: 40px; height: 40px; border-radius: 10px; overflow: hidden; }
.brand-name { display: block; font-size: 19px; font-weight: 700; letter-spacing: .5px; }
.brand-caption { display: block; font-size: 11px; letter-spacing: 2px; color: var(--muted); margin-top: 3px; }
.new-chat { background: transparent; border: 1px solid var(--border); border-radius: 22px; font-size: 13px; line-height: 42px; padding: 0 16px; color: var(--muted); cursor: pointer; }
.new-chat[disabled] { opacity: .45; }
.chat-actions { display:flex; gap:8px; align-items:center; }
.chat-actions button { background:transparent; border:0; padding:0 5px; line-height:40px; font-size:11px; color:var(--muted); }
.chat-actions button:after { border:0; }
.page-error { color:var(--error); background:#fff4f2; padding:12px 20px; font-size:12px; line-height:1.6; }
.conversation { flex: 1; height: 0; min-height: 0; }
.welcome { padding: 52px 48px 24px; position: relative; }
.eyebrow { color: var(--primary); font-size: 12px; font-weight: 600; display: flex; align-items: center; gap: 9px; letter-spacing: 1px; }
.small-line { height: 2px; width: 20px; background: var(--primary); }
.welcome-title { display: block; margin-top: 20px; font-size: 48px; line-height: 1.3; font-weight: 650; letter-spacing: -1.5px; white-space: pre-line; position: relative; z-index: 1; }
.welcome-copy { display: block; font-size: 16px; color: var(--muted); line-height: 1.8; margin-top: 18px; white-space: pre-line; }
.route-art { position: absolute; right: 60px; top: 106px; width: 136px; height: 146px; opacity: .8; }
.art-track { position: absolute; border: 2px dashed #a5bbdf; border-left: 0; width: 102px; height: 110px; border-radius: 0 36px 36px 0; top: 17px; left: 4px; }
.art-origin, .art-end { position: absolute; width: 13px; height: 13px; border: 3px solid var(--primary); border-radius: 50%; background: var(--background); z-index: 1; left: 0; }
.art-origin { top: 12px; }.art-end { top: 121px; background: var(--primary); }
.suggestions { margin-top: 36px; max-width: 440px; }
.suggestions-label { color: var(--muted); font-size: 12px; display: block; margin-bottom: 12px; }
.suggestion { display: flex; align-items: center; width: 100%; min-height: 49px; padding: 0 4px; border-bottom: 1px solid var(--border); background: transparent; text-align: left; border-radius: 0; cursor: pointer; }
.suggestion-index { color: #77879c; font-size: 10px; margin-right: 15px; font-variant-numeric: tabular-nums; }.suggestion-text { flex: 1; font-size: 14px; color: var(--ink); }.suggestion-arrow { color: var(--primary); font-size: 19px; margin-left: 10px; }
.messages { padding: 24px 32px 8px; }.conversation-start { display: flex; align-items: center; justify-content: center; gap: 7px; font-size: 11px; color: var(--muted); margin-bottom: 30px; }.start-dot { width: 4px; height: 4px; border-radius: 50%; background: #99abc2; }
.turn { margin-bottom: 28px; }.user-message { background: #e8effd; color: #17396c; border-radius: 18px 18px 4px 18px; padding: 14px 18px; width: fit-content; max-width: 85%; margin-left: auto; font-size: 16px; line-height: 1.7; overflow-wrap: anywhere; white-space: pre-wrap; }
.assistant-message { padding-top: 24px; }.assistant-label { display: flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 10px; }.assistant-mark { display: block; flex-shrink: 0; width: 18px; height: 18px; border-radius: 5px; overflow: hidden; }.replying { display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); min-height: 28px; margin-top: 6px; }.typing-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--primary); animation: breathe 1.2s infinite; }
.failure { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; color: var(--error); font-size: 13px; line-height: 1.6; padding-top: 8px; }.retry { background: transparent; color: var(--primary); padding: 0 8px 0 0; font-size: 13px; line-height: 44px; cursor: pointer; }.retry[disabled] { opacity: .5; }
.scroll-anchor { height: 10px; }.composer-area { flex-shrink: 0; padding: 14px 32px max(16px, env(safe-area-inset-bottom)); background: var(--background); }.composer-label { display: flex; justify-content: space-between; color: var(--muted); font-size: 11px; margin: 0 3px 8px; }.composer-status { color: var(--primary); }.composer { display: flex; align-items: flex-end; padding: 12px; gap: 12px; background: var(--surface); border: 1px solid #cdd9ea; border-radius: 18px; }.composer:focus-within { border-color: var(--primary); }.input { flex: 1; min-width: 0; width: 100%; font-size: 16px; line-height: 24px; min-height: 44px; max-height: 160px; padding: 10px 2px 10px 6px; color: var(--ink); }.input-placeholder { color: #77879c; }.send { flex-shrink: 0; width: 44px; height: 44px; border-radius: 13px; background: var(--primary); color: white; font-size: 26px; line-height: 42px; padding: 0; cursor: pointer; transition: background .16s; }.send[disabled] { background: #dce4f1; color: #8798b0; cursor: default; }.footnote { display: block; text-align: center; color: var(--muted); font-size: 10px; margin-top: 12px; }
@keyframes breathe { 50% { opacity: .3; } }
@media (prefers-reduced-motion: reduce) { .typing-dot { animation: none; }.send { transition: none; } }
@media (max-width: 540px) { .topbar { min-height: 80px; padding: 16px 20px; }.welcome { padding: 38px 26px 18px; }.welcome-title { font-size: 40px; }.welcome-copy { font-size: 15px; }.route-art { right: 24px; top: 96px; width: 90px; transform: scale(.7); transform-origin: right top; }.suggestions { margin-top: 30px; }.messages { padding: 22px 20px 4px; }.composer-area { padding-left: 18px; padding-right: 18px; }.brand-name { font-size: 18px; }.brand-caption { font-size: 10px; }.new-chat { font-size: 12px; padding: 0 13px; }.footnote { font-size: 10px; } }
</style>
