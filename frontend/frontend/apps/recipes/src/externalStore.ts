/**
 * Стейт внешних рецептов (RecipeAPI.io) — Pinia.
 *
 * Поиск и фильтры выполняются на бэкенде:
 *   GET /recipes/external?q&page&per_page&cuisine&meal_type&randomize=true
 * При `randomize=true` бэкенд отдаёт 10 случайных рецептов по выбранным фильтрам
 * (перевод всей пачки — 1–2 запроса к переводчику).
 *
 * Текущая подборка и фильтры сохраняются в `sessionStorage`: после перезагрузки
 * страницы (F5) карточки восстанавливаются без нового запроса к бэкенду.
 * Новая случайная подборка запрашивается только при явном действии пользователя
 * — по кнопкам «Найти» и «Сбросить фильтры».
 */
import { defineStore } from 'pinia';
import { ref } from 'vue';
import { externalRecipesApi, type ExternalRecipe } from '@mintkitchen/api';

const PAGE_SIZE = 10;

/** Ключ sessionStorage с последней подборкой и фильтрами. */
const STORAGE_KEY = 'mk_external_recipes';

type PersistedState = {
  results: ExternalRecipe[];
  query: string;
  cuisine: string;
  mealType: string;
};

const getErrorMessage = (e: any, fallback: string): string => {
  if (e?.code === 'ERR_NETWORK') {
    return 'Бэкенд недоступен. Проверьте, что сервер запущен на :8000.';
  }
  if (e?.response?.status === 404) {
    return 'Эндпоинт внешних рецептов недоступен (404).';
  }
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return e?.message || fallback;
};

const isRecipe = (value: unknown): value is ExternalRecipe => {
  const recipe = value as Partial<ExternalRecipe> | null;
  return !!recipe && typeof recipe.id === 'string' && typeof recipe.title === 'string';
};

/** Читает сохранённую подборку; null — если в sessionStorage ничего нет. */
const readPersisted = (): PersistedState | null => {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PersistedState> | null;
    if (!parsed || !Array.isArray(parsed.results)) return null;
    return {
      results: parsed.results.filter(isRecipe),
      query: typeof parsed.query === 'string' ? parsed.query : '',
      cuisine: typeof parsed.cuisine === 'string' ? parsed.cuisine : '',
      mealType: typeof parsed.mealType === 'string' ? parsed.mealType : '',
    };
  } catch (e) {
    console.warn('Не удалось прочитать сохранённые внешние рецепты', e);
    return null;
  }
};

/** Сохраняет подборку и фильтры, чтобы F5 не тратил запрос к бэкенду. */
const writePersisted = (state: PersistedState): void => {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch (e) {
    console.warn('Не удалось сохранить внешние рецепты в sessionStorage', e);
  }
};

export const useExternalRecipesStore = defineStore('externalRecipes', () => {
  const query = ref('');
  const cuisine = ref('');
  const mealType = ref('');

  const results = ref<ExternalRecipe[]>([]);

  const loading = ref(false);
  const hasSearched = ref(false);

  const error = ref<string | null>(null);

  const persist = () => {
    writePersisted({
      results: results.value,
      query: query.value,
      cuisine: cuisine.value,
      mealType: mealType.value,
    });
  };

  /**
   * Восстанавливает карточки и фильтры из sessionStorage (F5 / возврат на страницу).
   * true — данные были и восстановлены; false — первый заход, нужен search().
   */
  const restore = (): boolean => {
    const persisted = readPersisted();
    if (!persisted) return false;
    query.value = persisted.query;
    cuisine.value = persisted.cuisine;
    mealType.value = persisted.mealType;
    results.value = persisted.results;
    error.value = null;
    hasSearched.value = true;
    return true;
  };

  /** Свежая случайная подборка из 10 рецептов по q + фильтрам cuisine / meal_type. */
  const search = async () => {
    loading.value = true;
    error.value = null;
    try {
      results.value = await externalRecipesApi.search({
        q: query.value,
        cuisine: cuisine.value || undefined,
        meal_type: mealType.value || undefined,
        page: 1,
        per_page: PAGE_SIZE,
        randomize: true,
      });
      hasSearched.value = true;
      // Новую подборку запоминаем: перезагрузка страницы её не потеряет.
      persist();
    } catch (e: any) {
      console.error('Не удалось получить внешние рецепты', e);
      results.value = [];
      error.value = getErrorMessage(e, 'Не удалось получить внешние рецепты');
    } finally {
      loading.value = false;
    }
  };

  /** Сбрасывает фильтры и сразу запрашивает новую случайную подборку. */
  const resetFilters = async () => {
    query.value = '';
    cuisine.value = '';
    mealType.value = '';
    await search();
  };

  return {
    query,
    cuisine,
    mealType,
    results,
    loading,
    hasSearched,
    error,
    restore,
    search,
    resetFilters,
  };
});
