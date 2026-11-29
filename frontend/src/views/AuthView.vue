<template>
  <main class="auth-page">
    <form class="auth-card" @submit.prevent="submit">
      <h1>KnowAgent</h1><p>你的个人知识与学习助手</p>
      <h2>{{ isRegister ? '创建账号' : '登录账号' }}</h2>
      <label>用户名<input v-model="username" required autocomplete="username" minlength="3" maxlength="32" /></label>
      <label>密码<input v-model="password" required type="password" :autocomplete="isRegister ? 'new-password' : 'current-password'" minlength="15" maxlength="128" /></label>
      <p v-if="isRegister" class="auth-hint">请妥善保管密码，当前版本暂不支持自助找回。</p>
      <p v-if="error" class="auth-error" role="alert">{{ error }}</p>
      <button class="auth-submit" type="submit" :disabled="pending">{{ pending ? '处理中…' : isRegister ? '注册并登录' : '登录' }}</button>
      <RouterLink :to="{ name: isRegister ? 'login' : 'register', query: route.query }">{{ isRegister ? '已有账号？去登录' : '没有账号？创建账号' }}</RouterLink>
    </form>
  </main>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { submitAuth } from '../features/auth/session'
const route = useRoute()
const router = useRouter()
const isRegister = computed(() => route.name === 'register')
const username = ref('')
const password = ref('')
const error = ref('')
const pending = ref(false)
async function submit() {
  pending.value = true
  error.value = ''
  try {
    await submitAuth(isRegister.value ? 'register' : 'login', username.value, password.value)
    const target = typeof route.query.redirect === 'string' ? route.query.redirect : '/agent'
    await router.replace(target.startsWith('/') && !target.startsWith('//') ? target : '/agent')
  } catch (e) { error.value = e instanceof Error ? e.message : '认证失败，请稍后重试' }
  finally { pending.value = false; password.value = '' }
}
</script>
<style scoped>
.auth-page { min-height:100vh; display:grid; place-items:center; padding:24px; background:#f5f2eb; }
.auth-card { display:grid; gap:16px; width:min(100%,420px); padding:36px; background:white; border:1px solid #ded9ce; border-radius:18px; box-shadow:0 12px 40px #37302112; }
.auth-card h1,.auth-card h2,.auth-card p { margin:0; }
.auth-card label { display:grid; gap:8px; font-weight:600; }
.auth-card input { width:100%; padding:12px; border:1px solid #b9b3a8; border-radius:8px; }
.auth-submit { padding:12px; border:0; border-radius:8px; background:#315e4b; color:white; }
.auth-hint { font-size:13px; color:#665e50; }.auth-error { color:#ae3028; }.auth-card a { color:#315e4b; text-align:center; }
</style>
