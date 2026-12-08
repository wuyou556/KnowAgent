<template>
  <div class="directory-group">
    <div class="directory-group__heading" :class="{ 'is-selected': selectedCategoryId === category.id }">
      <button class="directory-group__toggle" type="button" :aria-expanded="expanded" :aria-label="`${expanded ? '收起' : '展开'}${category.title}`" @click="expanded = !expanded"><AppIcon class="directory-group__chevron" :class="{ 'is-expanded': expanded }" name="chevron" :size="15" /></button>
      <button class="directory-group__category" type="button" :aria-current="selectedCategoryId === category.id ? 'true' : undefined" @click="$emit('selectCategory', category.id)"><AppIcon class="directory-group__icon" name="library" :size="18" /><span>{{ category.title }}</span></button>
    </div>
    <div v-if="expanded" class="directory-group__items">
      <button v-for="point in category.knowledge_points" :key="point.id" class="directory-group__item" :class="{ 'is-selected': point.id === selectedId }" type="button" :aria-current="point.id === selectedId ? 'true' : undefined" @click="$emit('select', point.id)">
        <AppIcon name="file" :size="16" /><span>{{ point.title }}</span>
      </button>
    </div>
  </div>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import type { Category } from '../../types/knowledge'
import AppIcon from '../../components/common/AppIcon.vue'
defineProps<{ category: Category; selectedId?: string | null; selectedCategoryId?: string | null }>()
defineEmits<{ select: [id: string]; selectCategory: [id: string] }>()
const expanded = ref(true)
</script>
<style scoped>
 .directory-group__heading,.directory-group__category,.directory-group__item { display:flex; align-items:center; color:var(--ka-text); text-align:left; }
.directory-group__heading { gap:2px; border-radius:10px; }.directory-group__heading.is-selected { background:var(--ka-page-highlight); }.directory-group__toggle,.directory-group__category,.directory-group__item { border:0; background:transparent; }.directory-group__toggle { display:grid; width:30px; height:40px; flex:none; place-items:center; }.directory-group__category { min-width:0; flex:1; gap:10px; padding:10px 2px; font-weight:700; }.directory-group__chevron { color:var(--ka-text-secondary); transition:transform .2s; }.directory-group__chevron.is-expanded { transform:rotate(90deg); }.directory-group__icon { flex:none; color:var(--ka-primary); }
.directory-group__items { display:grid; gap:3px; padding-left:25px; }.directory-group__item { width:100%; min-width:0; gap:10px; padding:10px 12px; border-radius:10px; font-size:14px; }.directory-group__item svg { flex:none; color:var(--ka-primary); }.directory-group__item span,.directory-group__category span { overflow-wrap:anywhere; }.directory-group__item:hover,.directory-group__heading:hover { background:var(--ka-page-highlight); }.directory-group__item.is-selected { color:var(--ka-primary-hover); background:var(--ka-primary-soft); font-weight:700; }
</style>
