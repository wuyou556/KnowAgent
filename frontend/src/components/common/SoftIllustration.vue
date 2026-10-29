<template>
  <svg class="soft-illustration" :class="`soft-illustration--${variant}`" viewBox="0 0 200 148" fill="none" aria-hidden="true">
    <ellipse cx="100" cy="78" rx="77" ry="57" fill="var(--color-brand-soft)" />
    <ellipse cx="100" cy="132" rx="52" ry="6" fill="#DDECE6" />
    <rect x="52" y="37" width="68" height="87" rx="9" transform="rotate(-11 52 37)" fill="#CDEAE2" stroke="#A6D1C5" />
    <rect x="85" y="21" width="67" height="94" rx="9" transform="rotate(9 85 21)" fill="white" stroke="#B5D8CC" />
    <path d="m98 47 36 6m-38 9 29 5m-31 9 36 6m-38 9 22 4" stroke="#B9DCD1" stroke-width="5" stroke-linecap="round" />
    <path d="m35 55 2-6 2 6 6 2-6 2-2 6-2-6-6-2 6-2Z" fill="#8BC1B3" />
    <circle cx="162" cy="91" r="3" fill="#A9CEE0" /><circle cx="53" cy="108" r="3" fill="#A9CEE0" />
    <path d="m157 27 2-7 2 7 7 2-7 2-2 7-2-7-7-2 7-2Z" fill="#83BEB0" />
    <g v-if="variant === 'success'"><circle cx="143" cy="109" r="18" fill="#16845B" /><path d="m135 109 5 5 10-11" stroke="white" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" /></g>
    <g v-else-if="variant === 'error'"><circle cx="143" cy="109" r="18" fill="#FCEDDF" stroke="#E5C7A6" /><path d="M143 101v9m0 6h.01" stroke="#B7791F" stroke-width="3" stroke-linecap="round" /></g>
    <g v-else-if="variant === 'upload'"><circle cx="143" cy="109" r="18" fill="#0F8F83" /><path d="M143 117v-16m-6 6 6-6 6 6" stroke="white" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" /></g>
    <g v-else><path d="M64 131v-18c0-6-6-10-10-7 0 8 5 11 10 12m0 5c1-8 8-12 12-9-1 7-6 10-12 11" fill="#74B49F" /></g>
  </svg>
</template>
<script setup lang="ts">
withDefaults(defineProps<{ variant?: 'empty' | 'upload' | 'error' | 'success' }>(), { variant: 'empty' })
</script>
