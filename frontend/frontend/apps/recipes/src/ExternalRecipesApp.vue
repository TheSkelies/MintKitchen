<script setup lang="ts">
import { onMounted, ref } from 'vue';
import type { ExternalRecipe } from '@mintkitchen/api';
import { useExternalRecipesStore } from './externalStore';
import ExternalRecipeCard from './components/ExternalRecipeCard.vue';
import ExternalRecipeModal from './components/ExternalRecipeModal.vue';

const store = useExternalRecipesStore();
const selectedRecipe = ref<ExternalRecipe | null>(null);

// Значения уходят в API как есть — RecipeAPI.io работает на английском.
const CUISINES: { value: string; label: string }[] = [
  { value: '', label: 'Любая кухня' },
  { value: 'american', label: 'Американская' },
  { value: 'british', label: 'Британская' },
  { value: 'chinese', label: 'Китайская' },
  { value: 'french', label: 'Французская' },
  { value: 'greek', label: 'Греческая' },
  { value: 'indian', label: 'Индийская' },
  { value: 'italian', label: 'Итальянская' },
  { value: 'japanese', label: 'Японская' },
  { value: 'mediterranean', label: 'Средиземноморская' },
  { value: 'mexican', label: 'Мексиканская' },
  { value: 'thai', label: 'Тайская' },
];

const MEAL_TYPES: { value: string; label: string }[] = [
  { value: '', label: 'Любой приём пищи' },
  { value: 'breakfast', label: 'Завтрак' },
  { value: 'lunch', label: 'Обед' },
  { value: 'dinner', label: 'Ужин' },
  { value: 'snack', label: 'Перекус' },
  { value: 'dessert', label: 'Десерт' },
];

const selectStyle: Record<string, string> = {
  height: '42px',
  padding: '0 14px',
  borderRadius: '10px',
  border: '1px solid var(--mk-border)',
  background: 'white',
  color: 'var(--mk-coffee)',
  fontSize: '14px',
  cursor: 'pointer',
};

onMounted(() => {
  // F5 или возврат на страницу: показываем сохранённые карточки без запроса
  // к бэкенду. Первый заход (sessionStorage пуст) — сразу просим подборку.
  if (store.restore()) return;
  void store.search();
});
</script>

<template>
  <div style="padding: 48px; display: flex; flex-direction: column; gap: 20px;">
    <div>
      <h1 style="font-size: 32px; font-weight: 700; color: var(--mk-coffee);">Доп. рецепты</h1>
      <p style="font-size: 14px; color: var(--mk-muted); margin-top: 4px;">
        Внешние рецепты из базы RecipeAPI.io — 10 случайных по выбранным фильтрам
      </p>
    </div>
    <!-- Поиск и фильтры -->
    <div style="background: white; border-radius: 20px; padding: 24px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 14px;">
      <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">Поиск</div>

      <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center;">
        <input
          v-model="store.query"
          @keyup.enter="store.search()"
          placeholder="Поиск по названию, например chicken..."
          style="flex: 1; min-width: 240px; height: 42px; padding: 0 14px; border: 1px solid var(--mk-border); border-radius: 10px; font-size: 14px; color: var(--mk-coffee);"
        />

        <select v-model="store.cuisine" :style="selectStyle" aria-label="Кухня">
          <option v-for="c in CUISINES" :key="c.value" :value="c.value">{{ c.label }}</option>
        </select>

        <select v-model="store.mealType" :style="selectStyle" aria-label="Приём пищи">
          <option v-for="m in MEAL_TYPES" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>

        <button
          @click="store.search()"
          :disabled="store.loading"
          style="height: 42px; padding: 0 20px; background: var(--mk-coffee); color: white; border: none; border-radius: 10px; font-size: 14px; font-weight: 600;"
          :style="{ opacity: store.loading ? 0.7 : 1, cursor: store.loading ? 'wait' : 'pointer' }"
        >
          🔎 {{ store.loading ? 'Ищем...' : 'Найти' }}
        </button>

        <button
          @click="store.resetFilters()"
          :disabled="store.loading"
          style="height: 42px; padding: 0 18px; background: white; border: 1px solid var(--mk-coffee); color: var(--mk-coffee); border-radius: 10px; font-size: 14px; font-weight: 600; cursor: pointer;"
        >
          Сбросить фильтры
        </button>
      </div>
    </div>
    <!-- Результаты поиска -->
    <div style="display: flex; flex-direction: column; gap: 12px;">
      <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;">
        <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
          Рецепты
          <span v-if="store.hasSearched" style="font-size: 14px; font-weight: 400; color: var(--mk-muted); margin-left: 10px;">
            {{ store.results.length }}
          </span>
        </div>
      </div>

      <div v-if="store.loading" style="font-size: 15px; color: var(--mk-muted); padding: 8px 0;">
        Загружаем рецепты...
      </div>

      <div
        v-else-if="store.error"
        style="padding: 16px 20px; border-radius: 16px; background: #FFF4F4; border: 1px solid #F3C6C6; color: #B00020; font-size: 14px; display: flex; align-items: center; gap: 14px; flex-wrap: wrap;"
      >
        <span>❌ {{ store.error }}</span>
        <button
          @click="store.search()"
          style="padding: 9px 18px; border-radius: 10px; border: none; background: var(--mk-coffee); color: white; font-size: 13px; font-weight: 600; cursor: pointer;"
        >
          Повторить
        </button>
      </div>

      <div
        v-else-if="!store.hasSearched"
        style="padding: 24px; border-radius: 16px; background: white; border: 1px dashed var(--mk-border); color: var(--mk-muted); font-size: 14px;"
      >
        Нажмите «Найти», чтобы получить новую подборку.
      </div>

      <div
        v-else-if="store.results.length === 0"
        style="padding: 24px; border-radius: 16px; background: white; border: 1px dashed var(--mk-border); color: var(--mk-muted); font-size: 14px;"
      >
        По вашему запросу ничего не найдено. Попробуйте изменить фильтры.
      </div>

      <div v-else style="display: flex; flex-wrap: wrap; gap: 20px;">
        <ExternalRecipeCard
          v-for="recipe in store.results"
          :key="recipe.id"
          :recipe="recipe"
          @open="selectedRecipe = $event"
        />
      </div>
    </div>

    <ExternalRecipeModal
      v-if="selectedRecipe"
      :recipe-id="selectedRecipe.id"
      :fallback-title="selectedRecipe.title"
      @close="selectedRecipe = null"
    />
  </div>
</template>
