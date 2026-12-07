/**
 * ============================================================
 * TYPES — MintKitchen API
 * ============================================================
 * 
 * ДЛЯ БЭКЕНДЕРА: 
 * Это контракт между фронтендом и бэкендом.
 * Все ответы API должны соответствовать этим типам.
 * Если тип не совпадает — фронт сломается.
 */

// ---------- Пользователь ----------
export interface User {
  id: string;
  email: string;
  name: string;
  avatarUrl?: string;
  role?: 'user' | 'admin';  // роль на бэкенде (JWT claim role)
  createdAt: string; // ISO 8601: '2025-03-15T10:00:00Z'
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput {
  name: string;
  email: string;
  password: string;
}

export interface AuthResponse {
  user: User;
  token: string; // JWT
}

// ---------- Продукт ----------
export interface Product {
  id: string;
  name: string;
  expiresAt: string; // ISO 8601: '2025-05-12'
  createdAt: string;
  userId: string;    // владелец продукта
  ingredientId?: string;   // привязка к справочнику (если продукт распознан)
  quantity?: number | string;
  unit?: string;
  warning?: string | null; // предупреждение бэкенда (например, продукт вне справочника)
}

export interface ProductInput {
  name: string;
  expiresAt: string;
  // Подтверждение добавления продукта, которого нет в справочнике.
  force?: boolean;
}

// ---------- Справочник ингредиентов ----------
// Контракт бэкенда:
//   GET /ingredients?search=мол → [{ id, name_normalized, category, synonyms: [...] }]
export interface IngredientCatalogItem {
  id: string;
  name: string;
  category?: string | null;
  synonyms: string[];
}

// ---------- Рецепт (письменный) ----------
export interface RecipeIngredient {
  name: string;
  amount: string;    // '100 мл', '3 шт'
}

export interface Recipe {
  id: string;
  title: string;
  description: string;
  photoUrl?: string;
  cookTime: number;         // минуты
  servings: number;
  difficulty: 'easy' | 'medium' | 'hard';
  ingredients: RecipeIngredient[];
  steps: string[];
  videoUrl?: string;        // ссылка на видео-рецепт (YouTube)
  createdAt: string;
}

// ---------- Видео-рецепт ----------
export interface VideoRecipe {
  id: string;
  title: string;
  categoryId: string;
  categoryName: string;     // название категории (GET /video-recipes → category)
  videoUrl: string;         // ссылка на видео (YouTube / RuTube / VK / прямая)
  duration?: string;        // бэкенд пока не отдаёт длительность
  thumbnailUrl?: string;    // бэкенд пока не отдаёт превью
  createdAt?: string;
}

export interface VideoRecipeInput {
  title: string;
  categoryId: string;
  videoUrl: string;
}

// ---------- Категория ----------
export interface Category {
  id: string;
  name: string;             // 'Супы', 'Макароны'
  icon?: string;            // emoji
}

export interface CategoryInput {
  name: string;
  icon?: string;
}

// ---------- Внешний рецепт (RecipeAPI.io, английский) ----------
// Контракт бэкенда:
//   GET /recipes/external?q&page&per_page&cuisine&meal_type → ExternalRecipe[]
//   GET /recipes/external/{recipe_id}                      → ExternalRecipe
//   GET /recipes/external/random?limit=5                   → ExternalRecipe[]
export interface ExternalRecipeIngredient {
  name: string;              // 'chicken breast'
  amount: string;            // '1 cup'
  raw: string;               // '1 cup chicken breast' — как отдаёт бэкенд
}

export interface ExternalRecipe {
  id: string;
  title: string;
  description: string;
  source: string;            // 'RecipeAPI.io'
  is_external: boolean;
  source_url: string;
  instructions: string[];    // шаги приготовления
  ingredients: ExternalRecipeIngredient[];
}

// ---------- Общие ответы ----------
export interface ApiError {
  message: string;
  code?: string;
  statusCode: number;
}