<template>
  <article class="source-tree">
    <div class="source-tree__heading">
      <div class="source-tree__name-wrap"><span class="source-tree__file-icon"><AppIcon name="file" /></span><div><h3>{{ source.source_name }}</h3><span>{{ source.points.length }} 个一级主题 · 已确认</span></div></div>
      <button class="text-button" type="button" :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? '收起' : '展开' }}<AppIcon name="chevron" :size="13" :class="{ 'is-expanded': expanded }" /></button>
    </div>
    <div v-if="expanded" class="source-tree__body" role="list" :aria-label="`${source.source_name}知识结构`"><KnowledgeTreeNode v-for="point in source.points" :key="point.id" :node="point" :depth="0" /></div>
  </article>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import type { SourceTree } from '../../types/knowledge'
import AppIcon from '../../components/common/AppIcon.vue'
import KnowledgeTreeNode from './KnowledgeTreeNode.vue'
defineProps<{ source: SourceTree }>()
const expanded = ref(true)
</script>
