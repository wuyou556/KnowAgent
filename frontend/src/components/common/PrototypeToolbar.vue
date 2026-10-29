<template>
  <details v-if="isDevelopment" class="prototype-toolbar">
    <summary>◈ 原型预览 <span>展开切换状态</span></summary>
    <div class="prototype-toolbar__body">
      <p>仅供设计评审 · 所有操作均为本地模拟</p>
      <div class="prototype-toolbar__controls"><slot /></div>
      <nav aria-label="原型页面快捷入口">
        <RouterLink to="/knowledge">知识库</RouterLink>
        <RouterLink to="/upload">上传</RouterLink>
        <RouterLink to="/sources/source-python-001">状态</RouterLink>
        <RouterLink to="/sources/source-python-001/confirm">草稿</RouterLink>
        <RouterLink to="/preview-not-found">404</RouterLink>
      </nav>
    </div>
  </details>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
const isDevelopment = import.meta.env.DEV
</script>
