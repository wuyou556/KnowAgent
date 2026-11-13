<template>
  <main class="home-page" aria-labelledby="home-title">
    <a class="home-page__skip-link" href="#home-content">跳至主要内容</a>
    <div class="home-page__grain" :style="{ backgroundImage: `url(${paperGrain})` }" aria-hidden="true"></div>
    <img class="home-page__corner-wave" :src="paperCornerWave" alt="" aria-hidden="true" />

    <header class="home-header">
      <RouterLink class="home-brand" to="/" aria-label="返回 KnowAgent 首页">
        <span class="home-brand__mark" aria-hidden="true"><AppIcon name="book" :size="25" /></span>
        <strong>KnowAgent</strong>
      </RouterLink>
      <div class="home-header__divider" aria-hidden="true"></div>
      <RouterLink class="home-header__current" to="/knowledge">
        <span>知识库</span>
        <AppIcon name="chevron" :size="14" />
      </RouterLink>
    </header>

    <div class="home-page__frame">
      <section id="home-content" class="home-hero">
        <div class="home-hero__copy">
          <p class="home-hero__eyebrow"><AppIcon name="book" :size="17" />我的知识空间</p>
          <h1 id="home-title">知识库</h1>
          <p class="home-hero__subtitle">探索你的知识世界，让学习更有条理</p>

          <section class="home-stats" aria-label="知识空间统计">
            <article class="home-stat-card">
              <span class="home-stat-card__icon" aria-hidden="true"><AppIcon name="file" :size="28" /></span>
              <div>
                <span class="home-stat-card__label">已整理来源</span>
                <strong>{{ stats.sources }}</strong>
              </div>
            </article>
            <article class="home-stat-card">
              <span class="home-stat-card__icon" aria-hidden="true"><AppIcon name="library" :size="28" /></span>
              <div>
                <span class="home-stat-card__label">知识主题</span>
                <strong>{{ stats.topics }}</strong>
              </div>
            </article>
          </section>
        </div>

        <div class="home-hero__visual" aria-hidden="true">
          <div class="home-hero__halo"></div>
          <img :src="heroBookStack" alt="" />
        </div>
      </section>

      <section class="home-library" aria-labelledby="document-list-title">
        <div class="home-library__toolbar">
          <label class="home-search">
            <AppIcon name="search" :size="22" />
            <input v-model="searchQuery" type="search" placeholder="搜索你的知识点、文档..." aria-label="搜索知识点或文档" />
            <button v-if="searchQuery" type="button" aria-label="清空搜索" @click="searchQuery = ''"><AppIcon name="close" :size="17" /></button>
          </label>
          <span class="home-filter" aria-label="当前文档范围">全部文档 <AppIcon name="chevron" :size="14" /></span>
        </div>

        <div class="home-library__heading">
          <div>
            <h2 id="document-list-title">最近整理的文档</h2>
            <p>浏览你已上传的知识来源</p>
          </div>
          <RouterLink class="home-library__link" to="/knowledge">查看知识库 <AppIcon name="chevron" :size="14" /></RouterLink>
        </div>

        <p v-if="loading" class="home-state" role="status">正在读取你的知识空间…</p>
        <p v-else-if="error" class="home-state home-state--error" role="alert">
          知识空间暂时不可用。<button type="button" @click="loadHomeData">重新加载</button>
        </p>
        <p v-else-if="!filteredDocuments.length" class="home-state" role="status">
          {{ searchQuery ? '没有找到匹配的文档。' : '还没有上传文档，先整理一份 Markdown 吧。' }}
          <RouterLink v-if="!searchQuery" to="/upload">上传文档</RouterLink>
        </p>
        <div v-else class="home-documents">
          <article v-for="document in filteredDocuments" :key="document.source_id" class="home-document-card">
            <span class="home-document-card__icon" aria-hidden="true"><AppIcon name="file" :size="26" /></span>
            <div class="home-document-card__body">
              <div class="home-document-card__title-row">
                <h3 :title="document.filename">{{ document.filename }}</h3>
                <span :class="['home-status-pill', `home-status-pill--${getStatusMeta(document.status).tone}`]">
                  {{ getStatusMeta(document.status).label }}
                </span>
              </div>
              <p><span class="home-document-card__calendar" aria-hidden="true">●</span>更新于 {{ formatDate(document.created_at) }}</p>
            </div>
            <AppIcon class="home-document-card__arrow" name="chevron" :size="20" aria-hidden="true" />
          </article>
        </div>
      </section>
    </div>

    <nav class="home-float-nav" aria-label="工作台导航">
      <RouterLink
        v-for="item in navigationItems"
        :key="item.to"
        class="home-float-nav__item"
        :to="item.to"
        :aria-label="item.label"
      >
        <span class="home-float-nav__label">{{ item.label }}</span>
        <span class="home-float-nav__button" aria-hidden="true"><AppIcon :name="item.icon" :size="22" /></span>
      </RouterLink>
    </nav>
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import { getKnowledgeTree } from '../api/knowledge'
import { getSourceList } from '../api/sources'
import type { SourceTree } from '../types/knowledge'
import type { SourceListItem } from '../types/source'
import { sourceStatusPresentation } from '../features/sources/statusPresentation'
import { toApiError, type ApiError } from '../utils/errors'
import heroBookStack from '../../KnowAgent_UI_Style_Baseline/01_home/assets/hero-book-stack.png'
import paperCornerWave from '../../KnowAgent_UI_Style_Baseline/01_home/assets/paper-corner-wave.svg'
import paperGrain from '../../KnowAgent_UI_Style_Baseline/01_home/assets/paper-grain.svg'

