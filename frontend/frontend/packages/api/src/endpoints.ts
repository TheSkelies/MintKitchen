/**
 * ============================================================
 * ENDPOINTS — все запросы к API в одном месте
 * ============================================================
 * 
 * Адаптировано под реальный бэкенд (FastAPI, порт 8000).
 */

import { client } from './client';
import type {
  User,
  LoginInput,
  RegisterInput,
  AuthResponse,
  Product,
  ProductInput,
  Recipe,
  VideoRecipe,
  VideoRecipeInput,
  Category,
  CategoryInput,
  ExternalRecipe,
  ExternalRecipeIngredient,
  IngredientCatalogItem,
  ShoppingItem,
  ShoppingItemInput,
  MoveBoughtToFridgeResult,
  RecipeSubmission,
  RecipeSubmissionInput,
  RecipeSubmissionModeration,
  SubmissionStatus,
} from './types';

// ============================================================
// AUTH
// ============================================================
export const authApi = {
  login: (data: LoginInput) =>
    client.post<any>('/auth/login', {
      username: data.email,
      password: data.password,
    }).then(r => {
      const token = r.data.access_token;
      localStorage.setItem('mk_token', token);
      const user: User = {
        id: String(r.data.user_id),
        email: r.data.username || '',
        name: r.data.username || '',
        role: r.data.role === 'admin' ? 'admin' : 'user',
        createdAt: new Date().toISOString(),
      };
      localStorage.setItem('mk_user', JSON.stringify(user));
      return { user, token } as AuthResponse;
    }),

  register: (data: RegisterInput) =>
    client.post<any>('/auth/register', {
      username: data.email,
      password: data.password,
      role: 'user',
    }).then(async (r) => {
      const loginResp = await client.post<any>('/auth/login', {
        username: data.email,
        password: data.password,
      });
      const token = loginResp.data.access_token;
      localStorage.setItem('mk_token', token);
      const user: User = {
        id: String(r.data.id),
        email: r.data.username || '',
        name: data.name || r.data.username || '',
        role: r.data.role === 'admin' ? 'admin' : 'user',
        createdAt: r.data.created_at || new Date().toISOString(),
      };
      localStorage.setItem('mk_user', JSON.stringify(user));
      return { user, token } as AuthResponse;
    }),

  me: () =>
    client.get<any>('/auth/me').then(r => {
      const user: User = {
        id: String(r.data.id),
        email: r.data.email || r.data.username || '',
        name: r.data.display_name || r.data.username || '',
        role: r.data.role === 'admin' ? 'admin' : 'user',
        createdAt: r.data.created_at || new Date().toISOString(),
      };
      localStorage.setItem('mk_user', JSON.stringify(user));
      return user;
    }),

  updateMe: (data: { name?: string; email?: string; password?: string }) =>
    client.patch<any>('/auth/me', {
      display_name: data.name,
      email: data.email,
      password: data.password,
    }).then(r => {
      const user: User = {
        id: String(r.data.id),
        email: r.data.email || '',
        name: r.data.display_name || r.data.username || '',
        role: r.data.role === 'admin' ? 'admin' : 'user',
        createdAt: r.data.created_at || new Date().toISOString(),
      };
      localStorage.setItem('mk_user', JSON.stringify(user));
      return user;
    }),

  logout: () => {
    localStorage.removeItem('mk_token');
    localStorage.removeItem('mk_user');
    return Promise.resolve();
  },
};

// ============================================================
// PRODUCTS
// ============================================================

/**
 * Приводит ответ бэкенда к Product.
 *
 * `warning` приходит, если продукт сохранён без привязки к справочнику
 * (добавление с `force: true`) — карточка показывает по нему бейдж.
 */
const mapProduct = (p: any): Product => ({
  id: String(p.id),
  name: p.product_name,
  expiresAt: p.expires_at,
  createdAt: p.created_at || new Date().toISOString(),
  userId: String(p.user_id),
  ingredientId: p.ingredient_id != null ? String(p.ingredient_id) : undefined,
  quantity: p.quantity ?? undefined,
  unit: p.unit ?? undefined,
  warning: p.warning ?? undefined,
});

