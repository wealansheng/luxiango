<script setup lang="ts">
import type { RouteData } from '../types/chat';
import { routeUrl } from '../api/route';

const props = defineProps<{ route: RouteData; leg?: number }>();
function open() {
  // #ifdef H5
  window.open(routeUrl(props.route), '_blank', 'noopener,noreferrer');
  // #endif
  // #ifdef MP-WEIXIN
  const destination = props.route.destination;
  uni.openLocation({ latitude: destination.latitude, longitude: destination.longitude, name: destination.name,
    address: destination.address, scale: 16, fail: () => uni.showToast({ title: '地图打开失败，可复制路线链接', icon: 'none' }) });
  // #endif
}
function copy() { uni.setClipboardData({ data: routeUrl(props.route) }); }
</script>

<template>
  <view class="route-card">
    <text v-if="leg" class="route-leg">第 {{ leg }} 段</text>
    <text class="route-title">{{ route.origin.name }} → {{ route.destination.name }}</text>
    <text v-if="route.lines.length" class="route-lines">{{ route.lines.join(' → ') }}</text>
    <text class="route-summary">约 {{ Math.ceil(route.duration_seconds / 60) }} 分钟 · 换乘 {{ route.transfers }} 次<text v-if="route.walking_distance_meters !== null"> · 步行约 {{ Math.round(route.walking_distance_meters) }} 米</text></text>
    <view class="route-actions">
      <button @tap="open">
        <!-- #ifdef H5 -->查看地图路线 ↗<!-- #endif -->
        <!-- #ifdef MP-WEIXIN -->查看目的地<!-- #endif -->
      </button>
      <button @tap="copy">复制路线链接</button>
    </view>
    <text class="route-note">地图打开后会重新计算路线，请以当时运营情况为准。</text>
  </view>
</template>

<style scoped>
.route-card { margin-top: 14px; padding: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; }
.route-leg { display:block; margin-bottom:6px; color:var(--primary); font-size:12px; }
.route-title { display: block; font-size: 15px; line-height: 1.6; color: var(--ink); font-weight: 600; overflow-wrap: anywhere; }
.route-lines { display: block; color: var(--primary); font-size: 14px; line-height: 1.7; margin-top: 8px; }
.route-summary, .route-note { display: block; color: var(--muted); font-size: 12px; line-height: 1.7; margin-top: 8px; }
.route-note { font-size: 11px; }
.route-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.route-actions button { margin: 0; min-height: 44px; padding: 0 12px; line-height: 44px; font-size: 13px; background: transparent; color: var(--primary); border: 1px solid var(--border); border-radius: 9px; }
.route-actions button::after { border: none; }
</style>
