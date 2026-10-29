<template>
  <el-card class="state-card" shadow="never">
    <el-result :icon="icon" :title="title" :sub-title="description">
      <template v-if="$slots.extra" #extra>
        <slot name="extra" />
      </template>
    </el-result>
  </el-card>
</template>

<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  icon?: Component | string
  title: string
  description?: string
}>()
</script>
