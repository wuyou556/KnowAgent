<template>
  <RouterView v-if="route.meta.public" />
  <template v-else-if="auth.user && auth.checked">
    <AppShell :key="`${auth.user.id}:${auth.generation}`" />
  </template>
</template>
<script setup lang="ts">
import { RouterView, useRoute } from 'vue-router'
import AppShell from './app/AppShell.vue'
import { auth } from './features/auth/session'
const route = useRoute()
 </script>
