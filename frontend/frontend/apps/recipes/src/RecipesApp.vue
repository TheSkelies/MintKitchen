<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useRecipesStore } from './store';
import RecipeDetailModal from './components/RecipeDetailModal.vue';
import { submissionsApi } from '@mintkitchen/api';
import type { Recipe, RecipeSubmission } from '@mintkitchen/api';

const store = useRecipesStore();
const newIngredient = ref('');
const selectedRecipe = ref<Recipe | null>(null);

// ============================================================
// Заявка на свой рецепт («✍️ Предложить свой рецепт»)
// ============================================================
const showSubmitModal = ref(false);
const submitForm = ref({
  title: '',
  description: '',
  ingredientsText: '',
  instructionsText: '',
  videoUrl: '',
});
const submitting = ref(false);
const submitError = ref<string | null>(null);
const submitSuccess = ref<string | null>(null);
const mySubmissions = ref<RecipeSubmission[]>([]);
const mySubmissionsLoading = ref(false);

const statusLabels: Record<string, string> = {
  pending: 'На проверке',
  approved: 'Одобрено',
  rejected: 'Отклонено',
};
const statusColors: Record<string, { bg: string; color: string }> = {
  pending: { bg: 'var(--mk-blue-soft)', color: 'var(--mk-coffee)' },
  approved: { bg: 'var(--mk-mint-soft)', color: 'var(--mk-coffee)' },
  rejected: { bg: '#FFE5E0', color: '#8B3A2E' },
};

const openSubmitModal = () => {
  showSubmitModal.value = true;
  submitError.value = null;
  submitSuccess.value = null;
  void loadMySubmissions();
};

const closeSubmitModal = () => {
  showSubmitModal.value = false;
};

const loadMySubmissions = async () => {
  mySubmissionsLoading.value = true;
  try {
    mySubmissions.value = await submissionsApi.getMy();
  } catch (e) {
    console.warn('Не удалось загрузить мои заявки', e);
    mySubmissions.value = [];
  } finally {
    mySubmissionsLoading.value = false;
  }
};

const submitRecipe = async () => {
  const title = submitForm.value.title.trim();
  if (!title || submitting.value) {
    submitError.value = 'Укажите название рецепта';
    return;
  }

  submitting.value = true;
  submitError.value = null;
  submitSuccess.value = null;
  try {
    await submissionsApi.create({
      title,
      description: submitForm.value.description,
      ingredientsText: submitForm.value.ingredientsText,
      instructionsText: submitForm.value.instructionsText,
      videoUrl: submitForm.value.videoUrl,
    });
    submitSuccess.value = 'Рецепт отправлен на проверку администратору!';
    submitForm.value = {
      title: '',
      description: '',
      ingredientsText: '',
      instructionsText: '',
      videoUrl: '',
    };
    await loadMySubmissions();
  } catch (e) {
    console.error('Не удалось отправить рецепт', e);
    submitError.value = 'Не удалось отправить рецепт. Проверьте подключение и попробуйте ещё раз.';
  } finally {
    submitting.value = false;
  }
};

const formatDate = (iso: string): string => {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' });
};

const handleAdd = () => {
  store.addIngredient(newIngredient.value.trim());
  newIngredient.value = '';
};

const OPEN_RECIPE_KEY = 'mk_open_recipe_id';

onMounted(async () => {
  store.loadTransferred();
  store.setupEventListener();

  if (store.recipes.length === 0) {
    await store.search();
  }

  const toOpenId = localStorage.getItem(OPEN_RECIPE_KEY);
  if (toOpenId) {
    localStorage.removeItem(OPEN_RECIPE_KEY);
    const recipe = store.recipes.find((r) => String(r.id) === String(toOpenId));
    if (recipe) {
      selectedRecipe.value = recipe;
    }
  }
});

const difficultyLabels: Record<string, string> = {
  easy: 'Легко', medium: 'Средне', hard: 'Сложно',
};

