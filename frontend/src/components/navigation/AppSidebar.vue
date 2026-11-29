<template>
  <aside id="main-navigation" class="sidebar" :class="{ 'sidebar--open': open }" aria-label="工作台导航">
    <div class="sidebar__top">
      <RouterLink to="/agent" aria-label="前往 AI 助手" @click="$emit('navigate')"><BrandLockup /></RouterLink>
      <button class="sidebar__close" type="button" aria-label="关闭导航" @click="$emit('close')"><AppIcon name="close" /></button>
    </div>
    <nav class="sidebar__nav" aria-label="主导航">
      <p class="sidebar__section-label">我的工作台</p>
      <RouterLink class="sidebar-link" to="/knowledge" @click="$emit('navigate')"><AppIcon name="library" /><span>知识库</span><span class="sidebar-link__active-dot"></span></RouterLink>
      <RouterLink class="sidebar-link" :class="{ 'is-active': isSourceRoute }" to="/agent" @click="$emit('navigate')"><AppIcon name="upload" /><span>导入文档</span><span class="sidebar-link__active-dot"></span></RouterLink>
    </nav>
    <div class="sidebar__bottom">
      <div class="sidebar-tip"><AppIcon name="spark" /><div><strong>每一份知识，都值得整理</strong><span>从一份 Markdown 开始，<br />慢慢构建你的知识空间。</span></div></div>
      <span class="sidebar__version"><span class="online-dot"></span> KnowAgent · 知识工作台</span>
    </div>
  </aside>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import BrandLockup from '../common/BrandLockup.vue'
import AppIcon from '../common/AppIcon.vue'
defineProps<{ open: boolean }>()
defineEmits<{ close: []; navigate: [] }>()
const route = useRoute()
const isSourceRoute = computed(() => route.name === 'source-status' || route.name === 'source-confirm')
</script>