export const productsApi = {
  getAll: () =>
    client.get<any[]>('/users/me/products').then(r => r.data.map(mapProduct)),

  getSorted: (by: 'expiresAt' | 'name') =>
    productsApi.getAll().then(products => {
      const sorted = [...products];
      if (by === 'expiresAt') {
        sorted.sort((a, b) => a.expiresAt.localeCompare(b.expiresAt));
      } else {
        sorted.sort((a, b) => a.name.localeCompare(b.name));
      }
      return sorted;
    }),

  // `force: true` — пользователь подтвердил добавление продукта,
  // которого нет в справочнике (бэкенд вернёт warning).
  create: (data: ProductInput) =>
    client.post<any>('/users/me/products', {
      product_name: data.name,
      expires_at: data.expiresAt,
      quantity: null,
      unit: null,
      force: Boolean(data.force),
    }).then(r => mapProduct(r.data)),

  update: (id: string, data: ProductInput) =>
    client.patch<any>(`/users/me/products/${id}`, {
      product_name: data.name,
      expires_at: data.expiresAt,
    }).then(r => mapProduct(r.data)),

  remove: (id: string) =>
    client.delete(`/users/me/products/${id}`).then(r => r.data),
};

// ============================================================
// INGREDIENTS — справочник разрешённых продуктов
// ============================================================
// Контракт бэкенда:
//   GET /ingredients?search=мол&limit=8
//     → [{ id, name_normalized, category, synonyms: [{ synonym } | "строка"] }]
//
// Используется для автокомплита и проверки написания продукта
// в холодильнике. Если эндпоинт недоступен, возвращаем пустой список:
// окончательную проверку всё равно делает POST /users/me/products (400).

const mapIngredient = (item: any): IngredientCatalogItem => ({
  id: String(item?.id ?? ''),
  name: item?.name_normalized ?? item?.name ?? '',
  category: item?.category ?? null,
  synonyms: Array.isArray(item?.synonyms)
    ? item.synonyms
        .map((syn: any) => (typeof syn === 'string' ? syn : syn?.synonym ?? ''))
        .map((syn: string) => syn.trim())
        .filter(Boolean)
    : [],
});

export const ingredientsApi = {
  search: (query: string, limit = 8): Promise<IngredientCatalogItem[]> => {
    const search = query.trim();
    if (!search) return Promise.resolve([]);

    return client
      .get<any>('/ingredients', { params: { search, limit } })
      .then(r => {
        const data = r.data;
        // Бэкенд может вернуть «голый» массив или конверт с items/results/data.
        const list = Array.isArray(data)
          ? data
          : data?.items ?? data?.results ?? data?.data ?? [];
        return Array.isArray(list)
          ? list.map(mapIngredient).filter(item => item.name)
          : [];
      })
      .catch(e => {
        // 404 — справочник ещё не подключён на бэкенде: молча показываем
        // без подсказок, окончательную проверку делает POST /users/me/products.
        const status = (e as { response?: { status?: number } })?.response?.status;
        if (status !== 404) {
          console.warn('Не удалось получить подсказки из справочника', e);
        }
        return [];
      });
  },
};

// ============================================================
// RECIPES
// ============================================================
// Контракт бэкенда:
//   GET  /recipes?q&limit&offset                  → RecipeRead[]
//   GET  /recipes/suggestions?ingredients&limit&offset → RecipeSuggestionItem[]
//   POST /recipes/suggestions { ingredients, limit, offset } → RecipeSuggestionItem[]
//
// Общее количество рецептов до пагинации приходит в заголовке
// `X-Total-Count` — по нему считается число страниц на фронтенде.

export interface RecipeSearchParams {
  limit?: number;
  offset?: number;
}

export interface RecipeListParams extends RecipeSearchParams {
  q?: string;
}

export interface RecipeSearchResult {
  items: Recipe[];
  // Точное значение из X-Total-Count; иначе — нижняя оценка по загруженному срезу.
  total: number;
  limit: number;
  offset: number;
  hasMore: boolean;
  totalExact: boolean;
}

const mapRecipe = (r: any): Recipe => ({
  id: r.id,
  title: r.title,
  description: r.description || '',
  photoUrl: r.image_url || undefined,
  cookTime: r.cook_time_min || r.prep_time_min || 0,
  servings: r.servings || 1,
  difficulty: 'easy' as const,
  ingredients: (r.ingredients || []).map((ing: any) => ({
    name: ing.name_normalized || '',
    amount: `${ing.amount} ${ing.unit || ''}`.trim(),
  })),
  steps: (r.steps || []).map((s: any) => s.instruction),
  videoUrl: r.video_url || undefined,
  createdAt: new Date().toISOString(),
});

