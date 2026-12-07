<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue';
import type { VideoRecipe } from '@mintkitchen/api';
import { resolveVideoSource } from '../utils/videoEmbed';

const props = defineProps<{ video: VideoRecipe }>();
const emit = defineEmits<{ close: [] }>();

const source = computed(() => resolveVideoSource(props.video.videoUrl));

const handleKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape') emit('close');
};

onMounted(() => {
  window.addEventListener('keydown', handleKeydown);
  document.body.style.overflow = 'hidden';
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown);
  document.body.style.overflow = '';
});
</script>

<template>
  <div
    style="position: fixed; inset: 0; background: rgba(80,55,53,0.65); display: flex; align-items: center; justify-content: center; z-index: 1200; padding: 24px;"
    @click.self="emit('close')"
  >
    <div style="width: min(960px, 100%); background: var(--mk-coffee-dark); border-radius: 20px; overflow: hidden; box-shadow: 0 30px 80px rgba(0,0,0,0.35);">
      <!-- Заголовок -->
      <div style="display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 18px; background: var(--mk-coffee); color: white;">
        <div style="min-width: 0;">
          <div style="font-size: 16px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
            {{ video.title }}
          </div>
          <div v-if="video.categoryName" style="font-size: 12px; color: var(--mk-mint);">
            {{ video.categoryName }}
          </div>
        </div>
        <button
          @click="emit('close')"
          aria-label="Закрыть"
          style="flex-shrink: 0; width: 36px; height: 36px; border-radius: 50%; border: none; background: rgba(255,255,255,0.12); color: white; font-size: 16px; cursor: pointer;"
        >
          ✕
        </button>
      </div>

      <!-- Плеер 16:9 -->
      <div style="position: relative; width: 100%; aspect-ratio: 16 / 9; background: black;">
        <iframe
          v-if="source.kind === 'iframe'"
          :src="source.url"
          :title="video.title"
          allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
          allowfullscreen
          frameborder="0"
          style="position: absolute; inset: 0; width: 100%; height: 100%; border: 0;"
        />

        <video
          v-else-if="source.kind === 'video'"
          :src="source.url"
          controls
          autoplay
          playsinline
          style="position: absolute; inset: 0; width: 100%; height: 100%; background: black;"
        />

        <div
          v-else
          style="position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 14px; padding: 24px; text-align: center; color: white;"
        >
          <div style="font-size: 15px; color: var(--mk-mint);">
            Этот формат ссылки не поддерживает встроенное воспроизведение.
          </div>
          <a
            v-if="source.url"
            :href="source.url"
            target="_blank"
            rel="noopener noreferrer"
            style="padding: 12px 22px; border-radius: 12px; background: var(--mk-mint); color: var(--mk-coffee); font-weight: 700; text-decoration: none;"
          >
            Открыть видео в новой вкладке
          </a>
          <div v-else style="font-size: 13px; color: #cfcfcf;">
            Ссылка на видео не указана.
          </div>
        </div>
      </div>

      <!-- Подвал -->
      <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 18px; color: var(--mk-mint-soft); font-size: 12px; flex-wrap: wrap;">
        <span style="word-break: break-all;">{{ video.videoUrl }}</span>
        <a
          v-if="video.videoUrl"
          :href="video.videoUrl"
          target="_blank"
          rel="noopener noreferrer"
          style="color: var(--mk-mint); text-decoration: none; font-weight: 600;"
        >
          Открыть в новой вкладке ↗
        </a>
      </div>
    </div>
  </div>
</template>
