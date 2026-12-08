<script setup lang="ts">
import { computed, ref } from 'vue';
import type { VideoRecipe } from '@mintkitchen/api';
import { resolveVideoSource, type VideoProvider } from '../utils/videoEmbed';

const props = defineProps<{ video: VideoRecipe }>();
const emit = defineEmits<{ open: [video: VideoRecipe] }>();

const source = computed(() => resolveVideoSource(props.video.videoUrl));
const thumbnail = computed(() => props.video.thumbnailUrl || source.value.thumbnail || '');
const thumbnailFailed = ref(false);

const providerLabels: Record<VideoProvider, string> = {
  youtube: 'YouTube',
  rutube: 'RuTube',
  vk: 'VK Видео',
  file: 'Видео',
  other: 'Ссылка',
};

const providerLabel = computed(() => providerLabels[source.value.provider]);
</script>

<template>
  <div
    role="button"
    tabindex="0"
    :aria-label="`Смотреть видео: ${video.title}`"
    @click="emit('open', video)"
    @keydown.enter="emit('open', video)"
    class="mk-video-card"
    style="background: white; border-radius: 20px; border: 1px solid var(--mk-border); overflow: hidden; box-shadow: 0 8px 24px rgba(105,77,75,0.06); cursor: pointer; display: flex; flex-direction: column;"
  >
    <!-- Превью -->
    <div style="position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; background: linear-gradient(135deg, var(--mk-mint), var(--mk-blue));">
      <img
        v-if="thumbnail && !thumbnailFailed"
        :src="thumbnail"
        :alt="video.title"
        @error="thumbnailFailed = true"
        style="width: 100%; height: 100%; object-fit: cover; display: block;"
      />
      <div style="position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: rgba(80,55,53,0.18);">
        <span style="width: 56px; height: 56px; border-radius: 50%; background: white; display: flex; align-items: center; justify-content: center; font-size: 20px; color: var(--mk-coffee); box-shadow: 0 6px 18px rgba(80,55,53,0.25);">
          ▶
        </span>
      </div>
      <span style="position: absolute; top: 10px; left: 10px; padding: 4px 10px; border-radius: 999px; background: rgba(105,77,75,0.85); color: white; font-size: 11px; font-weight: 600;">
        {{ providerLabel }}
      </span>
    </div>

    <!-- Инфо -->
    <div style="padding: 14px 16px; display: flex; flex-direction: column; gap: 6px;">
      <div style="font-size: 16px; font-weight: 700; color: var(--mk-coffee); line-height: 1.3;">
        {{ video.title }}
      </div>
      <div
        v-if="video.categoryName"
        style="align-self: flex-start; font-size: 11px; font-weight: 600; color: var(--mk-coffee); background: var(--mk-mint-soft); padding: 4px 10px; border-radius: 999px;"
      >
        {{ video.categoryName }}
      </div>
    </div>
  </div>
</template>
