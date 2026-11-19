<template><div class="knowledge-node" role="listitem"><span class="knowledge-node__title">{{ node.title }}</span></div></template>
<script setup lang="ts">
import type { KnowledgePointNode } from '../../types/knowledge'
defineProps<{ node: KnowledgePointNode }>()
</script>
