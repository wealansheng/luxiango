<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue';
import { onHide, onUnload } from '@dcloudio/uni-app';
import { ChatSession } from '../../api/session';
import { openChatStream } from '../../platform/stream';
import HumanInputCard from '../../components/HumanInputCard.vue';
import SourceReferences from '../../components/SourceReferences.vue';
import { cardFor } from '../../api/human';

const session = reactive(new ChatSession(openChatStream));
const draft = ref('');
const bottom = ref('');
const canSend = computed(() => !!draft.value.trim() && !session.busy);
const waitingLabel = computed(() => session.showHumanInput && session.humanInput ? cardFor(session.humanInput).fields
  .filter(field => !field.visible_when).map(field => field.label).join('、') : '');
const suggestions = ['查询上海 71 路公交', '人民广场有哪些站点？', '支持查询哪些城市？'];

function send(text = draft.value) {
  if (session.send(text)) draft.value = '';
}
function newChat() { session.reset(); draft.value = ''; }
watch(() => [session.turns.map(turn => `${turn.assistant}${turn.status}${turn.stage}${turn.sources.length}`).join(''), session.humanInput?.resume_token], async () => {
  bottom.value = '';
  await nextTick();
  bottom.value = 'chat-bottom';
});
onHide(() => session.dispose());
onUnload(() => session.dispose());
</script>

