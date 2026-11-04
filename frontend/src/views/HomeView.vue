<template>
  <main class="home-page" aria-labelledby="home-title">
    <a class="home-page__skip-link" href="#home-content">跳至主要内容</a>
    <div class="home-page__glow home-page__glow--top" aria-hidden="true"></div>
    <div class="home-page__glow home-page__glow--bottom" aria-hidden="true"></div>
    <div class="home-page__curve home-page__curve--one" aria-hidden="true"></div>
    <div class="home-page__curve home-page__curve--two" aria-hidden="true"></div>

    <section id="home-content" class="home-page__content">
      <div class="home-page__copy">
        <p class="home-page__eyebrow">欢迎使用</p>
        <h1 id="home-title">KnowAgent</h1>
        <p class="home-page__subtitle">让知识管理更简单，让学习更高效</p>

        <section class="home-stats" aria-label="知识空间统计">
          <article class="home-stat-card">
            <span class="home-stat-card__icon" aria-hidden="true"><AppIcon name="file" :size="28" /></span>
            <div><span class="home-stat-card__label">已整理来源</span><strong>{{ stats.sources }}</strong></div>
          </article>
          <article class="home-stat-card">
            <span class="home-stat-card__icon" aria-hidden="true"><AppIcon name="library" :size="28" /></span>
            <div><span class="home-stat-card__label">知识主题</span><strong>{{ stats.topics }}</strong></div>
          </article>
        </section>
        <p v-if="loading" class="home-page__data-status" role="status">正在读取知识空间数据…</p>
        <p v-else-if="error" class="home-page__data-status home-page__data-status--error" role="status">
          统计数据暂时不可用。<button type="button" @click="loadStats">重新加载</button>
        </p>
        <p v-else-if="!hasKnowledge" class="home-page__data-status" role="status">上传并确认一份 Markdown，开始构建你的知识空间。</p>
      </div>

      <div class="home-page__visual" aria-hidden="true">
        <div class="home-page__visual-halo"></div>
        <img src="/images/knowagent-hero-illustration.png" alt="" />
      </div>
    </section>

    <nav class="home-float-nav" aria-label="工作台导航">
      <RouterLink
        v-for="item in navigationItems"
        :key="item.to"
        class="home-float-nav__item"
        :to="item.to"
        :aria-label="item.label"
      >
        <span class="home-float-nav__label">{{ item.label }}</span>
        <span class="home-float-nav__button" aria-hidden="true"><AppIcon :name="item.icon" :size="23" /></span>
      </RouterLink>
    </nav>
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/common/AppIcon.vue'
import { getKnowledgeTree } from '../api/knowledge'
import type { SourceTree } from '../types/knowledge'
import { toApiError, type ApiError } from '../utils/errors'

interface NavigationItem {
  label: string
  to: '/knowledge' | '/upload'
  icon: 'library' | 'upload'
}

const navigationItems: NavigationItem[] = [
  { label: '知识库', to: '/knowledge', icon: 'library' },
  { label: '上传文档', to: '/upload', icon: 'upload' },
]

const sources = ref<SourceTree[]>([])
const loading = ref(true)
const error = ref<ApiError | null>(null)
let controller: AbortController | undefined
let disposed = false

function countNodes(nodes: SourceTree['points']): number {
  return nodes.reduce((total, node) => total + 1 + countNodes(node.children), 0)
}

const stats = computed(() => ({
  sources: loading.value || error.value ? '—' : sources.value.length,
  topics: loading.value || error.value ? '—' : sources.value.reduce((total, source) => total + countNodes(source.points), 0),
}))
const hasKnowledge = computed(() => sources.value.length > 0)

async function loadStats() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  error.value = null
  try {
    const response = await getKnowledgeTree({ signal: current.signal })
    if (disposed || current.signal.aborted) return
    sources.value = response.sources
  } catch (cause) {
    if (disposed || current.signal.aborted) return
    const apiError = toApiError(cause)
    if (apiError.kind !== 'cancelled') error.value = apiError
  } finally {
    if (controller === current) controller = undefined
    if (!disposed && !current.signal.aborted) loading.value = false
  }
}

onMounted(() => { void loadStats() })
onBeforeUnmount(() => { disposed = true; controller?.abort() })
</script>

