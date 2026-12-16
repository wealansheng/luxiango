<script setup lang="ts">
import { reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { api, prepareCsrf } from '../api';
import { useAuth } from '../store';
const form = reactive({ username: '', password: '' }), busy = ref(false), error = ref(''), router = useRouter(), auth = useAuth();
async function login() { if (!form.username || !form.password) { error.value = '请输入用户名和密码'; return; } busy.value = true; error.value = ''; try { await prepareCsrf(); await api('/auth/login', { method: 'POST', body: form }); await auth.load(); await router.replace('/'); } catch (ex) { error.value = (ex as Error).message; } finally { busy.value = false; } }
</script>
<template><div class="login-page"><section class="login-intro"><a class="brand" href="/admin/"><span class="brand-symbol">路</span><span>路享 Go<small>运营管理平台</small></span></a><div><p class="eyebrow">LUXIANGO CONSOLE</p><h1>看见每一次对话，<br>连接每一段旅程。</h1><p>会话、用户与服务运行，<br>在一个工作空间里有序管理。</p></div><small class="muted">公共交通助手 · 管理工作空间</small></section><section class="login-form-wrap"><div class="login-form"><p class="eyebrow">WELCOME BACK</p><h2>登录管理后台</h2><p class="subtitle">使用管理员账号进入工作空间</p><el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-top:20px" /><el-form label-position="top" @submit.prevent="login"><el-form-item label="用户名"><el-input v-model="form.username" autocomplete="username" placeholder="请输入管理员用户名" size="large" /></el-form-item><el-form-item label="密码"><el-input v-model="form.password" type="password" autocomplete="current-password" show-password placeholder="请输入密码" size="large" @keyup.enter="login" /></el-form-item><el-button type="primary" size="large" :loading="busy" @click="login">登录工作空间</el-button></el-form></div></section></div></template>
