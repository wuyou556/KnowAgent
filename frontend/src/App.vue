<template>
  <RouterView v-if="route.meta.public" />
  <template v-else-if="auth.user && auth.checked">
    <button class="account-logout" type="button" @click="handleLogout">退出登录（{{ auth.user.username }}）</button>
    <p v-if="logoutError" class="logout-error" role="alert">{{ logoutError }}</p>
    <AppShell :key="`${auth.user.id}:${auth.generation}`" />
  </template>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppShell from './app/AppShell.vue'
import { auth, logout } from './features/auth/session'
const route = useRoute()
const logoutError = ref('')
async function handleLogout() { try { logoutError.value = ''; await logout() } catch { logoutError.value = '退出失败，请检查网络后重试' } }
</script>
<style scoped>
.logout-error { position:fixed; right:12px; top:42px; z-index:101; color:#ae3028; background:#fff; }
.account-logout { position:fixed; right:12px; top:8px; z-index:100; border:1px solid #c7c1b5; border-radius:6px; padding:6px 10px; background:#fff; color:#315e4b; font-size:12px; }
</style>