/** Читает `X-Total-Count` из заголовков ответа (axios приводи keys к нижнему регистру). */
const readTotalCount = (headers: unknown): number | null => {
  const bag = headers as
    | { get?: (name: string) => unknown; [key: string]: unknown }
    | undefined;
  const raw =
    (typeof bag?.get === 'function' ? bag.get('x-total-count') : undefined) ??
    bag?.['x-total-count'] ??
    bag?.['X-Total-Count'];

  if (raw === undefined || raw === null || raw === '') return null;
  const total = Number(raw);
  return Number.isFinite(total) ? total : null;
};

/**
 * Собирает результат пагинации из ответа бэкенда.
 *
 * Запрос всегда делается с `limit + 1`, чтобы даже без доступного
 * `X-Total-Count` (например, если CORS не отдаёт заголовок браузеру)
 * понять, есть ли следующая страница. Лишний элемент в выдачу не попадает.
 */
const toRecipeSearchResult = (
  rawItems: any[],
  headers: unknown,
  mapItem: (raw: any) => Recipe,
  limit: number,
  offset: number
): RecipeSearchResult => {
  const raw = Array.isArray(rawItems) ? rawItems : [];
  const totalHeader = readTotalCount(headers);

  if (totalHeader !== null) {
    const items = raw.slice(0, limit).map(mapItem);
    return {
      items,
      total: totalHeader,
      limit,
      offset,
      hasMore: offset + items.length < totalHeader,
      totalExact: true,
    };
  }

  const hasMore = raw.length > limit;
  const items = raw.slice(0, limit).map(mapItem);
  return {
    items,
    total: offset + items.length,
    limit,
    offset,
    hasMore,
    totalExact: false,
  };
};

const SUGGESTIONS_MAX_LIMIT = 100;
const RECIPES_MAX_LIMIT = 200;

/** Запрашиваем на 1 элемент больше страницы, но не выходим за лимит бэкенда. */
const lookaheadLimit = (limit: number, max: number) => Math.min(limit + 1, max);

export const recipesApi = {
  /**
   * Поиск локальных рецептов с пагинацией.
   *
   * Отправляем ингредиенты на бэкенд для фильтрации с лемматизацией,
   * `limit`/`offset` задают срез, `X-Total-Count` — общее количество.
   * Запрашиваем на один элемент больше: если заголовок недоступен
   * (например, CORS его не отдаёт браузеру), лишний элемент показывает,
   * что есть следующая страница.
   */
  search: async (
    ingredients: string[],
    params: RecipeSearchParams = {}
  ): Promise<RecipeSearchResult> => {
    const limit = params.limit && params.limit > 0 ? params.limit : 12;
    const offset = params.offset && params.offset > 0 ? params.offset : 0;

    try {
      const ingredientsParam = ingredients.map(i => i.trim()).filter(Boolean).join(',');

      const resp = await client.get<any[]>('/recipes/suggestions', {
        params: {
          prioritize_expiring: false,
          limit: lookaheadLimit(limit, SUGGESTIONS_MAX_LIMIT),
          offset,
          ...(ingredientsParam ? { ingredients: ingredientsParam } : {}),
        },
      });

      return toRecipeSearchResult(
        resp.data,
        resp.headers,
        (item: any) => mapRecipe(item.recipe),
        limit,
        offset
      );
    } catch (e) {
      console.warn('Не удалось получить рецепты', e);
      return { items: [], total: 0, limit, offset, hasMore: false, totalExact: false };
    }
  },

  /**
   * Полный список локальных рецептов (`GET /recipes`) с пагинацией
   * и необязательным поиском по названию `q`.
   */
  list: async (params: RecipeListParams = {}): Promise<RecipeSearchResult> => {
    const limit = params.limit && params.limit > 0 ? params.limit : 20;
    const offset = params.offset && params.offset > 0 ? params.offset : 0;

    try {
      const resp = await client.get<any[]>('/recipes', {
        params: {
          limit: lookaheadLimit(limit, RECIPES_MAX_LIMIT),
          offset,
          ...(params.q?.trim() ? { q: params.q.trim() } : {}),
        },
      });

      return toRecipeSearchResult(resp.data, resp.headers, mapRecipe, limit, offset);
    } catch (e) {
      console.warn('Не удалось получить список рецептов', e);
      return { items: [], total: 0, limit, offset, hasMore: false, totalExact: false };
    }
  },

  getById: (id: string) =>
    client.get<any>(`/recipes/${id}`).then(r => r.data),

  importFile: (file: File, onConflict: 'overwrite' | 'skip' = 'skip') => {
    const formData = new FormData();
    formData.append('file', file);
    return client.post<any>(
      `/recipes/import?on_conflict=${onConflict}`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } }
    ).then(r => r.data);
  },

  create: (data: any) =>
    client.post<any>('/recipes', data).then(r => r.data),
};

