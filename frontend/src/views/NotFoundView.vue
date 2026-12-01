<template>
  <section class="not-found-page">
    <SoftIllustration variant="error" /><span class="not-found-page__code">404</span><h1>这里还没有页面</h1><p>这个地址可能已经移动，或者还没有加入 KnowAgent 的工作台。</p><div class="not-found-page__actions"><RouterLink class="button button--primary" to="/knowledge">返回知识库</RouterLink><RouterLink class="button button--secondary" to="/agent">在助手中导入文档</RouterLink></div>
  </section>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
import SoftIllustration from '../components/common/SoftIllustration.vue'
</script>
