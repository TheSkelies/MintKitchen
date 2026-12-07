import axios from 'axios';

// Базовый адрес FastAPI-бэкенда (CORS настроен на localhost:5000–5005).
export const BASE_URL = 'http://localhost:8000';

export const client = axios.create({
  baseURL: BASE_URL,
  // 25 секунд: внешние рецепты переводятся на русский через Google Translate,
  // и загрузка 10 карточек может занимать заметно больше 8 секунд.
  timeout: 25000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Автоматически добавляем JWT-токен в каждый запрос
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('mk_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// ============================================================
// ОШИБКИ API
// ============================================================
// Раньше здесь был fallback-интерцептор, который на любую сетевую
// ошибку возвращал пустые массивы и фейковые объекты. Из-за него
// реальные ошибки бэкенда (включая 401/403 на /auth/*) скрывались,
// а UI показывал несуществующие данные.
//
// Теперь ошибки пробрасываются в вызывающий код как есть:
//   - сеть недоступна  → error.code === 'ERR_NETWORK'
//   - 4xx/5xx          → error.response.status / error.response.data
// ============================================================