const difficultyColors: Record<string, string> = {
  easy: 'var(--mk-mint-soft)',
  medium: 'var(--mk-blue-soft)',
  hard: '#FFE5E0',
};

// Номера страниц: при большом количестве показываем окно из 7 кнопок.
const pageNumbers = computed(() => {
  const totalPages = store.pageCount;
  const current = store.page;
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const start = Math.max(1, Math.min(current - 3, totalPages - 6));
  return Array.from({ length: 7 }, (_, i) => start + i);
});

const navButtonStyle = (disabled: boolean) => ({
  padding: '10px 16px',
  borderRadius: '10px',
  border: '1px solid var(--mk-border)',
  background: 'white',
  color: 'var(--mk-coffee)',
  fontSize: '14px',
  fontWeight: 600,
  cursor: disabled ? 'not-allowed' : 'pointer',
  opacity: disabled ? 0.5 : 1,
});

const pageButtonStyle = (active: boolean) => ({
  minWidth: '40px',
  padding: '10px 12px',
  borderRadius: '10px',
  border: '1px solid ' + (active ? 'var(--mk-coffee)' : 'var(--mk-border)'),
  background: active ? 'var(--mk-mint)' : 'white',
  color: 'var(--mk-coffee)',
  fontSize: '14px',
  fontWeight: active ? 700 : 600,
  cursor: active ? 'default' : 'pointer',
});
</script>

