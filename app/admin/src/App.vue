<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router';
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import type { MenuInstance } from 'element-plus';
import { useAuth } from './store';
import { Expand, Fold, SwitchButton } from '@element-plus/icons-vue';
import SidebarMenu from './components/SidebarMenu.vue';
import { menuTrail } from './access';
const auth = useAuth(), route = useRoute(), router = useRouter();
const menu = ref<MenuInstance>(), collapsed = ref(false);
const trail = computed(() => menuTrail(auth.menuTree, route.path));
const openDirectories = computed(() => trail.value.filter(item => item.kind === 'directory').map(item => 'directory:' + item.id));
watch([openDirectories, collapsed], async () => { await nextTick(); if (!collapsed.value) openDirectories.value.forEach(id => menu.value?.open(id)); }, { immediate: true });
const narrow = window.matchMedia('(max-width: 760px)');
function resize() { collapsed.value = narrow.matches; }
onMounted(() => { resize(); narrow.addEventListener('change', resize); });
onUnmounted(() => narrow.removeEventListener('change', resize));
async function logout() { try { await auth.logout(); await router.replace('/login'); } catch (error) { ElMessage.error((error as Error).message); } }
</script>
<template>
  <router-view v-if="route.meta.public" />
  <div v-else class="shell">
    <aside class="sidebar" :class="{ 'is-collapsed': collapsed }"><a class="brand" href="/admin/"><span class="brand-symbol">路</span><span>路享 Go<small>运营管理平台</small></span></a>
      <div class="nav-caption">工作空间</div><el-menu ref="menu" :default-active="route.path" :default-openeds="openDirectories" :collapse="collapsed" :collapse-transition="false" router background-color="transparent" text-color="#b9c7dc" active-text-color="#fff"><SidebarMenu :items="auth.menuTree" /></el-menu>
      <div class="sidebar-foot"><span class="status-dot" /> 路享 Go · 控制台</div>
    </aside>
    <main class="workspace"><header class="topbar"><div class="navigation-heading"><el-button text :icon="collapsed ? Expand : Fold" :aria-label="collapsed ? '展开菜单' : '折叠菜单'" @click="collapsed = !collapsed" /><el-breadcrumb separator="/"><el-breadcrumb-item>工作空间</el-breadcrumb-item><template v-if="trail.length"><el-breadcrumb-item v-for="item in trail" :key="item.id">{{ item.name }}</el-breadcrumb-item></template><el-breadcrumb-item v-else>{{ route.meta.title }}</el-breadcrumb-item></el-breadcrumb></div><div class="account"><span class="avatar">{{ auth.user?.display_name.slice(0, 1) }}</span><span>{{ auth.user?.display_name }}</span><el-button text @click="router.push('/password')">修改密码</el-button><el-button text :icon="SwitchButton" @click="logout">退出</el-button></div></header>
      <section class="page-content"><router-view :key="route.path" /></section><footer class="footer">路享 Go · 让每一程有据可循</footer>
    </main>
  </div>
</template>
