<script setup lang="ts">
import { ref, onMounted } from 'vue';
import {
  recipesApi,
  videosApi,
  categoriesApi,
  authApi,
  type Category,
  type VideoRecipe,
} from '@mintkitchen/api';

// ============================================================
// Проверка доступа (серверная проверка роли через /auth/me)
// ============================================================
const checkingAccess = ref(true);
const accessDenied = ref(false);
const accessError = ref('');

// ============================================================
// Категории видео
// ============================================================
const categories = ref<Category[]>([]);
const newCategoryName = ref('');
const creatingCategory = ref(false);
const categoryError = ref<string | null>(null);
const categorySuccess = ref<string | null>(null);

// ============================================================
// Форма добавления видео-рецепта
// ============================================================
const videoTitle = ref('');
const selectedCategoryId = ref('');
const videoUrl = ref('');
const submittingVideo = ref(false);
const videoError = ref<string | null>(null);
const videoSuccess = ref<string | null>(null);

// ============================================================
// Список видео выбранной категории (для удаления)
// ============================================================
const listCategoryId = ref('');
const videos = ref<VideoRecipe[]>([]);
const videosLoading = ref(false);
const videosError = ref<string | null>(null);
const deletingId = ref<string | null>(null);

// ============================================================
// Состояние импорта JSON
// ============================================================
const importing = ref(false);
const importResult = ref<{
  recipes_processed: number;
  recipes_skipped: number;
  ingredients_processed: number;
  recipe_ingredients_processed: number;
} | null>(null);
const importError = ref<string | null>(null);
const onConflict = ref<'overwrite' | 'skip'>('skip');
const fileInput = ref<HTMLInputElement | null>(null);

// ============================================================
// Хелперы
// ============================================================
const getApiError = (e: any, fallback: string): string => {
  const status = e?.response?.status;
  if (status === 401 || status === 403) {
    return 'Требуются права администратора. Войдите под аккаунтом с ролью «admin».';
  }
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item: any) => item?.msg).filter(Boolean).join('; ');
  }
  if (e?.response?.data?.message) return String(e.response.data.message);
  if (e?.code === 'ERR_NETWORK') return 'Бэкенд недоступен. Проверьте, что сервер запущен на :8000.';
  return e?.message || fallback;
};

const checkAccess = async (): Promise<boolean> => {
  if (!localStorage.getItem('mk_token')) {
    accessDenied.value = true;
    accessError.value = 'Вы не авторизованы. Войдите под аккаунтом администратора.';
    checkingAccess.value = false;
    return false;
  }

  try {
    const me = await authApi.me();
    if (me.role !== 'admin') {
      accessDenied.value = true;
      accessError.value = 'У вашего аккаунта нет прав администратора.';
      return false;
    }
    return true;
  } catch (e: any) {
    accessDenied.value = true;
    accessError.value = getApiError(e, 'Не удалось проверить права доступа.');
    return false;
  } finally {
    checkingAccess.value = false;
  }
};

const loadCategories = async () => {
  categoryError.value = null;
  try {
    categories.value = await categoriesApi.getAll();
    if (categories.value.length) {
      if (!selectedCategoryId.value) selectedCategoryId.value = categories.value[0].id;
      if (!listCategoryId.value) listCategoryId.value = categories.value[0].id;
    }
  } catch (e: any) {
    categoryError.value = getApiError(e, 'Не удалось загрузить категории');
  }
};

const loadVideos = async () => {
  videosError.value = null;
  if (!listCategoryId.value) {
    videos.value = [];
    return;
  }

  videosLoading.value = true;
  try {
    videos.value = await videosApi.getAll({ categoryId: listCategoryId.value, limit: 50 });
  } catch (e: any) {
    videos.value = [];
    videosError.value = getApiError(e, 'Не удалось загрузить видео');
  } finally {
    videosLoading.value = false;
  }
};

