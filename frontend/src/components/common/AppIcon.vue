<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <template v-if="name === 'library'"><path d="M4 4h5v16H4zM12 4h4v16h-4zM18 5l3 14" /></template>
    <template v-else-if="name === 'book'"><path d="M4 5.5a2 2 0 0 1 2-2c2.3 0 4.2.7 6 2.2v14c-1.8-1.5-3.7-2.2-6-2.2a2 2 0 0 0-2 2z" /><path d="M20 5.5a2 2 0 0 0-2-2c-2.3 0-4.2.7-6 2.2v14c1.8-1.5 3.7-2.2 6-2.2a2 2 0 0 1 2 2z" /></template>
    <template v-else-if="name === 'upload'"><path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5" /></template>
    <template v-else-if="name === 'file'"><path d="M14 3H5v18h14V8l-5-5Z" /><path d="M14 3v5h5M8 12h8m-8 4h6" /></template>
    <template v-else-if="name === 'search'"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></template>
    <template v-else-if="name === 'check'"><path d="m5 12 4 4L19 6" /></template>
    <template v-else-if="name === 'alert'"><circle cx="12" cy="12" r="9" /><path d="M12 7v6m0 3h.01" /></template>
    <template v-else-if="name === 'clock'"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></template>
    <template v-else-if="name === 'close'"><path d="m6 6 12 12M6 18 18 6" /></template>
    <template v-else-if="name === 'menu'"><path d="M4 6h16M4 12h16M4 18h16" /></template>
    <template v-else-if="name === 'chevron'"><path d="m9 5 7 7-7 7" /></template>
    <template v-else-if="name === 'spark'"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z" /></template>
    <template v-else-if="name === 'minus'"><path d="M6 12h12" /></template>
    <template v-else-if="name === 'plus'"><path d="M12 5v14M5 12h14" /></template>
    <template v-else-if="name === 'more'"><circle cx="5" cy="12" r="1" fill="currentColor" stroke="none" /><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none" /><circle cx="19" cy="12" r="1" fill="currentColor" stroke="none" /></template>
    <template v-else-if="name === 'paperclip'"><path d="m21 11.5-8.5 8.5a5 5 0 0 1-7.1-7.1l8.9-8.9a3.5 3.5 0 0 1 5 5L10.4 18a2 2 0 0 1-2.8-2.8l8-8" /></template>
    <template v-else-if="name === 'logout'"><path d="M10 4H5v16h5M14 8l4 4-4 4M8 12h10" /></template>
    <template v-else-if="name === 'refresh'"><path d="M20 11a8 8 0 0 0-14.7-3L4 10" /><path d="M4 5v5h5M4 13a8 8 0 0 0 14.7 3L20 14" /><path d="M20 19v-5h-5" /></template>
  </svg>
</template>
<script setup lang="ts">
withDefaults(defineProps<{
  name: 'library' | 'book' | 'upload' | 'file' | 'search' | 'check' | 'alert' | 'clock' | 'close' | 'menu' | 'chevron' | 'spark' | 'minus' | 'plus' | 'more' | 'refresh' | 'paperclip' | 'logout'
  size?: number
}>(), { size: 20 })
</script>
