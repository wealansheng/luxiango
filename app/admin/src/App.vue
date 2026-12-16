<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { useAuth } from './store';
import { Grid, User, Setting, ChatDotRound, DataAnalysis, Monitor, Document, SwitchButton } from '@element-plus/icons-vue';
const auth = useAuth(), route = useRoute(), router = useRouter();
const icons: Record<string, any> = { Dashboard: Grid, Admins: User, Roles: Setting, Permissions: Setting, Dictionaries: Document, Users: User, Conversations: ChatDotRound, Usage: DataAnalysis, Requests: Document, Logs: Document, Online: Monitor, Services: Monitor };
async function logout() { try { await auth.logout(); await router.replace('/login'); } catch (error) { ElMessage.error((error as Error).message); } }
</script>
<template>
  <router-view v-if="route.meta.public" />
  <div v-else class="shell">
    <aside class="sidebar"><a class="brand" href="/admin/"><span class="brand-symbol">路</span><span>路享 Go<small>运营管理平台</small></span></a>
      <div class="nav-caption">工作空间</div><el-menu :default-active="route.path" router background-color="transparent" text-color="#b9c7dc" active-text-color="#fff"><el-menu-item v-for="menu in auth.menus" :key="menu.route" :index="menu.route"><el-icon><component :is="icons[menu.component] || Document" /></el-icon><span>{{ menu.name }}</span></el-menu-item></el-menu>
      <div class="sidebar-foot"><span class="status-dot" /> 路享 Go · 控制台</div>
    </aside>
    <main class="workspace"><header class="topbar"><el-breadcrumb separator="/"><el-breadcrumb-item>工作空间</el-breadcrumb-item><el-breadcrumb-item>{{ route.meta.title }}</el-breadcrumb-item></el-breadcrumb><div class="account"><span class="avatar">{{ auth.user?.display_name.slice(0, 1) }}</span><span>{{ auth.user?.display_name }}</span><el-button text @click="router.push('/password')">修改密码</el-button><el-button text :icon="SwitchButton" @click="logout">退出</el-button></div></header>
      <section class="page-content"><router-view :key="route.path" /></section><footer class="footer">路享 Go · 让每一程有据可循</footer>
    </main>
  </div>
</template>