interface NavigationItem {
  label: string
  to: '/knowledge' | '/upload' | '/agent'
  icon: 'library' | 'upload' | 'spark'
}

const navigationItems: NavigationItem[] = [
  { label: '知识库', to: '/knowledge', icon: 'library' },
  { label: 'AI 助手', to: '/agent', icon: 'spark' },
  { label: '上传文档', to: '/upload', icon: 'upload' },
]

const knowledgeSources = ref<SourceTree[]>([])
const documents = ref<SourceListItem[]>([])
const searchQuery = ref('')
const loading = ref(true)
const error = ref<ApiError | null>(null)
let controller: AbortController | undefined
let disposed = false

function countNodes(nodes: SourceTree['points']): number {
  return nodes.reduce((total, node) => total + 1 + countNodes(node.children), 0)
}

const stats = computed(() => ({
  sources: loading.value || error.value ? '—' : knowledgeSources.value.length,
  topics: loading.value || error.value ? '—' : knowledgeSources.value.reduce((total, source) => total + countNodes(source.points), 0),
}))

function sourceContainsQuery(source: SourceTree, query: string): boolean {
  const visit = (nodes: SourceTree['points']): boolean => nodes.some((node) =>
    node.title.toLocaleLowerCase().includes(query) || visit(node.children),
  )
  return source.source_name.toLocaleLowerCase().includes(query) || visit(source.points)
}

const filteredDocuments = computed(() => {
  const query = searchQuery.value.trim().toLocaleLowerCase()
  return [...documents.value]
    .sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at))
    .filter((document) => {
      if (!query) return true
      if (document.filename.toLocaleLowerCase().includes(query)) return true
      return knowledgeSources.value.some((source) => source.source_id === document.source_id && sourceContainsQuery(source, query))
    })
    .slice(0, 4)
})

function getStatusMeta(status: string) {
  return sourceStatusPresentation(status)
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(new Date(value))
    .replace(/\//g, '-')
}

async function loadHomeData() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  error.value = null

  try {
    const [knowledgeResponse, sourceResponse] = await Promise.all([
      getKnowledgeTree({ signal: current.signal }),
      getSourceList({ page: 1, page_size: 20 }, { signal: current.signal }),
    ])
    if (disposed || current.signal.aborted) return
    knowledgeSources.value = knowledgeResponse.sources
    documents.value = sourceResponse.items
  } catch (cause) {
    if (disposed || current.signal.aborted) return
    const apiError = toApiError(cause)
    if (apiError.kind !== 'cancelled') error.value = apiError
  } finally {
    if (controller === current) controller = undefined
    if (!disposed && !current.signal.aborted) loading.value = false
  }
}

onMounted(() => { void loadHomeData() })
onBeforeUnmount(() => { disposed = true; controller?.abort() })
</script>

