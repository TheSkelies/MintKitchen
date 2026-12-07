import { createApp } from 'vue';
import { createPinia } from 'pinia';
import ExternalRecipesApp from './ExternalRecipesApp.vue';

/**
 * Функция монтирования страницы «Доп. рецепты» (внешние рецепты RecipeAPI.io)
 * в произвольный DOM-элемент. Используется host'ом (React).
 */
export function mount(el: HTMLElement): () => void {
  const app = createApp(ExternalRecipesApp);
  app.use(createPinia());
  app.mount(el);
  return () => app.unmount();
}
