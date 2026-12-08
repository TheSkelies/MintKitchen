<script setup lang="ts">
import { ref, onMounted } from 'vue';
import type { Recipe } from '@mintkitchen/api';
import { favoritesApi, productsApi, shoppingApi } from '@mintkitchen/api';

const props = defineProps<{ recipe: Recipe }>();
defineEmits<{ close: [] }>();

const isFavorite = ref(false);
const favoriteLoading = ref(false);
const favoriteError = ref<string | null>(null);

// Добавление недостающих ингредиентов в список покупок.
const shoppingLoading = ref(false);
const shoppingNotice = ref<string | null>(null);
const shoppingError = ref<string | null>(null);

// При открытии — проверяем, в избранном ли рецепт
onMounted(async () => {
  try {
    const favs = await favoritesApi.getAll();
    isFavorite.value = favs.some((r) => r.id === props.recipe.id);
  } catch (e) {
    console.warn('Не удалось загрузить избранное', e);
  }
});

const toggleFavorite = async () => {
  favoriteError.value = null;
  favoriteLoading.value = true;
  try {
    if (isFavorite.value) {
      await favoritesApi.remove(props.recipe.id);
      isFavorite.value = false;
    } else {
      await favoritesApi.add(props.recipe.id);
      isFavorite.value = true;
    }
  } catch (e: any) {
    console.warn('Не удалось обновить избранное', e);
    favoriteError.value = 'Не удалось сохранить в избранное';
  } finally {
    favoriteLoading.value = false;
  }
};

/** Разбирает строку вида «100 мл» на числовой amount и текстовый unit. */
const parseIngredientAmount = (raw: string): { amount: number; unit: string } => {
  const text = (raw || '').trim();
  const match = text.match(/^(\d+[.,]?\d*)\s*(.*)$/);
  if (match) {
    const value = Number.parseFloat(match[1].replace(',', '.'));
    const unit = match[2].trim();
    return { amount: Number.isFinite(value) && value > 0 ? value : 1, unit: unit || 'шт' };
  }
  return { amount: 1, unit: text || 'шт' };
};

// Отправляет в список покупок ингредиенты, которых нет в холодильнике.
const addMissingToShopping = async () => {
  if (shoppingLoading.value) return;
  shoppingLoading.value = true;
  shoppingNotice.value = null;
  shoppingError.value = null;

  try {
    // Загружаем продукты холодильника, чтобы не дублировать имеющееся.
    let fridgeNames: string[] = [];
    try {
      const products = await productsApi.getAll();
      fridgeNames = products.map((p) => p.name.trim().toLowerCase());
    } catch (e) {
      console.warn('Не удалось загрузить продукты холодильника', e);
    }
    const fridgeSet = new Set(fridgeNames);

    const missing = props.recipe.ingredients.filter(
      (ing) => ing.name && !fridgeSet.has(ing.name.trim().toLowerCase()),
    );

    if (missing.length === 0) {
      shoppingNotice.value = 'Все ингредиенты уже есть в холодильнике 👍';
      return;
    }

    await shoppingApi.add(
      missing.map((ing) => {
        const parsed = parseIngredientAmount(ing.amount);
        return { name: ing.name, amount: parsed.amount, unit: parsed.unit };
      }),
    );

    shoppingNotice.value = `Добавлено в список покупок: ${missing.length}`;
  } catch (e) {
    console.error('Не удалось добавить ингредиенты в список покупок', e);
    shoppingError.value = 'Не удалось добавить в список покупок. Попробуйте ещё раз.';
  } finally {
    shoppingLoading.value = false;
  }
};

const difficultyLabels: Record<string, string> = {
  easy: 'Легко', medium: 'Средне', hard: 'Сложно',
};
</script>

