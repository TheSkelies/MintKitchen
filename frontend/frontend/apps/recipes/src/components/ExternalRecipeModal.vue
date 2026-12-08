<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
import { externalRecipesApi, type ExternalRecipe } from '@mintkitchen/api';
import { formatIngredient } from '../utils/externalRecipe';

const props = defineProps<{ recipeId: string; fallbackTitle?: string }>();
const emit = defineEmits<{ close: [] }>();

const recipe = ref<ExternalRecipe | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);

const getErrorMessage = (e: any): string => {
  if (e?.code === 'ERR_NETWORK') {
    return 'Бэкенд недоступен. Проверьте, что сервер запущен на :8000.';
  }
  if (e?.response?.status === 404) {
    return 'Рецепт не найден (404).';
  }
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return e?.message || 'Не удалось загрузить рецепт';
};

/** Детальные данные грузим отдельным запросом GET /recipes/external/{id}. */
const load = async () => {
  loading.value = true;
  error.value = null;
  try {
    recipe.value = await externalRecipesApi.getById(props.recipeId);
  } catch (e: any) {
    console.error('Не удалось загрузить внешний рецепт', e);
    recipe.value = null;
    error.value = getErrorMessage(e);
  } finally {
    loading.value = false;
  }
};

const onKeydown = (e: KeyboardEvent) => {
  if (e.key === 'Escape') emit('close');
};

onMounted(() => {
  load();
  window.addEventListener('keydown', onKeydown);
});

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown);
});
</script>

<template>
  <div
    class="mk-modal-overlay"
    style="position: fixed; inset: 0; background: rgba(80,55,53,0.4); display: flex; align-items: center; justify-content: center; z-index: 1000;"
    @click.self="emit('close')"
  >
    <div class="mk-modal mk-modal--wide" style="max-height: 90vh; background: white; border-radius: 24px; box-shadow: 0 24px 60px rgba(105,77,75,0.22);">
      <!-- Хедер -->
      <div class="mk-modal-header" style="background: var(--mk-coffee); color: white; display: flex; justify-content: space-between; align-items: center; gap: 14px;">
        <div style="font-size: 20px; font-weight: 700; line-height: 1.3;">
          {{ recipe?.title || fallbackTitle || 'Внешний рецепт' }}
        </div>
        <button
          @click="emit('close')"
          aria-label="Закрыть"
          style="width: 36px; height: 36px; border-radius: 18px; border: none; background: var(--mk-mint); color: var(--mk-coffee); font-weight: 700; cursor: pointer; flex-shrink: 0;"
        >
          ✕
        </button>
      </div>

      <!-- Тело -->
      <div class="mk-modal-body" style="display: flex; flex-direction: column; gap: 18px;">
        <div v-if="loading" style="font-size: 14px; color: var(--mk-muted);">
          Загружаем рецепт...
        </div>

        <div
          v-else-if="error"
          style="padding: 14px 16px; border-radius: 12px; background: #FFF4F4; border: 1px solid #F3C6C6; color: #B00020; font-size: 14px; display: flex; align-items: center; gap: 14px; flex-wrap: wrap;"
        >
          <span>❌ {{ error }}</span>
          <button
            @click="load"
            style="padding: 8px 16px; border-radius: 10px; border: none; background: var(--mk-coffee); color: white; font-size: 13px; font-weight: 600; cursor: pointer;"
          >
            Повторить
          </button>
        </div>

        <template v-else-if="recipe">
          <!-- Описание -->
          <p style="font-size: 14px; color: var(--mk-coffee); line-height: 1.5;">
            {{ recipe.description }}
          </p>

          <!-- Ингредиенты -->
          <div>
            <div style="font-size: 11px; font-weight: 700; color: var(--mk-coffee-light); letter-spacing: 1px; margin-bottom: 10px;">
              ИНГРЕДИЕНТЫ
            </div>
            <div style="display: flex; flex-direction: column; gap: 6px;">
              <div
                v-for="(ing, i) in recipe.ingredients"
                :key="i"
                style="display: flex; gap: 10px; align-items: baseline; font-size: 14px; color: var(--mk-coffee);"
              >
                <span style="width: 6px; height: 6px; border-radius: 3px; background: var(--mk-mint); flex-shrink: 0;"></span>
                <span>{{ formatIngredient(ing) }}</span>
              </div>
              <div v-if="recipe.ingredients.length === 0" style="font-size: 14px; color: var(--mk-muted);">
                Ингредиенты не указаны
              </div>
            </div>
          </div>

          <!-- Инструкция приготовления -->
          <div>
            <div style="font-size: 11px; font-weight: 700; color: var(--mk-coffee-light); letter-spacing: 1px; margin-bottom: 10px;">
              ИНСТРУКЦИЯ ПРИГОТОВЛЕНИЯ
            </div>
            <div style="display: flex; flex-direction: column; gap: 8px;">
              <div
                v-for="(step, i) in recipe.instructions"
                :key="i"
                style="font-size: 14px; color: var(--mk-coffee); line-height: 1.5;"
              >
                {{ i + 1 }}. {{ step }}
              </div>
              <div v-if="recipe.instructions.length === 0" style="font-size: 14px; color: var(--mk-muted);">
                Инструкция не указана
              </div>
            </div>
          </div>
        </template>

        <!-- Кнопки -->
        <div style="display: flex; justify-content: flex-end; margin-top: 4px;">
          <button
            @click="emit('close')"
            style="padding: 12px 24px; border-radius: 12px; background: white; color: var(--mk-coffee); border: 1px solid var(--mk-border); cursor: pointer;"
          >
            Закрыть
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