<style scoped>
.home-page {
  position: relative;
  min-height: 100vh;
  overflow: hidden;
  isolation: isolate;
  color: var(--ka-text);
  background:
    radial-gradient(circle at 84% 3%, rgba(255, 224, 177, .48), transparent 28rem),
    linear-gradient(135deg, #fffaf1 0%, var(--ka-page) 52%, #f8efe2 100%);
}
.home-page::before {
  position: absolute;
  z-index: -3;
  inset: 0;
  content: '';
  pointer-events: none;
  background:
    radial-gradient(circle at 12% 22%, rgba(255, 255, 255, .76), transparent 23rem),
    linear-gradient(115deg, transparent 35%, rgba(242, 184, 105, .08) 35.2%, transparent 53%);
}
.home-page__grain {
  position: absolute;
  z-index: -1;
  inset: 0;
  opacity: .04;
  pointer-events: none;
  background-repeat: repeat;
  background-size: 240px 240px;
  mix-blend-mode: multiply;
}
.home-page__corner-wave {
  position: absolute;
  z-index: -1;
  right: -2px;
  bottom: -1px;
  width: min(42vw, 650px);
  min-width: 360px;
  pointer-events: none;
  opacity: .78;
}
.home-page__skip-link {
  position: fixed;
  z-index: 20;
  top: -100px;
  left: 20px;
  padding: 9px 13px;
  border-radius: 999px;
  color: #fff;
  background: var(--ka-primary-hover);
}
.home-page__skip-link:focus { top: 16px; }
.home-header {
  position: relative;
  z-index: 2;
  display: flex;
  height: 76px;
  align-items: center;
  gap: 24px;
  padding: 0 clamp(24px, 5vw, 76px);
}
.home-brand, .home-header__current { display: inline-flex; align-items: center; }
.home-brand { gap: 10px; color: var(--ka-text); }
.home-brand strong { font-size: 23px; letter-spacing: -.035em; }
.home-brand__mark {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border: 2px solid var(--ka-primary);
  border-radius: 9px;
  color: var(--ka-primary);
  background: rgba(255, 249, 237, .68);
}
.home-header__divider { width: 1px; height: 28px; background: rgba(190, 145, 93, .36); }
.home-header__current { gap: 8px; color: var(--ka-text); font-size: 17px; font-weight: 600; }
.home-header__current svg { color: var(--ka-text-secondary); }
.home-page__frame { width: min(100% - 48px, 1410px); margin: 0 auto; }
.home-hero {
  position: relative;
  display: grid;
  min-height: 400px;
  grid-template-columns: minmax(400px, .84fr) minmax(520px, 1.16fr);
  align-items: center;
  gap: 18px;
  padding: 24px 42px 22px;
}
.home-hero__copy { position: relative; z-index: 1; padding: 18px 0 20px; }
.home-hero__eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 19px;
  padding: 9px 17px;
  border-radius: 999px;
  color: #96602a;
  background: var(--ka-primary-soft);
  font-size: 15px;
  font-weight: 700;
}
.home-hero__eyebrow svg { color: var(--ka-primary); }
.home-hero h1 { margin: 0; color: var(--ka-text); font-size: clamp(56px, 6vw, 86px); line-height: .98; letter-spacing: -.075em; }
.home-hero__subtitle { margin: 17px 0 0; color: var(--ka-text-secondary); font-size: clamp(19px, 1.75vw, 27px); font-weight: 600; letter-spacing: .02em; }
.home-stats { display: grid; max-width: 600px; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin-top: 34px; }
.home-stat-card {
  display: flex;
  min-height: 104px;
  align-items: center;
  gap: 16px;
  padding: 17px 20px;
  border: 1px solid rgba(190, 145, 93, .1);
  border-radius: 18px;
  background: rgba(255, 252, 246, .72);
  box-shadow: 0 14px 32px rgba(133, 91, 48, .055);
}
.home-stat-card__icon, .home-document-card__icon { display: grid; place-items: center; color: var(--ka-primary); background: var(--ka-primary-soft); }
.home-stat-card__icon { width: 58px; height: 58px; flex: 0 0 58px; border-radius: 50%; }
.home-stat-card__label { display: block; color: var(--ka-text-secondary); font-size: 16px; font-weight: 600; white-space: nowrap; }
.home-stat-card strong { display: block; margin-top: 7px; color: var(--ka-text); font-size: 34px; line-height: 1; }
.home-hero__visual { position: relative; display: grid; min-width: 0; min-height: 390px; place-items: center; }
.home-hero__visual img { position: relative; z-index: 1; display: block; width: min(100%, 730px); max-height: 420px; object-fit: contain; filter: drop-shadow(0 22px 24px rgba(148, 92, 29, .08)); }
.home-hero__halo { position: absolute; width: min(90%, 610px); aspect-ratio: 1.15; border-radius: 50%; background: radial-gradient(ellipse, rgba(255, 217, 153, .42), rgba(255, 244, 218, 0) 68%); }
.home-library {
  position: relative;
  z-index: 1;
  margin: 8px 42px 72px;
  padding: 22px;
  border: 1px solid rgba(190, 145, 93, .12);
  border-radius: 22px;
  background: rgba(255, 252, 246, .76);
  box-shadow: 0 16px 44px rgba(133, 91, 48, .07);
  backdrop-filter: blur(7px);
}
.home-library__toolbar { display: flex; align-items: center; gap: 14px; }
.home-search {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: center;
  gap: 12px;
  height: 52px;
  padding: 0 17px;
  border: 1px solid rgba(190, 145, 93, .11);
  border-radius: 16px;
  color: var(--ka-text-muted);
  background: rgba(255, 253, 248, .82);
  box-shadow: inset 0 1px 2px rgba(148, 92, 29, .025);
}
.home-search:focus-within { border-color: rgba(233, 154, 61, .42); box-shadow: 0 0 0 4px rgba(252, 232, 201, .72); }
.home-search input { width: 100%; min-width: 0; height: 100%; border: 0; outline: 0; color: var(--ka-text); background: transparent; font-size: 16px; }
.home-search input::placeholder { color: #b7a794; }
.home-search button { display: grid; place-items: center; padding: 3px; border: 0; color: var(--ka-text-muted); background: transparent; }
.home-filter { display: inline-flex; height: 52px; align-items: center; gap: 12px; padding: 0 17px; border-radius: 15px; color: var(--ka-text); background: rgba(247, 238, 226, .74); font-size: 15px; font-weight: 600; white-space: nowrap; }
.home-filter svg { color: var(--ka-text-secondary); }
.home-library__heading { display: flex; align-items: end; justify-content: space-between; gap: 18px; margin: 25px 2px 15px; }
.home-library__heading h2 { margin: 0; color: var(--ka-text); font-size: 20px; letter-spacing: -.025em; }
.home-library__heading p { margin: 5px 0 0; color: var(--ka-text-muted); font-size: 13px; }
.home-library__link { display: inline-flex; align-items: center; gap: 4px; color: var(--ka-primary-hover); font-size: 13px; font-weight: 700; }
.home-library__link:hover { color: var(--ka-text); }
.home-documents { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 13px 16px; }
.home-document-card {
  display: flex;
  min-width: 0;
  min-height: 96px;
  align-items: center;
  gap: 14px;
  padding: 15px 17px;
  border: 1px solid rgba(190, 145, 93, .1);
  border-radius: 17px;
  background: rgba(255, 253, 249, .74);
  transition: border-color .18s ease, box-shadow .18s ease, transform .18s ease;
}
.home-document-card:hover { border-color: rgba(233, 154, 61, .3); box-shadow: 0 10px 22px rgba(133, 91, 48, .06); transform: translateY(-1px); }
.home-document-card__icon { width: 50px; height: 50px; flex: 0 0 50px; border-radius: 50%; }
.home-document-card__body { min-width: 0; flex: 1; }
.home-document-card__title-row { display: flex; min-width: 0; align-items: center; gap: 10px; }
.home-document-card h3 { overflow: hidden; margin: 0; color: var(--ka-text); font-size: 16px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.home-status-pill { flex: 0 0 auto; padding: 4px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
.home-status-pill--success { color: #a76521; background: #fce8c9; }
.home-status-pill--progress { color: #9d6a1e; background: #fff0d9; }
.home-status-pill--warning { color: #9d6a1e; background: #fff0d9; }
.home-status-pill--danger { color: #b35245; background: #fbe8e1; }
.home-status-pill--neutral { color: var(--ka-text-secondary); background: #f1ebe2; }
.home-document-card p { display: flex; align-items: center; gap: 7px; margin: 8px 0 0; color: var(--ka-text-muted); font-size: 13px; }
.home-document-card__calendar { color: var(--ka-primary); font-size: 9px; }
.home-document-card__arrow { flex: 0 0 auto; color: #ad9a84; }
.home-state { margin: 21px 4px 4px; color: var(--ka-text-secondary); font-size: 14px; }
.home-state a, .home-state button { color: var(--ka-primary-hover); font-weight: 700; }
.home-state button { padding: 0; border: 0; background: transparent; text-decoration: underline; }
.home-state--error { color: #a75a4f; }
.home-float-nav { position: fixed; z-index: 5; top: 50%; right: clamp(12px, 2vw, 34px); display: flex; flex-direction: column; gap: 12px; transform: translateY(-50%); }
.home-float-nav__item { display: flex; min-height: 54px; align-items: center; justify-content: flex-end; color: var(--ka-primary-hover); }
.home-float-nav__label { width: 0; max-width: 0; overflow: hidden; padding: 8px 0; border-radius: 10px 0 0 10px; color: #fffaf1; background: #8c6035; font-size: 13px; font-weight: 700; white-space: nowrap; opacity: 0; transform: translateX(12px); transition: max-width .22s ease, padding .22s ease, opacity .18s ease, transform .22s ease; }
.home-float-nav__item:hover .home-float-nav__label, .home-float-nav__item:focus-visible .home-float-nav__label { width: 86px; max-width: 86px; padding: 8px 12px 8px 14px; opacity: 1; transform: translateX(0); }
.home-float-nav__button { display: grid; width: 56px; height: 56px; flex: 0 0 56px; place-items: center; border: 1px solid rgba(255, 255, 255, .8); border-radius: 50%; color: var(--ka-primary); background: rgba(255, 252, 246, .86); box-shadow: 0 10px 26px rgba(133, 91, 48, .1); transition: color .2s ease, background .2s ease, transform .2s ease; }
.home-float-nav__item:hover .home-float-nav__button, .home-float-nav__item:focus-visible .home-float-nav__button { color: #fffaf1; background: var(--ka-primary); transform: scale(1.04); }
.home-float-nav__item:focus-visible { outline: 3px solid rgba(233, 154, 61, .3); outline-offset: 4px; border-radius: 30px; }
@media (max-width: 1120px) {
  .home-hero { padding-right: 20px; padding-left: 20px; grid-template-columns: minmax(350px, .92fr) minmax(390px, 1.08fr); }
  .home-library { margin-right: 20px; margin-left: 20px; }
  .home-hero h1 { font-size: clamp(54px, 7vw, 76px); }
}
@media (max-width: 820px) {
  .home-page { overflow-y: auto; }
  .home-page__frame { width: min(100% - 32px, 680px); }
  .home-header { height: 68px; padding: 0 20px; }
  .home-brand strong { font-size: 20px; }
  .home-hero { min-height: 0; grid-template-columns: 1fr; gap: 0; padding: 12px 0 20px; }
  .home-hero__visual { order: -1; min-height: 280px; }
  .home-hero__visual img { width: min(100%, 520px); max-height: 320px; }
  .home-hero__copy { padding: 0 8px 12px; }
  .home-hero h1 { font-size: clamp(50px, 14vw, 76px); }
  .home-hero__subtitle { font-size: 19px; }
  .home-stats { max-width: none; margin-top: 26px; }
  .home-library { margin: 8px 0 52px; padding: 16px; }
  .home-documents { grid-template-columns: 1fr; }
  .home-float-nav { right: 10px; }
}
@media (max-width: 540px) {
  .home-page__frame { width: min(100% - 24px, 500px); }
  .home-header { gap: 14px; padding: 0 16px; }
  .home-header__divider { height: 22px; }
  .home-header__current { font-size: 15px; }
  .home-hero__visual { min-height: 220px; }
  .home-hero__visual img { max-height: 240px; }
  .home-hero__eyebrow { margin-bottom: 14px; font-size: 14px; }
  .home-hero__subtitle { font-size: 17px; line-height: 1.5; }
  .home-stats { gap: 9px; }
  .home-stat-card { min-height: 88px; gap: 10px; padding: 12px; border-radius: 15px; }
  .home-stat-card__icon { width: 42px; height: 42px; flex-basis: 42px; }
  .home-stat-card__label { font-size: 12px; }
  .home-stat-card strong { margin-top: 5px; font-size: 26px; }
  .home-library__toolbar { align-items: stretch; flex-direction: column; }
  .home-filter { justify-content: space-between; }
  .home-library__heading { align-items: flex-start; flex-direction: column; gap: 10px; }
  .home-document-card { padding: 13px; }
  .home-document-card__title-row { align-items: flex-start; flex-direction: column; gap: 5px; }
  .home-document-card__arrow { display: none; }
  .home-float-nav { top: auto; right: 12px; bottom: 14px; transform: none; }
  .home-float-nav__label { display: none; }
  .home-float-nav__button { width: 46px; height: 46px; flex-basis: 46px; }
  .home-page__corner-wave { width: 75vw; min-width: 280px; }
}
</style>