// ============================================================
// EXTERNAL RECIPES — внешние рецепты (RecipeAPI.io, английский)
// ============================================================
// Контракт бэкенда:
//   GET /recipes/external?q&page&per_page&cuisine&meal_type&randomize → ExternalRecipe[]
//   GET /recipes/external/{recipe_id}                                 → ExternalRecipe
//   GET /recipes/external/random?limit=5                              → ExternalRecipe[]
// `randomize=true` (по умолчанию на бэкенде) — свежая случайная подборка по фильтрам.

export interface ExternalRecipeSearchParams {
  q?: string;
  page?: number;
  per_page?: number;
  cuisine?: string;
  meal_type?: string;
  randomize?: boolean;
}

const mapExternalIngredient = (ing: any): ExternalRecipeIngredient => ({
  name: ing?.name ?? '',
  amount: ing?.amount ?? '',
  // Если бэкенд не отдал raw — собираем строку сами.
  raw: ing?.raw || [ing?.amount, ing?.name].filter(Boolean).join(' '),
});

export const mapExternalRecipe = (r: any): ExternalRecipe => ({
  id: String(r?.id ?? ''),
  title: r?.title ?? '',
  description: r?.description ?? '',
  source: r?.source ?? '',
  is_external: Boolean(r?.is_external),
  source_url: r?.source_url ?? '',
  instructions: Array.isArray(r?.instructions) ? r.instructions.map((s: any) => String(s)) : [],
  ingredients: Array.isArray(r?.ingredients) ? r.ingredients.map(mapExternalIngredient) : [],
});

// Бэкенд может вернуть как «голый» массив, так и конверт
// { items | results | recipes | data: [...] } — поддерживаем оба варианта.
const mapExternalList = (data: any): ExternalRecipe[] => {
  const list = Array.isArray(data)
    ? data
    : data?.items ?? data?.results ?? data?.recipes ?? data?.data ?? [];
  return Array.isArray(list) ? list.map(mapExternalRecipe) : [];
};

export const externalRecipesApi = {
  search: (params: ExternalRecipeSearchParams = {}) =>
    client
      .get<any>('/recipes/external', {
        params: {
          ...(params.q?.trim() ? { q: params.q.trim() } : {}),
          ...(params.page ? { page: params.page } : {}),
          ...(params.per_page ? { per_page: params.per_page } : {}),
          ...(params.cuisine ? { cuisine: params.cuisine } : {}),
          ...(params.meal_type ? { meal_type: params.meal_type } : {}),
          ...(params.randomize !== undefined ? { randomize: params.randomize } : {}),
        },
      })
      .then(r => mapExternalList(r.data)),

  getById: (recipeId: string) =>
    client
      .get<any>(`/recipes/external/${encodeURIComponent(recipeId)}`)
      .then(r => mapExternalRecipe(r.data)),

  getRandom: (limit = 5) =>
    client
      .get<any>('/recipes/external/random', { params: { limit } })
      .then(r => mapExternalList(r.data)),
};

// ============================================================
// FAVORITES — Избранные рецепты
// ============================================================
export const favoritesApi = {
  getAll: () =>
    client.get<any[]>('/users/me/favorites').then(r =>
      r.data.map((item: any) => mapRecipe(item.recipe))
    ),

  add: (recipeId: string) =>
    client.post(`/users/me/favorites/${recipeId}`).then(r => r.data),

  remove: (recipeId: string) =>
    client.delete(`/users/me/favorites/${recipeId}`).then(r => r.data),
};

