/**
 * Стейт видео-рецептов и категорий (Pinia).
 *
 * selectedCategoryId === '' → «Случайные 5»:
 *   GET /video-recipes?limit=5 (бэкенд сам перемешивает)
 * selectedCategoryId === '<id>' → 5 рецептов категории:
 *   GET /video-recipes?category_id=<id>&limit=5
 */
import { defineStore } from 'pinia';
import { ref } from 'vue';
import { videosApi, categoriesApi, type VideoRecipe, type Category } from '@mintkitchen/api';

export const RANDOM_CATEGORY = '';

const getErrorMessage = (e: any, fallback: string): string => {
  if (e?.code === 'ERR_NETWORK') {
    return 'Бэкенд недоступен. Проверьте, что сервер запущен на :8000.';
  }
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return e?.message || fallback;
};

export const useVideoStore = defineStore('video', () => {
  const categories = ref<Category[]>([]);
  const videos = ref<VideoRecipe[]>([]);
  const selectedCategoryId = ref<string>(RANDOM_CATEGORY);
  const loading = ref(false);
  const categoriesLoading = ref(false);
  const error = ref<string | null>(null);
  const categoriesError = ref<string | null>(null);

  const loadCategories = async () => {
    categoriesLoading.value = true;
    categoriesError.value = null;
    try {
      categories.value = await categoriesApi.getAll();
    } catch (e: any) {
      console.error('Не удалось загрузить категории', e);
      categoriesError.value = getErrorMessage(e, 'Не удалось загрузить категории');
    } finally {
      categoriesLoading.value = false;
    }
  };

  const loadVideos = async () => {
    loading.value = true;
    error.value = null;
    try {
      videos.value = await videosApi.getAll({
        categoryId: selectedCategoryId.value || undefined,
        limit: 5,
      });
    } catch (e: any) {
      console.error('Не удалось загрузить видео', e);
      videos.value = [];
      error.value = getErrorMessage(e, 'Не удалось загрузить видео');
    } finally {
      loading.value = false;
    }
  };

  /** Клик по чипу категории: '' → случайные, иначе видео категории. */
  const selectCategory = async (categoryId: string) => {
    selectedCategoryId.value = categoryId;
    await loadVideos();
  };

  const showRandom = () => selectCategory(RANDOM_CATEGORY);

  const refresh = () => loadVideos();

  const loadInitial = async () => {
    await loadCategories();
    await loadVideos();
  };

  return {
    categories,
    videos,
    selectedCategoryId,
    loading,
    categoriesLoading,
    error,
    categoriesError,
    loadCategories,
    loadVideos,
    selectCategory,
    showRandom,
    refresh,
    loadInitial,
  };
});
