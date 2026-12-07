/**
 * Утилиты для внешних рецептов (RecipeAPI.io).
 */
import type { ExternalRecipeIngredient } from '@mintkitchen/api';

/** По ТЗ в карточке показываем строго первые 60 символов описания. */
export const DESCRIPTION_LIMIT = 60;

/** Описание для карточки: первые `limit` символов + «…», если текст длиннее. */
export function shortDescription(text: string | null | undefined, limit = DESCRIPTION_LIMIT): string {
  const value = text ?? '';
  return value.length > limit ? `${value.slice(0, limit)}…` : value;
}

/** Строка ингредиента: `raw`, иначе `amount` + `name`. */
export function formatIngredient(ing: ExternalRecipeIngredient): string {
  const raw = (ing.raw ?? '').trim();
  if (raw) return raw;
  return [ing.amount, ing.name]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(' ');
}
