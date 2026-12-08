<script setup lang="ts">
import { computed } from 'vue';
import type { ExternalRecipe } from '@mintkitchen/api';
import { formatIngredient, shortDescription } from '../utils/externalRecipe';

const props = defineProps<{ recipe: ExternalRecipe }>();
const emit = defineEmits<{ open: [recipe: ExternalRecipe] }>();

/** Описание — строго первые 60 символов с многоточием. */
const description = computed(() => shortDescription(props.recipe.description));

/** Первые 5 ингредиентов: raw или name + amount. */
const ingredients = computed(() =>
  props.recipe.ingredients
    .slice(0, 5)
    .map(formatIngredient)
    .filter((line) => line.length > 0)
);

const hiddenIngredients = computed(() =>
  Math.max(props.recipe.ingredients.length - 5, 0)
);
</script>

<template>
  <div
    role="button"
    tabindex="0"
    :aria-label="`Открыть рецепт: ${recipe.title}`"
    @click="emit('open', recipe)"
    @keydown.enter="emit('open', recipe)"
    @keydown.space.prevent="emit('open', recipe)"
    class="mk-card"
    style="background: white; border-radius: 20px; border: 1px solid var(--mk-border); box-shadow: 0 8px 24px rgba(105,77,75,0.06); cursor: pointer; display: flex; flex-direction: column; overflow: hidden;"
  >
    <div style="padding: 18px 20px; display: flex; flex-direction: column; gap: 10px; flex: 1;">
      <div style="font-size: 17px; font-weight: 700; color: var(--mk-coffee); line-height: 1.3;">
        {{ recipe.title }}
      </div>

      <div style="font-size: 13px; color: var(--mk-muted); line-height: 1.45; min-height: 38px;">
        {{ description }}
      </div>

      <div style="display: flex; flex-direction: column; gap: 5px; border-top: 1px solid var(--mk-border); padding-top: 10px;">
        <div
          v-for="(line, i) in ingredients"
          :key="i"
          style="display: flex; gap: 8px; align-items: baseline; font-size: 13px; color: var(--mk-coffee); line-height: 1.4;"
        >
          <span style="width: 5px; height: 5px; border-radius: 3px; background: var(--mk-mint); flex-shrink: 0;"></span>
          <span>{{ line }}</span>
        </div>
        <div v-if="ingredients.length === 0" style="font-size: 13px; color: var(--mk-muted);">
          Ингредиенты не указаны
        </div>
        <div v-if="hiddenIngredients > 0" style="font-size: 12px; color: var(--mk-coffee-light); margin-top: 2px;">
          и ещё {{ hiddenIngredients }}…
        </div>
      </div>
    </div>

    <div style="padding: 10px 20px; background: var(--mk-mint-soft); display: flex; justify-content: space-between; align-items: center; gap: 10px;">
      <span style="font-size: 11px; font-weight: 700; color: var(--mk-coffee); letter-spacing: 0.4px;">
        {{ recipe.source || 'Внешний рецепт' }}
      </span>
      <span style="font-size: 13px; color: var(--mk-coffee-light);">Подробнее ›</span>
    </div>
  </div>
</template>
