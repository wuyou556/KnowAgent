<template>
  <article class="source-tree">
    <div class="source-tree__heading">
      <div class="source-tree__name-wrap"><span class="source-tree__file-icon"><AppIcon name="library" /></span><div><h3>{{ category.title }}</h3><span>{{ category.knowledge_points.length }} 个知识点<span v-if="category.source"> · 来源：{{ category.source.name }}</span></span></div></div>
      <button class="text-button" type="button" :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? '收起' : '展开' }}<AppIcon name="chevron" :size="13" :class="{ 'is-expanded': expanded }" /></button>
    </div>
    <div v-if="expanded" class="source-tree__body" role="list" :aria-label="`${category.title}知识点`"><div v-for="point in category.knowledge_points" :key="point.id" class="knowledge-node__row" role="listitem"><button class="text-button" type="button" @click="$emit('select', point.id)">{{ point.title }}</button></div></div>
  </article>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import type { Category } from '../../types/knowledge'
import AppIcon from '../../components/common/AppIcon.vue'
defineProps<{ category: Category }>()
defineEmits<{ select: [id: string] }>()
const expanded = ref(true)
</script>
