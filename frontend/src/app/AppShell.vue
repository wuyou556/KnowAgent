<template>
  <div class="app-shell" @keydown.esc="sidebarOpen = false">
    <template v-if="route.name === 'agent' || route.name === 'knowledge'">
      <RouterView :key="route.path" />
    </template>
    <template v-else>
      <a href="#page-main" class="skip-link">跳至主要内容</a>
      <AppSidebar :open="sidebarOpen" @close="sidebarOpen = false" @navigate="sidebarOpen = false" />
      <button v-if="sidebarOpen" class="sidebar-scrim" type="button" aria-label="关闭导航遮罩" @click="sidebarOpen = false"></button>
      <div class="app-shell__body">
        <AppNav />
        <header class="workspace-header">
          <div class="workspace-header__trail">
            <button ref="menuButton" class="mobile-header__menu icon-button" type="button" aria-label="打开导航" aria-controls="main-navigation" :aria-expanded="sidebarOpen" @click="sidebarOpen = !sidebarOpen"><AppIcon name="menu" /></button>
            <span>工作台</span><AppIcon name="chevron" :size="12" /><strong>{{ route.meta.title }}</strong>
          </div>
        </header>
        <main id="page-main" class="app-main" tabindex="-1"><div class="app-main__inner"><RouterView :key="route.path" /></div></main>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppSidebar from '../components/navigation/AppSidebar.vue'
import AppNav from '../components/navigation/AppNav.vue'
import AppIcon from '../components/common/AppIcon.vue'

const sidebarOpen = ref(false)
const menuButton = ref<HTMLButtonElement | null>(null)
const route = useRoute()

watch(() => route.path, () => { sidebarOpen.value = false })
watch(sidebarOpen, (open, previous) => { if (!open && previous) menuButton.value?.focus() })
</script>
