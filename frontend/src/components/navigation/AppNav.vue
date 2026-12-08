<template>
  <header class="app-nav">
    <RouterLink class="app-nav__brand" to="/agent" aria-label="前往 AI 助手"><AppIcon name="book" :size="27" /><strong>KnowAgent</strong></RouterLink>
    <nav class="app-nav__links" aria-label="主导航">
      <RouterLink to="/agent" :class="{ 'is-active': route.name === 'agent' }"><AppIcon name="spark" :size="18" /><span>对话</span></RouterLink>
      <RouterLink to="/knowledge" :class="{ 'is-active': route.name === 'knowledge' }"><AppIcon name="library" :size="18" /><span>知识库</span></RouterLink>
    </nav>
    <div class="app-nav__right"><slot /><div class="app-nav__account"><button class="app-nav__logout" type="button" :disabled="pending" :aria-label="`退出登录（${auth.user?.username || ''}）`" @click="handleLogout"><AppIcon name="logout" :size="17" /><span>{{ pending ? '退出中' : '退出登录' }}</span></button><p v-if="logoutError" class="app-nav__error" role="alert">{{ logoutError }}</p></div></div>
  </header>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { auth, logout } from '../../features/auth/session'
import AppIcon from '../common/AppIcon.vue'
const route = useRoute()
const pending = ref(false)
const logoutError = ref('')
async function handleLogout() {
  if (pending.value) return
  pending.value = true; logoutError.value = ''
  try { await logout() } catch { logoutError.value = '退出失败，请检查网络后重试' }
  finally { pending.value = false }
}
</script>
<style scoped>
.app-nav { position:relative; z-index:10; display:flex; min-height:72px; flex:none; align-items:center; gap:32px; padding:12px 32px; border-bottom:1px solid var(--ka-border); color:var(--ka-text); background:var(--ka-surface-solid); }
.app-nav__brand,.app-nav__links,.app-nav__links a,.app-nav__right,.app-nav__logout { display:flex; align-items:center; }.app-nav__brand { flex:none; gap:8px; font-size:21px; }.app-nav__brand svg { color:var(--ka-primary-hover); }.app-nav__links { gap:8px; }.app-nav__links a { gap:8px; padding:10px 14px; border-radius:13px; font-size:14px; white-space:nowrap; }.app-nav__links a:hover { background:var(--ka-page-highlight); }.app-nav__links .is-active { color:var(--ka-primary-hover); background:var(--ka-primary-soft); font-weight:700; }.app-nav__right { min-width:0; gap:10px; margin-left:auto; }.app-nav__account { position:relative; flex:none; }.app-nav__logout { gap:7px; padding:9px 14px; border:1px solid var(--ka-border); border-radius:999px; color:var(--ka-text-secondary); background:var(--ka-surface); font-size:13px; font-weight:700; white-space:nowrap; }.app-nav__logout:hover { border-color:var(--ka-primary); color:var(--ka-primary-hover); background:var(--ka-primary-soft); }.app-nav__logout:focus-visible,.app-nav__links a:focus-visible,.app-nav__brand:focus-visible { outline:2px solid var(--ka-primary); outline-offset:3px; }.app-nav__error { position:absolute; top:100%; right:0; z-index:12; width:200px; margin:8px 0 0; padding:9px 12px; border-radius:10px; color:#a34f40; background:var(--ka-surface-solid); box-shadow:0 8px 24px var(--ka-shadow); font-size:12px; }
@media (max-width:767px) { .app-nav { min-height:64px; gap:8px; padding:10px 12px; }.app-nav__brand { font-size:17px; gap:5px; }.app-nav__links { gap:2px; }.app-nav__links a { gap:4px; padding:8px; font-size:13px; }.app-nav__right { gap:5px; }.app-nav__logout { width:36px; height:36px; justify-content:center; padding:0; }.app-nav__logout span { display:none; } }
@media (max-width:560px) { .app-nav { flex-wrap:wrap; }.app-nav__brand { margin-right:auto; }.app-nav__right { width:100%; justify-content:flex-end; }.app-nav__links a { padding:7px; } }
</style>
