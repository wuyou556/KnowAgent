<template>
  <span class="status-pill" :class="`status-pill--${tone}`">
    <span class="status-pill__dot" aria-hidden="true"></span>
    <span>{{ label }}</span>
  </span>
</template>

<script setup lang="ts">
defineProps<{
  label: string
  tone: 'success' | 'progress' | 'warning' | 'danger' | 'neutral'
}>()
</script>