// ============================================================
// Импорт JSON-файла рецептов
// ============================================================
const handleFileSelect = async (event: Event) => {
  const target = event.target as HTMLInputElement;
  const file = target.files?.[0];
  if (!file) return;

  importing.value = true;
  importResult.value = null;
  importError.value = null;

  try {
    // POST /recipes/import?on_conflict=skip
    // Body: multipart/form-data с файлом
    const result = await recipesApi.importFile(file, onConflict.value);
    importResult.value = result;
  } catch (e: any) {
    importError.value = getApiError(e, 'Ошибка импорта');
  } finally {
    importing.value = false;
    // Сбрасываем input, чтобы можно было загрузить тот же файл снова
    if (fileInput.value) fileInput.value.value = '';
  }
};

const openFileDialog = () => {
  fileInput.value?.click();
};

// ============================================================
// Создание категории: POST /video-categories
// ============================================================
const createCategory = async () => {
  const name = newCategoryName.value.trim();
  if (!name || creatingCategory.value) return;

  creatingCategory.value = true;
  categoryError.value = null;
  categorySuccess.value = null;

  try {
    const created = await categoriesApi.create({ name });
    categories.value = [...categories.value, created]
      .sort((a, b) => a.name.localeCompare(b.name, 'ru'));
    selectedCategoryId.value = created.id;
    listCategoryId.value = created.id;
    newCategoryName.value = '';
    categorySuccess.value = `Категория «${created.name}» создана`;
    await loadVideos();
  } catch (e: any) {
    categoryError.value = getApiError(e, 'Не удалось создать категорию');
  } finally {
    creatingCategory.value = false;
  }
};

// ============================================================
// Создание видео-рецепта: POST /video-recipes
// ============================================================
const submitVideo = async () => {
  videoError.value = null;
  videoSuccess.value = null;

  const title = videoTitle.value.trim();
  const url = videoUrl.value.trim();

  if (!title || !selectedCategoryId.value || !url) {
    videoError.value = 'Заполните название, категорию и ссылку на видео';
    return;
  }

  submittingVideo.value = true;
  try {
    const created = await videosApi.create({
      title,
      categoryId: selectedCategoryId.value,
      videoUrl: url,
    });

    videoTitle.value = '';
    videoUrl.value = '';
    videoSuccess.value = `Видео «${created.title}» добавлено в категорию «${created.categoryName}»`;

    if (listCategoryId.value === created.categoryId) {
      await loadVideos();
    }
  } catch (e: any) {
    videoError.value = getApiError(e, 'Не удалось сохранить видео');
  } finally {
    submittingVideo.value = false;
  }
};

// ============================================================
// Удаление видео-рецепта: DELETE /video-recipes/{id}
// ============================================================
const removeVideo = async (video: VideoRecipe) => {
  if (deletingId.value) return;
  if (!window.confirm(`Удалить видео «${video.title}»?`)) return;

  deletingId.value = video.id;
  videosError.value = null;

  try {
    await videosApi.remove(video.id);
    videos.value = videos.value.filter((item) => item.id !== video.id);
  } catch (e: any) {
    videosError.value = getApiError(e, 'Не удалось удалить видео');
  } finally {
    deletingId.value = null;
  }
};

onMounted(async () => {
  if (!(await checkAccess())) return;
  await loadCategories();
  await loadVideos();
});
</script>

