<script setup lang="ts">
import { ref } from 'vue';
import type { Source } from '../types/chat';
import { safeSourceUrl } from '../api/sources';
defineProps<{ sources: Source[] }>();
const expanded = ref(false);
function open(url: string) {
  if (!safeSourceUrl(url)) return;
  // #ifdef H5
  window.open(url, '_blank', 'noopener,noreferrer');
  // #endif
  // #ifdef MP-WEIXIN
  uni.setClipboardData({ data: url });
  // #endif
}
function date(value: string) { return value.replace('T', ' ').slice(0, 16); }
</script>

<template>
  <view class="references">
    <button class="references-toggle" :aria-expanded="expanded" @tap="expanded = !expanded">{{ expanded ? '收起' : '查看' }}联网来源 · {{ sources.length }} <text aria-hidden="true">{{ expanded ? '−' : '＋' }}</text></button>
    <view v-if="expanded" class="reference-list">
      <view v-for="source in sources" :key="source.id" class="reference">
        <text class="reference-title">[{{ source.id }}] {{ source.title }}</text>
        <text class="reference-site">{{ source.site_name }}</text>
        <text class="reference-date">{{ source.published_at ? `发布：${date(source.published_at)}` : '发布时间未知' }} · 检索：{{ date(source.retrieved_at) }}</text>
        <button class="reference-open" @tap="open(source.url)">
          <!-- #ifdef H5 -->打开来源 ↗<!-- #endif -->
          <!-- #ifdef MP-WEIXIN -->复制来源链接<!-- #endif -->
        </button>
      </view>
    </view>
  </view>
</template>

<style scoped>
.references { margin-top: 14px; border-top: 1px solid var(--border); }
.references-toggle { display: flex; justify-content: space-between; align-items: center; width: 100%; min-height: 44px; margin: 0; padding: 0; background: transparent; color: var(--primary); text-align: left; font-size: 13px; line-height: 44px; cursor: pointer; }
.references-toggle::after, .reference-open::after { border: none; }
.reference { padding: 12px 0; border-top: 1px solid var(--border); }
.reference-title { display: block; color: var(--ink); font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.reference-site, .reference-date { display: block; color: var(--muted); font-size: 12px; line-height: 1.7; margin-top: 4px; overflow-wrap: anywhere; }
.reference-open { display: inline-block; min-height: 44px; margin: 4px 0 0; padding: 0 12px; color: var(--primary); background: var(--surface); border: 1px solid var(--border); border-radius: 9px; font-size: 13px; line-height: 44px; cursor: pointer; }
</style>
