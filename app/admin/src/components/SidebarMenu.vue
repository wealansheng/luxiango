<script setup lang="ts">
import type { MenuNode } from '../utils/access';
import { menuIcon } from '../utils/menu-icons';
defineProps<{ items: MenuNode[] }>();
</script>

<template>
  <template v-for="item in items" :key="item.id">
    <el-sub-menu v-if="item.kind === 'directory'" :index="'directory:' + item.id" popper-class="admin-menu-popup">
      <template #title><el-icon><component :is="menuIcon(item)" /></el-icon><span>{{ item.name }}</span></template>
      <SidebarMenu :items="item.children" />
    </el-sub-menu>
    <el-menu-item v-else :index="item.route"><el-icon><component :is="menuIcon(item)" /></el-icon><template #title>{{ item.name }}</template></el-menu-item>
  </template>
</template>