<template>
  <view class="chat-page">
    <view class="topbar">
      <view class="brand">
        <view class="brand-mark" aria-hidden="true"><view class="route-line" /><view class="route-dot" /></view>
        <view><text class="brand-name">路享 Go</text><text class="brand-caption">公共交通助手</text></view>
      </view>
      <!-- #ifndef MP-WEIXIN -->
      <button class="new-chat" :disabled="session.busy" aria-label="开始新对话" @tap="newChat">＋ 新对话</button>
      <!-- #endif -->
    </view>

    <scroll-view class="conversation" scroll-y :scroll-into-view="bottom" :scroll-with-animation="false">
      <view v-if="!session.turns.length" class="welcome">
        <view class="eyebrow"><view class="small-line" /> 每一程，都从这里开始</view>
        <text class="welcome-title">{{ '下一站，\n想去哪里？' }}</text>
        <text class="welcome-copy">{{ '找线路、查站点，\n和我聊聊你的出行。' }}</text>
        <view class="route-art" aria-hidden="true"><view class="art-origin" /><view class="art-track" /><view class="art-end" /></view>
        <view class="suggestions">
          <text class="suggestions-label">你可以这样问</text>
          <button v-for="(suggestion, index) in suggestions" :key="suggestion" class="suggestion" @tap="send(suggestion)">
            <text class="suggestion-index">0{{ index + 1 }}</text><text class="suggestion-text">{{ suggestion }}</text><text class="suggestion-arrow" aria-hidden="true">↗</text>
          </button>
        </view>
      </view>

      <view v-else class="messages">
        <view class="conversation-start"><view class="start-dot" /> 这次出行，一起想想</view>
        <view v-for="(turn, index) in session.turns" :key="turn.id" class="turn">
          <view class="user-message"><text selectable>{{ turn.user }}</text></view>
          <view class="assistant-message">
            <view class="assistant-label"><view class="assistant-mark" /> 路享 Go</view>
            <text v-if="turn.assistant" class="answer" selectable>{{ turn.assistant }}</text>
            <view v-if="turn.status === 'streaming'" class="replying" role="status"><view class="typing-dot" /><text>{{ turn.stage || (turn.assistant ? '正在回复' : '正在想一想') }}</text></view>
            <SourceReferences v-if="turn.sources.length" :sources="turn.sources" />
            <view v-if="turn.status === 'failed'" class="failure" role="alert">
              <text>{{ turn.error }}</text>
              <button v-if="index === session.turns.length - 1" class="retry" :disabled="session.busy" @tap="session.retry(turn.id)">重新发送 ↗</button>
            </view>
          </view>
        </view>
      </view>
      <view id="chat-bottom" class="scroll-anchor" />
    </scroll-view>

    <view class="composer-area">
      <HumanInputCard v-if="session.humanInput" v-show="session.showHumanInput" :key="session.humanInput.resume_token" :request="session.humanInput" :busy="session.busy" :error="session.humanError" @submit="session.submitHuman($event)" @cancel="session.cancelHuman()" />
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
.new-chat, .suggestion, .retry, .send, .reset-mini { margin: 0; }
.new-chat::after, .suggestion::after, .retry::after, .send::after, .reset-mini::after { border: none; }
.reset-mini { background: transparent; color: var(--muted); font-size: 12px; line-height: 44px; padding: 0 4px; }
.chat-page { height: 100vh; height: 100dvh; max-width: 860px; margin: 0 auto; display: flex; flex-direction: column; padding-top: var(--status-bar-height, 0px); }
.topbar { flex-shrink: 0; min-height: 88px; display: flex; align-items: center; justify-content: space-between; padding: 20px 32px; border-bottom: 1px solid var(--border); }
.brand { display: flex; align-items: center; gap: 12px; }
.brand-mark { width: 40px; height: 40px; border-radius: 12px; background: var(--primary); position: relative; overflow: hidden; }
.route-line { position: absolute; width: 18px; height: 30px; border-left: 3px solid white; border-top: 3px solid white; border-radius: 9px 0 0 0; top: 14px; left: 17px; transform: rotate(22deg); }
.route-dot { position: absolute; width: 7px; height: 7px; border: 2px solid white; background: var(--primary); border-radius: 50%; top: 10px; left: 24px; }
.brand-name { display: block; font-size: 19px; font-weight: 700; letter-spacing: .5px; }
.brand-caption { display: block; font-size: 11px; letter-spacing: 2px; color: var(--muted); margin-top: 3px; }
.new-chat { background: transparent; border: 1px solid var(--border); border-radius: 22px; font-size: 13px; line-height: 42px; padding: 0 16px; color: var(--muted); cursor: pointer; }
.new-chat[disabled] { opacity: .45; }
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
.assistant-message { padding-top: 24px; }.assistant-label { display: flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 10px; }.assistant-mark { width: 10px; height: 10px; border-radius: 4px; border: 2px solid var(--primary); transform: rotate(-12deg); }.answer { display: block; font-size: 16px; line-height: 1.9; white-space: pre-wrap; overflow-wrap: anywhere; }.replying { display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); min-height: 28px; margin-top: 6px; }.typing-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--primary); animation: breathe 1.2s infinite; }
.failure { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; color: var(--error); font-size: 13px; line-height: 1.6; padding-top: 8px; }.retry { background: transparent; color: var(--primary); padding: 0 8px 0 0; font-size: 13px; line-height: 44px; cursor: pointer; }.retry[disabled] { opacity: .5; }
.scroll-anchor { height: 10px; }.composer-area { flex-shrink: 0; padding: 14px 32px max(16px, env(safe-area-inset-bottom)); background: var(--background); }.composer-label { display: flex; justify-content: space-between; color: var(--muted); font-size: 11px; margin: 0 3px 8px; }.composer-status { color: var(--primary); }.composer { display: flex; align-items: flex-end; padding: 12px; gap: 12px; background: var(--surface); border: 1px solid #cdd9ea; border-radius: 18px; }.composer:focus-within { border-color: var(--primary); }.input { flex: 1; min-width: 0; width: 100%; font-size: 16px; line-height: 24px; min-height: 44px; max-height: 160px; padding: 10px 2px 10px 6px; color: var(--ink); }.input-placeholder { color: #77879c; }.send { flex-shrink: 0; width: 44px; height: 44px; border-radius: 13px; background: var(--primary); color: white; font-size: 26px; line-height: 42px; padding: 0; cursor: pointer; transition: background .16s; }.send[disabled] { background: #dce4f1; color: #8798b0; cursor: default; }.footnote { display: block; text-align: center; color: var(--muted); font-size: 10px; margin-top: 12px; }
@keyframes breathe { 50% { opacity: .3; } }
@media (prefers-reduced-motion: reduce) { .typing-dot { animation: none; }.send { transition: none; } }
@media (max-width: 540px) { .topbar { min-height: 80px; padding: 16px 20px; }.welcome { padding: 38px 26px 18px; }.welcome-title { font-size: 40px; }.welcome-copy { font-size: 15px; }.route-art { right: 24px; top: 96px; width: 90px; transform: scale(.7); transform-origin: right top; }.suggestions { margin-top: 30px; }.messages { padding: 22px 20px 4px; }.composer-area { padding-left: 18px; padding-right: 18px; }.brand-name { font-size: 18px; }.brand-caption { font-size: 10px; }.new-chat { font-size: 12px; padding: 0 13px; }.footnote { font-size: 10px; } }
</style>