// ============================================================
// VIDEO RECIPES / VIDEO CATEGORIES
// ============================================================
// Контракт бэкенда (FastAPI):
//   GET    /video-categories              → [{ id, category }]
//   POST   /video-categories              → { id, category }        (admin)
//   GET    /video-recipes?category_id&limit → [{ id, title, category_id, category, video_url }]
//   POST   /video-recipes                 → то же                   (admin)
//   PATCH  /video-recipes/{id}            → обновлённый рецепт      (admin)
//   DELETE /video-recipes/{id}            → { ok, deleted_video_recipe_id } (admin)
//   DELETE /video-categories/{id}         → { ok, deleted_video_category_id } (admin)
//
// Без category_id бэкенд отдаёт случайные `limit` рецептов (по умолчанию 5).

const mapVideoCategory = (c: any): Category => ({
  id: String(c.id),
  name: c.category,
});

const mapVideoRecipe = (v: any): VideoRecipe => ({
  id: String(v.id),
  title: v.title,
  categoryId: String(v.category_id),
  categoryName: v.category ?? '',
  videoUrl: v.video_url,
});

const toCategoryId = (categoryId: string): number => {
  const id = Number(categoryId);
  if (!Number.isInteger(id) || id <= 0) {
    throw new Error('Некорректная категория видео');
  }
  return id;
};

export interface VideoListParams {
  categoryId?: string;
  limit?: number;
}

export const videosApi = {
  getAll: (params: VideoListParams = {}) =>
    client
      .get<any[]>('/video-recipes', {
        params: {
          ...(params.categoryId ? { category_id: toCategoryId(params.categoryId) } : {}),
          limit: params.limit ?? 5,
        },
      })
      .then(r => r.data.map(mapVideoRecipe)),

  create: (data: VideoRecipeInput) =>
    client
      .post<any>('/video-recipes', {
        title: data.title.trim(),
        category_id: toCategoryId(data.categoryId),
        video_url: data.videoUrl.trim(),
      })
      .then(r => mapVideoRecipe(r.data)),

  /**
   * PATCH /video-recipes/{id} — частичное обновление видео-рецепта (admin).
   * В тело уходят только переданные поля.
   */
  updateVideo: (id: string, data: Partial<VideoRecipeInput>) => {
    const body: Record<string, unknown> = {};
    if (data.title !== undefined) body.title = data.title.trim();
    if (data.categoryId !== undefined) body.category_id = toCategoryId(data.categoryId);
    if (data.videoUrl !== undefined) body.video_url = data.videoUrl.trim();

    return client
      .patch<any>(`/video-recipes/${id}`, body)
      .then(r => mapVideoRecipe(r.data));
  },

  remove: (id: string) =>
    client.delete<any>(`/video-recipes/${id}`).then(r => r.data),
};

export const categoriesApi = {
  getAll: () =>
    client.get<any[]>('/video-categories').then(r => r.data.map(mapVideoCategory)),

  create: (data: CategoryInput) =>
    client
      .post<any>('/video-categories', { category: data.name.trim() })
      .then(r => mapVideoCategory(r.data)),

  /** DELETE /video-categories/{id} — удаляет категорию и её видео (admin). */
  deleteCategory: (id: string) =>
    client.delete<any>(`/video-categories/${id}`).then(r => r.data),
};

// ============================================================
// SMART SHOPPING LIST — умный список покупок
// ============================================================
// Контракт бэкенда (FastAPI):
//   GET    /shopping-list                        → ShoppingItemRead[]
//   POST   /shopping-list { name, amount, unit }  → ShoppingItemRead[]
//   POST   /shopping-list { items: [...] }        → ShoppingItemRead[]
//   PATCH  /shopping-list/{id} { is_bought }      → ShoppingItemRead
//   DELETE /shopping-list/{id}                    → { ok, deleted_item_id }
//   POST   /shopping-list/move-bought-to-fridge   → { ok, moved }

const mapShoppingItem = (item: any): ShoppingItem => ({
  id: String(item.id),
  userId: String(item.user_id),
  name: item.name ?? '',
  amount: item.amount != null ? Number(item.amount) : 0,
  unit: item.unit ?? 'шт',
  isBought: Boolean(item.is_bought),
  createdAt: item.created_at || new Date().toISOString(),
});