<style scoped>
.home-page {
  position: relative;
  min-height: 100vh;
  overflow: hidden;
  isolation: isolate;
  color: #174f58;
  background: linear-gradient(118deg, #f8fffe 0%, #f1fbfa 48%, #e9f8f7 100%);
}
.home-page::before,
.home-page::after {
  position: absolute;
  z-index: -2;
  content: '';
  pointer-events: none;
}
.home-page::before {
  inset: 0;
  background: radial-gradient(circle at 76% 45%, rgba(145, 235, 225, .38), transparent 31%), radial-gradient(circle at 12% 84%, rgba(184, 243, 234, .34), transparent 28%);
}
.home-page::after {
  right: -12vw;
  bottom: -18vh;
  width: 72vw;
  height: 46vh;
  border-radius: 55% 0 0;
  background: rgba(193, 244, 237, .32);
  transform: rotate(-8deg);
}
.home-page__skip-link { position: absolute; top: -100px; left: 24px; z-index: 10; padding: 9px 13px; border-radius: 8px; color: white; background: #0f8f83; }
.home-page__skip-link:focus { top: 18px; }
.home-page__content { display: grid; width: min(1440px, 100%); min-height: 100vh; margin: 0 auto; padding: clamp(48px, 10vh, 122px) clamp(72px, 8vw, 144px) 72px; grid-template-columns: minmax(430px, .84fr) minmax(480px, 1.16fr); align-items: center; gap: clamp(20px, 3vw, 72px); }
.home-page__copy { position: relative; z-index: 2; padding-bottom: 2vh; }
.home-page__eyebrow { display: inline-flex; margin: 0 0 22px; padding: 8px 23px; border-radius: 999px; color: #13a99e; background: rgba(175, 239, 231, .65); font-size: clamp(17px, 1.5vw, 24px); font-weight: 800; letter-spacing: .08em; }
.home-page h1 { margin: 0; color: #174f58; font-size: clamp(56px, 6.3vw, 96px); font-weight: 800; letter-spacing: -.075em; line-height: .98; }
.home-page__subtitle { margin: 28px 0 0; color: #66838a; font-size: clamp(21px, 2vw, 31px); letter-spacing: .04em; line-height: 1.45; }
.home-stats { display: grid; max-width: 610px; margin-top: clamp(50px, 8vh, 92px); grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px; }
.home-stat-card { display: flex; min-height: 132px; align-items: center; gap: 18px; padding: 24px 25px; border: 1px solid rgba(255,255,255,.76); border-radius: 18px; background: rgba(255,255,255,.68); box-shadow: 0 14px 34px rgba(46, 143, 139, .08); backdrop-filter: blur(10px); }
.home-stat-card__icon { display: grid; flex: 0 0 60px; width: 60px; height: 60px; place-items: center; border-radius: 50%; color: #20bdb0; background: rgba(214, 249, 244, .82); }
.home-stat-card__label, .home-stat-card strong { display: block; }
.home-stat-card__label { color: #35616a; font-size: 17px; font-weight: 700; white-space: nowrap; }
.home-stat-card strong { margin-top: 8px; color: #174f58; font-size: 38px; line-height: 1; }
.home-page__data-status { margin: 14px 0 0; color: #7a989c; font-size: 13px; }
.home-page__data-status--error { color: #b05c5c; }
.home-page__data-status button { margin-left: 7px; padding: 0; border: 0; color: #0f8f83; background: transparent; font-weight: 700; text-decoration: underline; }
.home-page__visual { position: relative; z-index: 1; display: grid; min-width: 0; place-items: center; }
.home-page__visual img { position: relative; z-index: 1; display: block; width: min(100%, 770px); height: auto; max-height: 78vh; object-fit: contain; filter: drop-shadow(0 22px 22px rgba(41, 138, 140, .07)); }
.home-page__visual-halo { position: absolute; width: 80%; aspect-ratio: 1; border-radius: 50%; background: radial-gradient(circle, rgba(144, 238, 226, .35), rgba(144, 238, 226, 0) 68%); }
.home-page__glow { position: absolute; z-index: -1; border-radius: 50%; filter: blur(2px); pointer-events: none; }
.home-page__glow--top { top: -22vh; right: 12vw; width: 38vw; height: 38vw; background: rgba(202, 247, 242, .5); }
.home-page__glow--bottom { bottom: -25vh; left: -12vw; width: 48vw; height: 36vw; background: rgba(182, 243, 235, .42); }
.home-page__curve { position: absolute; z-index: -1; width: 52vw; height: 21vw; border: 2px solid rgba(139, 226, 218, .26); border-left-color: transparent; border-bottom-color: transparent; border-radius: 50%; transform: rotate(-19deg); pointer-events: none; }
.home-page__curve--one { top: 19vh; right: 12vw; }
.home-page__curve--two { top: 31vh; right: 16vw; transform: rotate(-19deg) scale(.82); }
.home-float-nav { position: fixed; z-index: 5; top: 50%; right: clamp(16px, 2.2vw, 36px); display: flex; flex-direction: column; gap: 14px; transform: translateY(-50%); }
.home-float-nav__item { display: flex; align-items: center; justify-content: flex-end; min-height: 54px; color: #174f58; }
.home-float-nav__label { width: 0; max-width: 0; overflow: hidden; padding: 8px 0; border-radius: 10px 0 0 10px; color: white; background: #185a60; font-size: 14px; font-weight: 700; white-space: nowrap; opacity: 0; transform: translateX(12px); transition: max-width .24s ease, padding .24s ease, opacity .18s ease, transform .24s ease; }
.home-float-nav__item:hover .home-float-nav__label, .home-float-nav__item:focus-visible .home-float-nav__label { width: 92px; max-width: 92px; padding: 8px 13px 8px 15px; opacity: 1; transform: translateX(0); }
.home-float-nav__button { display: grid; width: 56px; height: 56px; flex: 0 0 56px; place-items: center; border: 1px solid rgba(255,255,255,.84); border-radius: 50%; color: #1db8ac; background: rgba(255,255,255,.82); box-shadow: 0 10px 26px rgba(33, 114, 118, .1); transition: color .2s ease, background .2s ease, transform .2s ease; }
.home-float-nav__item:hover .home-float-nav__button, .home-float-nav__item:focus-visible .home-float-nav__button { color: white; background: #20b9ad; transform: scale(1.04); }
.home-float-nav__item:focus-visible { outline: 3px solid rgba(25, 185, 169, .3); outline-offset: 4px; border-radius: 30px; }
@media (max-width: 1050px) { .home-page__content { padding-right: 92px; padding-left: 54px; grid-template-columns: minmax(340px, .9fr) minmax(380px, 1.1fr); gap: 20px; } .home-page h1 { font-size: clamp(50px, 6vw, 76px); } .home-page__subtitle { font-size: clamp(18px, 2vw, 25px); } .home-stats { gap: 12px; } .home-stat-card { padding: 18px; } .home-stat-card__icon { flex-basis: 50px; width: 50px; height: 50px; } }
@media (max-width: 760px) { .home-page { overflow-y: auto; } .home-page__content { min-height: 100vh; padding: 58px 76px 52px 24px; grid-template-columns: 1fr; align-content: center; gap: 8px; } .home-page__copy { padding: 0; } .home-page__eyebrow { margin-bottom: 17px; font-size: 16px; } .home-page h1 { font-size: clamp(46px, 15vw, 72px); } .home-page__subtitle { margin-top: 18px; font-size: 19px; } .home-stats { margin-top: 34px; gap: 10px; } .home-stat-card { min-height: 100px; gap: 10px; padding: 15px 12px; border-radius: 14px; } .home-stat-card__icon { flex-basis: 42px; width: 42px; height: 42px; } .home-stat-card__icon svg { width: 22px; height: 22px; } .home-stat-card__label { font-size: 13px; } .home-stat-card strong { margin-top: 5px; font-size: 27px; } .home-page__visual { order: -1; margin: -16px 0 -5px; } .home-page__visual img { width: min(100%, 470px); max-height: 38vh; } .home-page__visual-halo { width: 82%; } .home-float-nav { right: 12px; gap: 10px; } .home-float-nav__button { width: 46px; height: 46px; flex-basis: 46px; } .home-float-nav__label { font-size: 12px; } }
@media (max-width: 420px) { .home-page__content { padding-right: 66px; padding-left: 18px; } .home-stat-card__label { white-space: normal; line-height: 1.25; } }
</style>