<template>
  <div style="padding: 48px; display: flex; flex-direction: column; gap: 28px;">
    <div
      v-if="checkingAccess"
      style="padding: 32px; border-radius: 20px; background: white; border: 1px solid var(--mk-border); color: var(--mk-muted); font-size: 15px;"
    >
      Проверяем права доступа...
    </div>

    <div
      v-else-if="accessDenied"
      style="padding: 32px; border-radius: 20px; background: #FFF4F4; border: 1px solid #F3C6C6; color: #B00020; display: flex; flex-direction: column; gap: 10px;"
    >
      <div style="font-size: 22px; font-weight: 700;">🔒 Доступ запрещён</div>
      <div style="font-size: 15px; line-height: 1.5;">{{ accessError }}</div>
      <div style="font-size: 13px; color: #8A4A4A;">
        Админ-панель доступна только пользователям с ролью «admin».
      </div>
    </div>

    <template v-else>
    <div>
      <h1 style="font-size: 32px; font-weight: 700; color: var(--mk-coffee);">Админ-панель</h1>
      <p style="font-size: 14px; color: var(--mk-muted); margin-top: 4px;">
        Управление рецептами и видео-контентом
      </p>
    </div>

    <!-- ============================================================
         Секция 1: Импорт рецептов из JSON
    ============================================================ -->
    <div style="background: white; border-radius: 20px; padding: 28px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 16px;">
      <div style="display: flex; justify-content: space-between; align-items: center;">
        <div>
          <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
            📦 Импорт рецептов из JSON
          </div>
          <div style="font-size: 13px; color: var(--mk-muted); margin-top: 4px;">
            Загрузи файл вида <code>final_recipes_ru.json</code> — рецепты появятся в базе
          </div>
        </div>
      </div>

      <!-- Настройки импорта -->
      <div style="display: flex; align-items: center; gap: 16px; flex-wrap: wrap;">
        <div style="display: flex; align-items: center; gap: 8px;">
          <span style="font-size: 13px; color: var(--mk-muted);">При совпадении ID:</span>
          <select
            v-model="onConflict"
            style="padding: 8px 14px; border-radius: 10px; border: 1px solid var(--mk-border); background: white; color: var(--mk-coffee); font-size: 13px; cursor: pointer;"
          >
            <option value="skip">Пропустить (skip)</option>
            <option value="overwrite">Перезаписать (overwrite)</option>
          </select>
        </div>

        <button
          @click="openFileDialog"
          :disabled="importing"
          style="padding: 12px 22px; background: var(--mk-mint); color: var(--mk-coffee); border: none; border-radius: 12px; font-size: 15px; font-weight: 700; cursor: pointer; opacity: 1;"
          :style="{ opacity: importing ? 0.6 : 1, cursor: importing ? 'wait' : 'pointer' }"
        >
          {{ importing ? 'Импортируем...' : '📁 Выбрать файл и импортировать' }}
        </button>

        <!-- Скрытый input -->
        <input
          ref="fileInput"
          type="file"
          accept=".json,application/json"
          @change="handleFileSelect"
          style="display: none;"
        />
      </div>

      <!-- Результат импорта -->
      <div
        v-if="importResult"
        style="padding: 16px; border-radius: 12px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 14px; line-height: 1.6;"
      >
        <div style="font-weight: 700; margin-bottom: 6px;">✅ Импорт завершён</div>
        <div>Обработано рецептов: <b>{{ importResult.recipes_processed }}</b></div>
        <div>Пропущено (уже были): <b>{{ importResult.recipes_skipped }}</b></div>
        <div>Добавлено ингредиентов: <b>{{ importResult.ingredients_processed }}</b></div>
        <div>Связок рецепт-ингредиент: <b>{{ importResult.recipe_ingredients_processed }}</b></div>
      </div>

      <!-- Ошибка -->
      <div
        v-if="importError"
        style="padding: 16px; border-radius: 12px; background: #FFE0E0; color: #B00020; font-size: 14px;"
      >
        ❌ {{ importError }}
      </div>

      <!-- Пример формата -->
      <details style="font-size: 13px; color: var(--mk-coffee-light);">
        <summary style="cursor: pointer; font-weight: 600;">Показать ожидаемый формат файла</summary>
        <pre style="margin-top: 10px; padding: 14px; background: var(--mk-bg-blue); border-radius: 10px; overflow-x: auto; font-size: 12px; line-height: 1.5;">{{ `{
  "recipes": [
    {
      "id": "52834",
      "title": "Бефстроганов",
      "description": "...",
      "prep_time_min": 15,
      "cook_time_min": 30,
      "servings": 4,
      "image_url": "https://...",
      "video_url": "https://youtube.com/...",
      "instructions": ["Шаг 1", "Шаг 2"],
      "ingredients": [
        {
          "name_normalized": "говядина",
          "synonyms": ["говяжья вырезка"],
          "amount": 500,
          "unit": "г",
          "is_core": true,
          "category": "мясо"
        }
      ]
    }
  ]
}` }}</pre>
      </details>
    </div>

    <!-- ============================================================
         Секция 2: Создание категории видео
    ============================================================ -->
    <div style="background: white; border-radius: 20px; padding: 28px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 14px;">
      <div>
        <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
          🗂 Категории видео
        </div>
        <div style="font-size: 13px; color: var(--mk-muted); margin-top: 4px;">
          POST /video-categories · создание доступно только администратору
        </div>
      </div>

      <div style="display: flex; gap: 10px; flex-wrap: wrap;">
        <input
          v-model="newCategoryName"
          @keyup.enter="createCategory"
          placeholder="Название категории, например «Супы»"
          :disabled="creatingCategory"
          style="flex: 1; min-width: 240px; height: 48px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--mk-border); background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px;"
        />
        <button
          @click="createCategory"
          :disabled="creatingCategory || !newCategoryName.trim()"
          style="padding: 0 24px; height: 48px; border: none; border-radius: 12px; background: var(--mk-mint); color: var(--mk-coffee); font-size: 15px; font-weight: 700;"
          :style="{ opacity: creatingCategory || !newCategoryName.trim() ? 0.6 : 1, cursor: creatingCategory ? 'wait' : 'pointer' }"
        >
          {{ creatingCategory ? 'Создаём...' : '+ Создать категорию' }}
        </button>
      </div>

      <div
        v-if="categorySuccess"
        style="padding: 14px 16px; border-radius: 12px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 14px;"
      >
        ✅ {{ categorySuccess }}
      </div>
      <div
        v-if="categoryError"
        style="padding: 14px 16px; border-radius: 12px; background: #FFE0E0; color: #B00020; font-size: 14px;"
      >
        ❌ {{ categoryError }}
      </div>

      <div v-if="categories.length" style="display: flex; flex-wrap: wrap; gap: 8px;">
        <span
          v-for="c in categories"
          :key="c.id"
          style="padding: 7px 14px; border-radius: 999px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 13px; border: 1px solid var(--mk-border);"
        >
          {{ c.name }} · id {{ c.id }}
        </span>
      </div>
      <div v-else style="font-size: 13px; color: var(--mk-muted);">
        Категорий пока нет — создайте первую, чтобы добавлять видео.
      </div>
    </div>

    <!-- ============================================================
         Секция 3: Добавление видео-рецепта
    ============================================================ -->
    <div style="background: white; border-radius: 20px; padding: 28px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 14px;">
      <div>
        <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
          🎬 Добавить видео-рецепт
        </div>
        <div style="font-size: 13px; color: var(--mk-muted); margin-top: 4px;">
          POST /video-recipes · body: title, category_id, video_url
        </div>
      </div>

      <div style="display: flex; gap: 14px; flex-wrap: wrap;">
        <div style="flex: 2; min-width: 220px;">
          <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Название</label>
          <input
            v-model="videoTitle"
            placeholder="Куриный суп"
            :disabled="submittingVideo"
            style="width: 100%; height: 48px; margin-top: 6px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--mk-border); background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px;"
          />
        </div>

        <div style="flex: 1; min-width: 200px;">
          <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Категория</label>
          <select
            v-model="selectedCategoryId"
            :disabled="submittingVideo || !categories.length"
            style="width: 100%; height: 48px; margin-top: 6px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--mk-border); background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px;"
          >
            <option v-if="!categories.length" value="">Сначала создайте категорию</option>
            <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
        </div>
      </div>

      <div>
        <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Ссылка на видео</label>
        <input
          v-model="videoUrl"
          type="url"
          placeholder="https://youtube.com/watch?v=... / https://rutube.ru/video/... / https://vk.com/video-... или прямая .mp4"
          :disabled="submittingVideo"
          style="width: 100%; height: 48px; margin-top: 6px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--mk-border); background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px;"
        />
      </div>

      <div
        v-if="videoSuccess"
        style="padding: 14px 16px; border-radius: 12px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 14px;"
      >
        ✅ {{ videoSuccess }}
      </div>
      <div
        v-if="videoError"
        style="padding: 14px 16px; border-radius: 12px; background: #FFE0E0; color: #B00020; font-size: 14px;"
      >
        ❌ {{ videoError }}
      </div>

      <button
        @click="submitVideo"
        :disabled="submittingVideo || !categories.length"
        style="align-self: flex-start; padding: 14px 28px; border: none; border-radius: 14px; background: var(--mk-mint); color: var(--mk-coffee); font-size: 15px; font-weight: 700;"
        :style="{ opacity: submittingVideo || !categories.length ? 0.6 : 1, cursor: submittingVideo ? 'wait' : 'pointer' }"
      >
        {{ submittingVideo ? 'Сохраняем...' : 'Сохранить видео-рецепт' }}
      </button>
    </div>

    <!-- ============================================================
         Секция 4: Видео выбранной категории + удаление
    ============================================================ -->
    <div style="background: white; border-radius: 20px; padding: 28px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 14px;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap;">
        <div>
          <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
            📚 Видео в категории
          </div>
          <div style="font-size: 13px; color: var(--mk-muted); margin-top: 4px;">
            GET /video-recipes?category_id=…&amp;limit=50 · удаление через DELETE /video-recipes/{id}
          </div>
        </div>

        <div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap;">
          <select
            v-model="listCategoryId"
            @change="loadVideos"
            :disabled="!categories.length || videosLoading"
            style="height: 44px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--mk-border); background: white; color: var(--mk-coffee); font-size: 14px;"
          >
            <option v-if="!categories.length" value="">Нет категорий</option>
            <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
          <button
            @click="loadVideos"
            :disabled="videosLoading || !listCategoryId"
            style="height: 44px; padding: 0 18px; border: 1px solid var(--mk-border); border-radius: 12px; background: white; color: var(--mk-coffee); font-size: 14px; font-weight: 600;"
            :style="{ opacity: videosLoading || !listCategoryId ? 0.6 : 1, cursor: videosLoading ? 'wait' : 'pointer' }"
          >
            {{ videosLoading ? 'Загружаем...' : 'Обновить' }}
          </button>
        </div>
      </div>

      <div
        v-if="videosError"
        style="padding: 14px 16px; border-radius: 12px; background: #FFE0E0; color: #B00020; font-size: 14px;"
      >
        ❌ {{ videosError }}
      </div>
      <div v-else-if="videosLoading" style="font-size: 14px; color: var(--mk-muted);">
        Загружаем видео...
      </div>
      <div v-else-if="!videos.length" style="font-size: 14px; color: var(--mk-muted);">
        В этой категории пока нет видео.
      </div>
      <div v-else style="display: flex; flex-direction: column; gap: 8px; max-height: 420px; overflow-y: auto;">
        <div
          v-for="video in videos"
          :key="video.id"
          style="display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue);"
        >
          <div style="min-width: 0;">
            <div style="font-size: 14px; font-weight: 600; color: var(--mk-coffee); overflow: hidden; text-overflow: ellipsis;">
              {{ video.title }}
            </div>
            <a
              :href="video.videoUrl"
              target="_blank"
              rel="noopener noreferrer"
              style="font-size: 12px; color: var(--mk-muted); word-break: break-all;"
            >
              {{ video.videoUrl }}
            </a>
          </div>
          <button
            @click="removeVideo(video)"
            :disabled="deletingId === video.id"
            style="flex-shrink: 0; padding: 9px 16px; border: 1px solid #F3C6C6; border-radius: 10px; background: #FFF4F4; color: #B00020; font-size: 13px; font-weight: 600;"
            :style="{ opacity: deletingId === video.id ? 0.6 : 1, cursor: deletingId === video.id ? 'wait' : 'pointer' }"
          >
            {{ deletingId === video.id ? 'Удаляем...' : 'Удалить' }}
          </button>
        </div>
      </div>
    </div>
    </template>
  </div>
</template>