/** Тело одного товара в формате бэкенда. */
const toShoppingPayload = (data: ShoppingItemInput) => ({
  name: data.name.trim(),
  amount: data.amount ?? 1,
  unit: data.unit ?? 'шт',
});

export const shoppingApi = {
  getAll: () =>
    client.get<any[]>('/shopping-list').then(r => r.data.map(mapShoppingItem)),

  /**
   * Добавляет один товар (объект) или сразу массив товаров (`{ items: [...] }`).
   * Возвращает список созданных позиций.
   */
  add: (data: ShoppingItemInput | ShoppingItemInput[]): Promise<ShoppingItem[]> => {
    const body = Array.isArray(data)
      ? { items: data.map(toShoppingPayload) }
      : toShoppingPayload(data);

    return client.post<any>('/shopping-list', body).then(r => {
      const list = Array.isArray(r.data) ? r.data : [r.data];
      return list.map(mapShoppingItem);
    });
  },

  /** Отметить позицию купленной (или снять отметку). */
  update: (id: string, isBought: boolean) =>
    client
      .patch<any>(`/shopping-list/${id}`, { is_bought: isBought })
      .then(r => mapShoppingItem(r.data)),

  remove: (id: string) =>
    client.delete<any>(`/shopping-list/${id}`).then(r => r.data),

  /** Перенести все купленные позиции в холодильник (и удалить из списка). */
  moveBoughtToFridge: () =>
    client
      .post<MoveBoughtToFridgeResult>('/shopping-list/move-bought-to-fridge')
      .then(r => r.data),
};

// ============================================================
// RECIPE SUBMISSIONS — заявки пользователей на рецепты
// ============================================================
// Контракт бэкенда (FastAPI):
//   POST  /recipe-submissions         → RecipeSubmissionRead
//   GET   /recipe-submissions/my      → RecipeSubmissionRead[]
//   GET   /recipe-submissions?status  → RecipeSubmissionRead[]   (admin)
//   PATCH /recipe-submissions/{id}    → RecipeSubmissionRead     (admin)

const normalizeSubmissionStatus = (value: unknown): SubmissionStatus =>
  value === 'approved' || value === 'rejected' ? value : 'pending';

const mapSubmission = (s: any): RecipeSubmission => ({
  id: String(s.id),
  userId: String(s.user_id),
  title: s.title ?? '',
  description: s.description ?? null,
  ingredientsText: s.ingredients_text ?? null,
  instructionsText: s.instructions_text ?? null,
  videoUrl: s.video_url ?? null,
  status: normalizeSubmissionStatus(s.status),
  adminComment: s.admin_comment ?? null,
  createdAt: s.created_at || new Date().toISOString(),
});

export interface SubmissionListParams {
  status?: SubmissionStatus;
}

export const submissionsApi = {
  /** Отправить свой рецепт на проверку администратору. */
  create: (data: RecipeSubmissionInput) =>
    client
      .post<any>('/recipe-submissions', {
        title: data.title.trim(),
        description: data.description ?? null,
        ingredients_text: data.ingredientsText ?? null,
        instructions_text: data.instructionsText ?? null,
        video_url: data.videoUrl?.trim() ? data.videoUrl.trim() : null,
      })
      .then(r => mapSubmission(r.data)),

  /** Мои отправленные заявки со статусами. */
  getMy: () =>
    client
      .get<any[]>('/recipe-submissions/my')
      .then(r => r.data.map(mapSubmission)),

  /** Все заявки на модерацию (только admin), с необязательным фильтром по статусу. */
  getAll: (params: SubmissionListParams = {}) =>
    client
      .get<any[]>('/recipe-submissions', {
        params: params.status ? { status: params.status } : {},
      })
      .then(r => r.data.map(mapSubmission)),

  /** Одобрить или отклонить заявку (только admin). */
  moderate: (id: string, data: RecipeSubmissionModeration) =>
    client
      .patch<any>(`/recipe-submissions/${id}`, {
        status: data.status,
        admin_comment: data.adminComment ?? null,
      })
      .then(r => mapSubmission(r.data)),
};