<template>
  <div class="mk-page" style="display: flex; flex-direction: column; gap: 20px;">
    <div class="mk-page-header">
      <div>
        <h1 style="font-size: 32px; font-weight: 700; color: var(--mk-coffee);">Рецепты</h1>
        <p style="font-size: 14px; color: var(--mk-muted); margin-top: 4px;">
          Собери рецепт из своих ингредиентов
        </p>
      </div>

      <div class="mk-actions">
        <button
          type="button"
          @click="openSubmitModal"
          style="padding: 13px 20px; border: none; border-radius: 14px; background: var(--mk-mint); color: var(--mk-coffee); font-size: 15px; font-weight: 700; cursor: pointer; box-shadow: 0 6px 16px rgba(108,200,174,0.3);"
        >
          ✍️ Предложить свой рецепт
        </button>
      </div>
    </div>

    <div style="background: white; border-radius: 20px; padding: 24px; border: 1px solid var(--mk-border); display: flex; flex-direction: column; gap: 14px;">
      <div style="display: flex; justify-content: space-between; align-items: center;">
        <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">Мои ингредиенты</div>
        <div style="font-size: 13px; color: var(--mk-muted);">{{ store.ingredients.length }} выбрано</div>
      </div>

      <div style="display: flex; flex-wrap: wrap; gap: 10px;">
        <div
          v-for="ing in store.ingredients"
          :key="ing"
          style="display: flex; gap: 10px; align-items: center; padding: 10px 16px; border-radius: 999px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-weight: 600; font-size: 14px;"
        >
          <span>{{ ing }}</span>
          <span style="cursor: pointer; color: var(--mk-coffee-light);" @click="store.removeIngredient(ing)">✕</span>
        </div>
      </div>

      <div style="display: flex; gap: 8px;">
        <input
          v-model="newIngredient"
          @keyup.enter="handleAdd"
          placeholder="Новый ингредиент..."
          style="flex: 1; height: 42px; padding: 0 14px; border: 1px solid var(--mk-border); border-radius: 10px; font-size: 14px; color: var(--mk-coffee);"
        />
        <button
          @click="handleAdd"
          style="padding: 0 18px; background: white; border: 1px solid var(--mk-coffee); color: var(--mk-coffee); border-radius: 10px; font-weight: 600; cursor: pointer;"
        >
          + Добавить
        </button>
      </div>

      <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 12px; border-top: 1px solid var(--mk-border);">
        <span style="font-size: 13px; color: var(--mk-muted);">Режим фильтра:</span>
        <button
          @click="store.filterMode = 'any'"
          :style="{
            padding: '8px 14px', borderRadius: '10px', fontSize: '13px', fontWeight: 600, cursor: 'pointer',
            border: '1px solid ' + (store.filterMode === 'any' ? 'var(--mk-coffee)' : 'var(--mk-border)'),
            background: store.filterMode === 'any' ? 'var(--mk-mint)' : 'white',
            color: 'var(--mk-coffee)',
          }"
        >
          Хотя бы 1 совпадает
        </button>
        <button
          @click="store.filterMode = 'all'"
          :style="{
            padding: '8px 14px', borderRadius: '10px', fontSize: '13px', fontWeight: 600, cursor: 'pointer',
            border: '1px solid ' + (store.filterMode === 'all' ? 'var(--mk-coffee)' : 'var(--mk-border)'),
            background: store.filterMode === 'all' ? 'var(--mk-mint)' : 'white',
            color: 'var(--mk-coffee)',
          }"
        >
          Все совпадают
        </button>
      </div>
    </div>

    <div style="display: flex; justify-content: center;">
      <button
        @click="store.search"
        :disabled="store.loading"
        style="padding: 16px 32px; background: var(--mk-coffee); color: white; border: none; border-radius: 16px; font-size: 16px; font-weight: 600; cursor: pointer; display: flex; gap: 10px; align-items: center;"
      >
        🍳 {{ store.loading ? 'Ищем...' : 'Получить рецепты' }}
      </button>
    </div>

    <div style="display: flex; flex-direction: column; gap: 12px;">
      <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
        <div style="font-size: 18px; font-weight: 700; color: var(--mk-coffee);">
          Найденные рецепты
          <span style="font-size: 14px; font-weight: 400; color: var(--mk-muted); margin-left: 10px;">
            {{ store.filteredRecipes.length }} на странице<span v-if="store.totalExact"> · всего {{ store.total }}</span>
          </span>
        </div>

        <select
          v-model="store.sortMode"
          style="padding: 10px 16px; border-radius: 12px; border: 1px solid var(--mk-border); background: white; color: var(--mk-coffee); font-size: 14px; cursor: pointer;"
        >
          <option value="default">Сортировка: по умолчанию</option>
          <option value="difficulty-asc">Сложность: Легко → Сложно</option>
          <option value="difficulty-desc">Сложность: Сложно → Легко</option>
        </select>
      </div>

      <div
        v-for="r in store.filteredRecipes"
        :key="r.id"
        @click="selectedRecipe = r"
        class="mk-recipe-row"
        style="background: white; border: 1px solid var(--mk-border); border-radius: 20px; padding: 20px 24px; cursor: pointer;"
      >
        <div style="flex: 1; min-width: 0;">
          <div style="font-size: 20px; font-weight: 700; color: var(--mk-coffee); margin-bottom: 6px;">
            🍳 {{ r.title }}
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap;">
            <span
              :style="{
                padding: '4px 10px', borderRadius: '999px', fontSize: '12px', fontWeight: 600,
                background: difficultyColors[r.difficulty] || 'var(--mk-mint-soft)',
                color: 'var(--mk-coffee)',
              }"
            >
              🔥 {{ difficultyLabels[r.difficulty] || r.difficulty }}
            </span>
            <span style="padding: 4px 10px; border-radius: 999px; font-size: 12px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-weight: 600;">
              ⏱ {{ r.cookTime }} мин
            </span>
          </div>
        </div>
        <div style="font-size: 14px; color: var(--mk-coffee-light);">›</div>
      </div>

      <div v-if="store.filteredRecipes.length === 0 && !store.loading" style="color: var(--mk-muted); padding: 20px;">
        {{ store.recipes.length === 0
          ? 'Нажми «Получить рецепты», чтобы увидеть подборку.'
          : 'По выбранным ингредиентам ничего не найдено. Попробуй другой режим фильтра.' }}
      </div>

      <!-- Пагинация -->
      <div
        v-if="store.page > 1 || store.hasNextPage"
        style="display: flex; justify-content: center; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 8px;"
      >
        <button
          type="button"
          :disabled="!store.hasPrevPage || store.loading"
          @click="store.prevPage()"
          :style="navButtonStyle(!store.hasPrevPage || store.loading)"
        >
          ‹ Назад
        </button>

        <!-- Если X-Total-Count доступен — кнопки страниц, иначе «Показать ещё» -->
        <template v-if="store.totalExact">
          <button
            v-for="p in pageNumbers"
            :key="p"
            type="button"
            :disabled="p === store.page || store.loading"
            @click="store.goToPage(p)"
            :style="pageButtonStyle(p === store.page)"
          >
            {{ p }}
          </button>

          <button
            type="button"
            :disabled="!store.hasNextPage || store.loading"
            @click="store.nextPage()"
            :style="navButtonStyle(!store.hasNextPage || store.loading)"
          >
            Вперёд ›
          </button>
        </template>

        <button
          v-else
          type="button"
          :disabled="!store.hasNextPage || store.loading"
          @click="store.nextPage()"
          :style="navButtonStyle(!store.hasNextPage || store.loading)"
        >
          Показать ещё
        </button>
      </div>

      <div
        v-if="store.page > 1 || store.hasNextPage"
        style="text-align: center; font-size: 13px; color: var(--mk-muted);"
      >
        Страница {{ store.page }}<span v-if="store.totalExact"> из {{ store.pageCount }}</span>
      </div>
    </div>

    <RecipeDetailModal
      v-if="selectedRecipe"
      :recipe="selectedRecipe"
      @close="selectedRecipe = null"
    />
    <!-- Модалка «Предложить свой рецепт» + статус своих заявок -->
    <div
      v-if="showSubmitModal"
      class="mk-modal-overlay"
      style="position: fixed; inset: 0; background: rgba(80,55,53,0.4); display: flex; align-items: center; justify-content: center; z-index: 1000;"
      @click.self="closeSubmitModal"
    >
      <div class="mk-modal mk-modal--wide" style="max-height: 92vh; overflow-y: auto; background: white; border-radius: 24px; box-shadow: 0 24px 60px rgba(105,77,75,0.22);">
        <div class="mk-modal-header" style="background: var(--mk-coffee); color: white; display: flex; justify-content: space-between; align-items: center; gap: 12px;">
          <div style="font-size: 20px; font-weight: 700;">✍️ Предложить свой рецепт</div>
          <button
            @click="closeSubmitModal"
            style="width: 36px; height: 36px; border-radius: 18px; border: none; background: var(--mk-mint); color: var(--mk-coffee); font-weight: 700; cursor: pointer;"
          >
            ✕
          </button>
        </div>

        <div class="mk-modal-body" style="display: flex; flex-direction: column; gap: 16px;">
          <!-- Форма -->
          <div style="display: flex; flex-direction: column; gap: 12px;">
            <div>
              <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Название</label>
              <input
                v-model="submitForm.title"
                placeholder="Например: Домашние сырники"
                style="width: 100%; height: 44px; margin-top: 6px; padding: 0 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px; box-sizing: border-box;"
              />
            </div>

            <div>
              <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Описание</label>
              <textarea
                v-model="submitForm.description"
                rows="2"
                placeholder="Краткое описание блюда"
                style="width: 100%; margin-top: 6px; padding: 10px 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px; resize: vertical; box-sizing: border-box;"
              ></textarea>
            </div>

            <div>
              <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Ингредиенты (по одному в строке)</label>
              <textarea
                v-model="submitForm.ingredientsText"
                rows="3"
                placeholder="Творог — 200 г&#10;Яйцо — 1 шт&#10;Мука — 2 ст. л."
                style="width: 100%; margin-top: 6px; padding: 10px 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px; resize: vertical; box-sizing: border-box;"
              ></textarea>
            </div>

            <div>
              <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Шаги приготовления (по одному в строке)</label>
              <textarea
                v-model="submitForm.instructionsText"
                rows="3"
                placeholder="Смешать ингредиенты&#10;Обжарить до золотистой корочки"
                style="width: 100%; margin-top: 6px; padding: 10px 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px; resize: vertical; box-sizing: border-box;"
              ></textarea>
            </div>

            <div>
              <label style="font-size: 13px; font-weight: 600; color: var(--mk-coffee);">Ссылка на видео (необязательно)</label>
              <input
                v-model="submitForm.videoUrl"
                type="url"
                placeholder="https://youtube.com/watch?v=..."
                style="width: 100%; height: 44px; margin-top: 6px; padding: 0 14px; border: 1px solid var(--mk-border); border-radius: 12px; background: var(--mk-bg-blue); color: var(--mk-coffee); font-size: 14px; box-sizing: border-box;"
              />
            </div>
            <div v-if="submitSuccess" style="padding: 10px 14px; border-radius: 10px; background: var(--mk-mint-soft); color: var(--mk-coffee); font-size: 13px;">✅ {{ submitSuccess }}</div>
            <div v-if="submitError" style="padding: 10px 14px; border-radius: 10px; background: #FFE5E0; color: #8B3A2E; font-size: 13px;">⚠️ {{ submitError }}</div>

            <div style="display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap;">
              <button
                type="button"
                @click="closeSubmitModal"
                style="padding: 12px 24px; border-radius: 12px; border: 1px solid var(--mk-border); background: white; color: var(--mk-coffee); font-size: 15px; cursor: pointer;"
              >
                Закрыть
              </button>
              <button
                type="button"
                @click="submitRecipe"
                :disabled="submitting || !submitForm.title.trim()"
                :style="{
                  padding: '12px 24px', borderRadius: 12, border: 'none',
                  background: 'var(--mk-mint)', color: 'var(--mk-coffee)', fontSize: 15, fontWeight: 700,
                  cursor: submitting || !submitForm.title.trim() ? 'not-allowed' : 'pointer',
                  opacity: submitting || !submitForm.title.trim() ? 0.6 : 1,
                }"
              >
                {{ submitting ? 'Отправляем…' : 'Отправить на проверку' }}
              </button>
            </div>
          </div>

          <!-- Мои заявки и их статусы -->
          <div style="border-top: 1px solid var(--mk-border); padding-top: 16px; display: flex; flex-direction: column; gap: 10px;">
            <div style="font-size: 13px; font-weight: 700; color: var(--mk-coffee-light); letter-spacing: 1px;">
              МОИ ЗАЯВКИ
            </div>

            <div v-if="mySubmissionsLoading" style="font-size: 13px; color: var(--mk-muted);">Загрузка…</div>
            <div v-else-if="mySubmissions.length === 0" style="font-size: 13px; color: var(--mk-muted);">
              Вы ещё не отправляли рецепты.
            </div>
            <div v-else style="display: flex; flex-direction: column; gap: 8px;">
              <div
                v-for="s in mySubmissions"
                :key="s.id"
                style="padding: 12px 14px; border-radius: 12px; border: 1px solid var(--mk-border); background: var(--mk-bg-blue); display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap;"
              >
                <div style="min-width: 0;">
                  <div style="font-size: 14px; font-weight: 600; color: var(--mk-coffee); word-break: break-word;">{{ s.title }}</div>
                  <div style="font-size: 12px; color: var(--mk-muted); margin-top: 2px;">{{ formatDate(s.createdAt) }}</div>
                  <div v-if="s.adminComment" style="font-size: 12px; color: #8B3A2E; margin-top: 6px;">
                    Комментарий: {{ s.adminComment }}
                  </div>
                </div>
                <span
                  :style="{
                    padding: '4px 12px', borderRadius: '999px', fontSize: '12px', fontWeight: 700, whiteSpace: 'nowrap',
                    background: (statusColors[s.status] || statusColors.pending).bg,
                    color: (statusColors[s.status] || statusColors.pending).color,
                  }"
                >
                  {{ statusLabels[s.status] || s.status }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

  </div>
</template>
