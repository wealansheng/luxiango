<script setup lang="ts">
import { computed } from 'vue';
import { parseMarkdown } from '../markdown/parse';
import type { MarkdownAlign, MarkdownListItem, MarkdownSpan } from '../markdown/parse';
import { safeSourceUrl } from '../api/sources';

const props = defineProps<{ content: string }>();
const blocks = computed(() => parseMarkdown(props.content));

function spanClass(span: MarkdownSpan): string {
  const classes = ['md-span'];
  if (span.bold) classes.push('md-bold');
  if (span.italic) classes.push('md-em');
  if (span.strike) classes.push('md-del');
  if (span.code) classes.push('md-inline-code');
  if (span.href) classes.push('md-link');
  return classes.join(' ');
}

function itemStyle(item: MarkdownListItem) {
  return { paddingLeft: `${Math.min(item.depth, 8) * 18}px` };
}

function alignClass(align?: MarkdownAlign): string {
  return align === 'center' ? 'md-center' : align === 'right' ? 'md-right' : '';
}

function openLink(href?: string) {
  if (!href || !safeSourceUrl(href)) return;
  // #ifdef H5
  window.open(href, '_blank', 'noopener,noreferrer');
  // #endif
  // #ifdef MP-WEIXIN
  uni.setClipboardData({ data: href });
  // #endif
}

function copyCode(code: string) {
  uni.setClipboardData({ data: code });
}
</script>

<template>
  <view class="markdown">
    <view v-for="(block, index) in blocks" :key="index" class="md-block">
      <view v-if="block.type === 'paragraph'" class="md-paragraph">
        <text class="md-text" selectable><text v-for="(span, si) in block.spans" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text>
      </view>
      <view v-else-if="block.type === 'heading'" :class="['md-heading', 'md-h' + block.level]">
        <text class="md-text" selectable><text v-for="(span, si) in block.spans" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text>
      </view>
      <view v-else-if="block.type === 'code'" class="md-code">
        <view class="md-code-header">
          <text class="md-code-lang">{{ block.language || '代码' }}</text>
          <button class="md-copy" @tap="copyCode(block.code)">复制</button>
        </view>
        <scroll-view class="md-code-scroll" scroll-x>
          <text class="md-code-text" selectable>{{ block.code }}</text>
        </scroll-view>
      </view>
      <view v-else-if="block.type === 'list'" class="md-list">
        <view v-for="(item, ii) in block.items" :key="ii" class="md-list-item" :style="itemStyle(item)">
          <text class="md-list-marker" :class="{ 'md-ordered': item.ordered }">{{ item.marker }}</text>
          <view class="md-list-body"><text class="md-text" selectable><text v-for="(span, si) in item.spans" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text></view>
        </view>
      </view>
      <view v-else-if="block.type === 'quote'" class="md-quote">
        <text class="md-text" selectable><text v-for="(span, si) in block.spans" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text>
      </view>
      <view v-else-if="block.type === 'table'" class="md-table-scroll">
        <scroll-view class="md-table-scroll-x" scroll-x>
          <view class="md-table">
            <view class="md-table-row md-table-head">
              <view v-for="(cell, ci) in block.header" :key="ci" :class="['md-table-cell', ci === 0 ? 'md-cell-first' : '', alignClass(block.align[ci])]">
                <text class="md-table-text" selectable><text v-for="(span, si) in cell" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text>
              </view>
            </view>
            <view v-for="(row, ri) in block.rows" :key="ri" class="md-table-row">
              <view v-for="(cell, ci) in row" :key="ci" :class="['md-table-cell', ci === 0 ? 'md-cell-first' : '', alignClass(block.align[ci])]">
                <text class="md-table-text" selectable><text v-for="(span, si) in cell" :key="si" :class="spanClass(span)" @tap="openLink(span.href)">{{ span.text }}</text></text>
              </view>
            </view>
          </view>
        </scroll-view>
      </view>
      <view v-else-if="block.type === 'divider'" class="md-divider" />
    </view>
  </view>
</template>

<style scoped>
.markdown { display: block; font-size: 16px; line-height: 1.9; color: var(--ink); overflow-wrap: anywhere; }
.md-block { display: block; }
.md-text { display: block; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; }
.md-span { white-space: pre-wrap; overflow-wrap: anywhere; }
.md-bold { font-weight: 700; }
.md-em { font-style: italic; }
.md-del { text-decoration: line-through; }
.md-inline-code { font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace; font-size: .88em; color: #1e3a5f; background: #eef2f8; border-radius: 4px; padding: 1px 5px; }
.md-link { color: var(--primary); text-decoration: underline; }
.md-paragraph { margin: 0 0 10px; }
.md-heading { margin: 16px 0 8px; line-height: 1.5; font-weight: 700; color: var(--ink); }
.md-heading .md-text { line-height: 1.5; font-weight: 700; }
.md-h1 { font-size: 22px; }
.md-h2 { font-size: 20px; }
.md-h3 { font-size: 18px; }
.md-h4, .md-h5, .md-h6 { font-size: 16px; }
.md-code { margin: 10px 0; background: #f1f5fb; border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
.md-code-header { display: flex; align-items: center; justify-content: space-between; padding: 4px 12px; border-bottom: 1px solid var(--border); }
.md-code-lang { color: var(--muted); font-size: 11px; line-height: 24px; letter-spacing: .4px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.md-copy { flex-shrink: 0; margin: 0; padding: 0 8px; min-height: 28px; line-height: 28px; font-size: 11px; color: var(--primary); background: transparent; border: none; border-radius: 6px; cursor: pointer; }
.md-copy::after { border: none; }
.md-code-scroll { width: 100%; }
.md-code-text { display: inline-block; min-width: 100%; box-sizing: border-box; padding: 12px 14px; font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace; font-size: 13px; line-height: 1.65; color: #1f2d3d; white-space: pre; overflow-wrap: normal; word-break: normal; }
.md-list { margin: 8px 0; }
.md-list-item { display: flex; align-items: flex-start; margin: 4px 0; }
.md-list-marker { flex-shrink: 0; min-width: 22px; padding-right: 4px; color: var(--muted); font-size: 15px; line-height: 1.9; }
.md-list-marker.md-ordered { min-width: 28px; font-variant-numeric: tabular-nums; }
.md-list-body { flex: 1; min-width: 0; }
.md-quote { margin: 10px 0; padding: 2px 0 2px 12px; border-left: 3px solid #b9c9e2; color: var(--muted); }
.md-table-scroll { margin: 10px 0; }
.md-table-scroll-x { width: 100%; }
.md-table { display: inline-block; min-width: 100%; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; background: var(--surface); }
.md-table-row { display: flex; border-top: 1px solid var(--border); }
.md-table-head { background: #eef3fb; border-top: none; }
.md-table-cell { flex: 1; min-width: 108px; padding: 8px 10px; border-left: 1px solid var(--border); }
.md-cell-first { border-left: none; }
.md-table-head .md-table-cell { font-weight: 600; }
.md-table-text { display: block; font-size: 13px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.md-center { text-align: center; }
.md-right { text-align: right; }
.md-divider { height: 1px; margin: 14px 0; background: var(--border); }
</style>
