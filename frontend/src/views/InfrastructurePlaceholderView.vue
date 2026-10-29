<template>
  <section class="page-container">
    <div class="page-heading">
      <div>
        <p class="eyebrow">基础设施已就绪</p>
        <h1>{{ title }}</h1>
      </div>
      <el-tag type="info" effect="plain">阶段 1</el-tag>
    </div>

    <el-card class="infrastructure-card" shadow="never">
      <el-empty :description="description" />
    </el-card>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ElCard, ElEmpty, ElTag } from 'element-plus'
import { useRoute } from 'vue-router'

void ElCard
void ElEmpty
void ElTag

const route = useRoute()
const title = computed(() => String(route.meta.title || '页面'))
const description = computed(() => {
  if (route.name === 'not-found') return '当前地址没有对应的页面。'
  return '业务页面将在后续阶段按计划实现。当前页面仅用于验证路由与全局布局。'
})
</script>
