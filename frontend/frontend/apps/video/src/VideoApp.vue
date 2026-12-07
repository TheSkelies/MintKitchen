<script setup lang="ts">
import { onMounted, ref } from 'vue';
import type { VideoRecipe } from '@mintkitchen/api';
import { useVideoStore } from './store';
import VideoCard from './components/VideoCard.vue';
import VideoPlayerModal from './components/VideoPlayerModal.vue';

const store = useVideoStore();
const activeVideo = ref<VideoRecipe | null>(null);

onMounted(() => {
  // Сразу грузим категории и «Случайные 5» (category_id не передаётся).
  store.loadInitial();
});

// Единый стиль селекта проекта (см. страницу «Доп. рецепты»).
const selectStyle: Record<string, string> = {
  height: '42px',
  minWidth: '220px',
  padding: '0 14px',
  borderRadius: '10px',
  border: '1px solid var(--mk-border)',
  background: 'white',
  color: 'var(--mk-coffee)',
  fontSize: '14px',
  cursor: 'pointer',
};

/** '' → «Случайные 5», иначе — видео выбранной категории. */
const onCategoryChange = (event: Event) => {
  const target = event.target as HTMLSelectElement;
  store.selectCategory(target.value);
};
</script>

<template>
  <div style="padding: 48px; display: flex; flex-direction: column; gap: 20px;">
    <div>
      <h1 style="font-size: 32px; font-weight: 700; color: var(--mk-coffee);">Видео-рецепты</h1>
      <p style="font-size: 14px; color: var(--mk-muted); margin-top: 4px;">
        Готовь вместе с нами — 5 случайных рецептов или подборка по категории
      </p>
    </div>

    <!-- Фильтр по категориям -->
    <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
      <select
        :value="store.selectedCategoryId"
        @change="onCategoryChange"
        :disabled="store.loading || store.categoriesLoading"
        :style="selectStyle"
        aria-label="Категория видео-рецептов"
      >
        <option value="">🎲 Случайные 5</option>
        <option v-for="c in store.categories" :key="c.id" :value="c.id">
          {{ c.name }}
        </option>
      </select>

      <button
        @click="store.refresh()"
        :disabled="store.loading"
        style="padding: 9px 16px; border-radius: 999px; border: 1px solid var(--mk-border); background: white; color: var(--mk-coffee); font-size: 13px; font-weight: 600;"
        :style="{ opacity: store.loading ? 0.6 : 1, cursor: store.loading ? 'wait' : 'pointer' }"
      >
        🔄 Обновить
      </button>
    </div>

    <div v-if="store.categoriesLoading" style="font-size: 13px; color: var(--mk-muted);">
      Загружаем категории...
    </div>
    <div
      v-else-if="store.categoriesError"
      style="padding: 12px 16px; border-radius: 12px; background: #FFF4F4; border: 1px solid #F3C6C6; color: #B00020; font-size: 13px;"
    >
      ⚠ {{ store.categoriesError }}
    </div>

    <!-- Состояния загрузки / ошибки / пустоты -->
    <div v-if="store.loading" style="font-size: 15px; color: var(--mk-muted); padding: 12px 0;">
      Загружаем видео-рецепты...
    </div>

    <div
      v-else-if="store.error"
      style="padding: 18px 20px; border-radius: 16px; background: #FFF4F4; border: 1px solid #F3C6C6; color: #B00020; font-size: 14px; display: flex; align-items: center; gap: 14px; flex-wrap: wrap;"
    >
      <span>❌ {{ store.error }}</span>
      <button
        @click="store.loadVideos()"
        style="padding: 9px 18px; border-radius: 10px; border: none; background: var(--mk-coffee); color: white; font-size: 13px; font-weight: 600; cursor: pointer;"
      >
        Повторить
      </button>
    </div>

    <div
      v-else-if="store.videos.length === 0"
      style="padding: 24px; border-radius: 16px; background: white; border: 1px dashed var(--mk-border); color: var(--mk-muted); font-size: 14px;"
    >
      {{ store.selectedCategoryId
        ? 'В этой категории пока нет видео-рецептов.'
        : 'Пока нет видео-рецептов. Добавьте их в админ-панели.' }}
    </div>

    <!-- Карточки -->
    <div v-else style="display: flex; flex-wrap: wrap; gap: 20px;">
      <VideoCard
        v-for="video in store.videos"
        :key="video.id"
        :video="video"
        @open="activeVideo = $event"
      />
    </div>

    <VideoPlayerModal
      v-if="activeVideo"
      :video="activeVideo"
      @close="activeVideo = null"
    />
  </div>
</template>
