<script setup lang="ts">
import { computed } from 'vue';
import { parseMarkdown } from '../markdown/parse';
import { safePublicUrl } from '../api/safe-url';

const props = defineProps<{ content: string }>();
const document = computed(() => parseMarkdown(props.content));
function openLink(href: string) {
  if (!safePublicUrl(href)) return;
  // #ifdef H5
  window.open(href, '_blank', 'noopener,noreferrer');
  // #endif
  // #ifdef MP-WEIXIN
  uni.setClipboardData({ data: href });
  // #endif
}
function copyCode(code: string) { uni.setClipboardData({ data: code }); }
</script>

<template>
  <view class="markdown">
    <view v-for="(block, index) in document.blocks" :key="index" class="md-block">
      <view v-if="block.type === 'code'" class="md-code">
        <view class="md-code-header">
          <text class="md-code-lang">{{ block.language || '代码' }}</text>
          <button class="md-copy" @tap="copyCode(block.code)">复制</button>
        </view>
        <scroll-view class="md-code-scroll" scroll-x>
          <text class="md-code-text" selectable>{{ block.code }}</text>
        </scroll-view>
      </view>
      <scroll-view v-else-if="block.type === 'table'" class="md-table-scroll" scroll-x>
        <view :style="{ width: `${block.width}px`, minWidth: '100%' }">
          <rich-text class="md-rich" :nodes="block.nodes" :user-select="true" :selectable="true" />
        </view>
      </scroll-view>
      <rich-text v-else class="md-rich" :nodes="block.nodes" :user-select="true" :selectable="true" />
    </view>
    <view v-if="document.links.length" class="md-links">
      <button v-for="link in document.links" :key="link.href" class="md-link-button" @tap="openLink(link.href)">
        <text class="md-link-label">{{ link.label }}</text>
        <!-- #ifdef H5 --><text class="md-link-action">打开 ↗</text><!-- #endif -->
        <!-- #ifdef MP-WEIXIN --><text class="md-link-action">复制链接</text><!-- #endif -->
      </button>
    </view>
  </view>
</template>

<style scoped>
.markdown { display: block; min-width: 0; max-width: 100%; font-size: 16px; line-height: 1.8; color: var(--ink); overflow-wrap: anywhere; }
.md-block { display: block; min-width: 0; margin-bottom: 6px; }
.md-rich { display: block; line-height: 1.8; overflow-wrap: anywhere; }
.md-code { margin: 12px 0; background: #edf2f8; border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
.md-code-header { display: flex; align-items: center; justify-content: space-between; padding: 2px 14px; border-bottom: 1px solid var(--border); }
.md-code-lang { color: var(--muted); font-size: 12px; line-height: 28px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.md-copy { flex-shrink: 0; margin: 0; padding: 0 10px; min-height: 44px; line-height: 44px; font-size: 12px; color: var(--primary); background: transparent; border: none; cursor: pointer; }
.md-copy::after, .md-link-button::after { border: none; }
.md-code-scroll, .md-table-scroll { display: block; width: 100%; }
.md-code-text { display: inline-block; min-width: 100%; box-sizing: border-box; padding: 14px; font-family: Consolas, Menlo, monospace; font-size: 13px; line-height: 1.7; color: #23354d; white-space: pre; overflow-wrap: normal; word-break: normal; }
.md-table-scroll { margin: 12px 0; }
.md-links { margin-top: 12px; border-top: 1px solid var(--border); }
.md-link-button { display: flex; align-items: center; gap: 12px; margin: 0; width: 100%; padding: 0; min-height: 44px; background: transparent; color: var(--primary); text-align: left; line-height: 1.6; cursor: pointer; }
.md-link-label { flex: 1; min-width: 0; padding: 10px 0; font-size: 13px; overflow-wrap: anywhere; }
.md-link-action { flex-shrink: 0; font-size: 11px; color: var(--muted); }
</style>