<template>
  <div
    class="mk-modal-overlay"
    style="position: fixed; inset: 0; background: rgba(80,55,53,0.4); display: flex; align-items: center; justify-content: center; z-index: 1000;"
    @click.self="$emit('close')"
  >
    <div class="mk-modal mk-modal--wide" style="max-height: 90vh; background: white; border-radius: 24px; box-shadow: 0 24px 60px rgba(105,77,75,0.22);">
      <!-- Хедер -->
      <div class="mk-modal-header" style="background: var(--mk-coffee); color: white; display: flex; justify-content: space-between; align-items: center; gap: 12px;">
        <div style="font-size: 20px; font-weight: 700; flex: 1; min-width: 0; word-break: break-word;">🍳 {{ recipe.title }}</div>
        <button
          @click="$emit('close')"
          style="width: 36px; height: 36px; border-radius: 18px; border: none; background: var(--mk-mint); color: var(--mk-coffee); font-weight: 700; cursor: pointer;"
        >
          ✕
        </button>
      </div>

      <!-- Тело -->
      <div class="mk-modal-body" style="display: flex; flex-direction: column; gap: 16px;">
        <!-- Мета -->
        <div style="display: flex; gap: 10px; flex-wrap: wrap;">
          <span style="padding: 6px 12px; border-radius: 999px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 13px; font-weight: 600;">⏱ {{ recipe.cookTime }} мин</span>
          <span style="padding: 6px 12px; border-radius: 999px; background: var(--mk-blue-soft); color: var(--mk-coffee); font-size: 13px; font-weight: 600;">🍽 {{ recipe.servings }} порции</span>
          <span style="padding: 6px 12px; border-radius: 999px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 13px; font-weight: 600;">🔥 {{ difficultyLabels[recipe.difficulty] || recipe.difficulty }}</span>
        </div>

        <p style="font-size: 14px; color: var(--mk-coffee); line-height: 1.5;">{{ recipe.description }}</p>

        <!-- Ингредиенты -->
        <div>
          <div style="font-size: 11px; font-weight: 700; color: var(--mk-coffee-light); letter-spacing: 1px; margin-bottom: 10px;">ИНГРЕДИЕНТЫ</div>
          <div style="display: flex; flex-direction: column; gap: 6px;">
            <div v-for="(ing, i) in recipe.ingredients" :key="i" style="display: flex; gap: 10px; align-items: center; font-size: 14px; color: var(--mk-coffee);">
              <span style="width: 6px; height: 6px; border-radius: 3px; background: var(--mk-mint);"></span>
              {{ ing.name }} — {{ ing.amount }}
            </div>
          </div>
        </div>

        <!-- Шаги -->
        <div>
          <div style="font-size: 11px; font-weight: 700; color: var(--mk-coffee-light); letter-spacing: 1px; margin-bottom: 10px;">ПРИГОТОВЛЕНИЕ</div>
          <div style="display: flex; flex-direction: column; gap: 8px;">
            <div v-for="(s, i) in recipe.steps" :key="i" style="font-size: 14px; color: var(--mk-coffee); line-height: 1.5;">
              {{ i + 1 }}. {{ s }}
            </div>
          </div>
        </div>

        <!-- Ошибка -->
        <div v-if="favoriteError" style="padding: 10px 14px; border-radius: 10px; background: #FFE5E0; color: #8B3A2E; font-size: 13px;">
          {{ favoriteError }}
        </div>

        <!-- Уведомление о списке покупок -->
        <div v-if="shoppingNotice" style="padding: 10px 14px; border-radius: 10px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 13px;">
          ✅ {{ shoppingNotice }}
        </div>
        <div v-if="shoppingError" style="padding: 10px 14px; border-radius: 10px; background: #FFE5E0; color: #8B3A2E; font-size: 13px;">
          ⚠️ {{ shoppingError }}
        </div>

        <!-- Кнопки -->
        <div style="display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; margin-top: 8px;">
          <button
            @click="addMissingToShopping"
            :disabled="shoppingLoading"
            :style="{
              padding: '12px 24px',
              borderRadius: 12,
              border: '1px solid var(--mk-coffee)',
              background: 'white',
              color: 'var(--mk-coffee)',
              fontWeight: 600,
              cursor: shoppingLoading ? 'wait' : 'pointer',
              opacity: shoppingLoading ? 0.7 : 1,
            }"
          >
            {{ shoppingLoading ? 'Добавляем…' : '🛒 Добавить недостающие в список покупок' }}
          </button>
          <button
            @click="toggleFavorite"
            :disabled="favoriteLoading"
            :style="{
              padding: '12px 24px',
              borderRadius: 12,
              border: isFavorite ? '1px solid var(--mk-coffee)' : 'none',
              background: isFavorite ? 'white' : 'var(--mk-mint)',
              color: 'var(--mk-coffee)',
              fontWeight: 600,
              cursor: favoriteLoading ? 'wait' : 'pointer',
              opacity: favoriteLoading ? 0.7 : 1,
            }"
          >
            {{ favoriteLoading ? '...' : isFavorite ? '💔 Убрать из избранного' : '⭐ В избранное' }}
          </button>
          <button
            @click="$emit('close')"
            style="padding: 12px 24px; border-radius: 12px; background: white; color: var(--mk-coffee); border: 1px solid var(--mk-border); cursor: pointer;"
          >
            Закрыть
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
