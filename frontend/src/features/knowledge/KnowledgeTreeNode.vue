<template>
  <div class="knowledge-node" :class="`knowledge-node--depth-${depth}`" role="listitem">
    <div class="knowledge-node__row">
      <button v-if="node.children.length" class="knowledge-node__toggle" type="button" :aria-label="`${expanded ? '收起' : '展开'}${node.title}`" :aria-expanded="expanded" @click="expanded = !expanded"><AppIcon name="chevron" :size="14" :class="{ 'is-expanded': expanded }" /></button>
      <span v-else class="knowledge-node__bullet" aria-hidden="true">•</span>
      <span class="knowledge-node__title">{{ node.title }}</span>
      <span class="knowledge-node__level">{{ depth + 1 }} 级</span>
    </div>
    <div v-if="expanded && node.children.length" class="knowledge-node__children" role="list">
      <KnowledgeTreeNode v-for="child in node.children" :key="child.id" :node="child" :depth="depth + 1" />
    </div>
  </div>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import type { KnowledgePointNode } from '../../types/knowledge'
import AppIcon from '../../components/common/AppIcon.vue'
defineProps<{ node: KnowledgePointNode; depth: number }>()
const expanded = ref(true)
</script>
