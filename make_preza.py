import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# --- Фирменная палитра MintKitchen ---
C_BG = RGBColor(0xF5, 0xFB, 0xF8)         # Светлый мятно-молочный фон
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)      # Белые карточки
C_MINT = RGBColor(0x8A, 0xE8, 0xC7)       # Фирменный мятный акцент
C_MINT_LIGHT = RGBColor(0xE2, 0xF8, 0xF0) # Нежно-мятная заливка плашек
C_COFFEE = RGBColor(0x59, 0x41, 0x3B)     # Основной тёмно-кофейный
C_COFFEE_DARK = RGBColor(0x43, 0x30, 0x2B)# Глубокий кофейный для титульника
C_TEXT = RGBColor(0x2E, 0x24, 0x22)       # Основной тёмный текст
C_MUTED = RGBColor(0x7A, 0x6A, 0x66)      # Вторичный серо-кофейный текст
C_BORDER = RGBColor(0xDC, 0xEB, 0xE4)     # Мягкая рамка карточек
C_CODE_BG = RGBColor(0x2B, 0x24, 0x22)    # Тёмный фон для блоков кода
C_CODE_TXT = RGBColor(0xA3, 0xF0, 0xD6)   # Мятный текст кода

FONT_MAIN = "Segoe UI"
FONT_CODE = "Consolas"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK_LAYOUT = prs.slide_layouts[6]


def set_bg(slide, color):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_rect(slide, left, top, width, height, fill_color, border_color=None, rounded=True):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(left), Inches(top), Inches(width), Inches(height))
    if rounded and hasattr(shape, "adjustments") and len(shape.adjustments) > 0:
        shape.adjustments[0] = 0.04
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if border_color:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(1.2)
    else:
        shape.line.fill.background()
    return shape


def add_text(slide, left, top, width, height, text, size=16, color=C_TEXT, bold=False,
             align=PP_ALIGN.LEFT, font_name=FONT_MAIN, valign=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return tb


def add_bullets(slide, left, top, width, height, items, size=15, color=C_TEXT, space_after=8):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.08)
    tf.margin_right = Inches(0.08)
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        if isinstance(item, tuple):
            lead, body = item
            r1 = p.add_run()
            r1.text = f"•  {lead}: "
            r1.font.name = FONT_MAIN
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.color.rgb = C_COFFEE
            r2 = p.add_run()
            r2.text = body
            r2.font.name = FONT_MAIN
            r2.font.size = Pt(size)
            r2.font.color.rgb = color
        else:
            r = p.add_run()
            r.text = f"•  {item}"
            r.font.name = FONT_MAIN
            r.font.size = Pt(size)
            r.font.color.rgb = color
    return tb


def add_header(slide, num_str, title, subtitle, speaker_role):
    set_bg(slide, C_BG)
    # Квадратный мятный бейдж с номером слайда
    badge = add_rect(slide, 0.55, 0.42, 0.68, 0.68, C_MINT, rounded=True)
    badge.adjustments[0] = 0.2
    add_text(slide, 0.55, 0.42, 0.68, 0.68, num_str, size=20, color=C_COFFEE_DARK,
             bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

    # Заголовок и подзаголовок
    add_text(slide, 1.38, 0.36, 9.6, 0.52, title, size=25, color=C_COFFEE, bold=True)
    add_text(slide, 1.38, 0.84, 9.6, 0.36, subtitle, size=14, color=C_MUTED)

    # Бейдж спикера справа вверху
    role_box = add_rect(slide, 11.15, 0.46, 1.63, 0.44, C_COFFEE, rounded=True)
    role_box.adjustments[0] = 0.3
    add_text(slide, 11.15, 0.46, 1.63, 0.44, speaker_role, size=13, color=C_MINT,
             bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

    # Футер как в v2.0
    add_text(slide, 0.55, 7.08, 6.0, 0.3, "🌿 MintKitchen · Обновление v3.0", size=11, color=C_MUTED)
    add_text(slide, 11.5, 7.08, 1.28, 0.3, f"{num_str} / 22", size=11, color=C_MUTED, align=PP_ALIGN.RIGHT)


def add_card(slide, left, top, width, height, title, body_items, accent_top=False):
    add_rect(slide, left, top, width, height, C_WHITE, border_color=C_BORDER, rounded=True)
    if accent_top:
        bar = add_rect(slide, left, top, width, 0.12, C_MINT, rounded=False)
    add_text(slide, left + 0.22, top + 0.2, width - 0.44, 0.42, title, size=18, color=C_COFFEE, bold=True)
    if isinstance(body_items, str):
        add_text(slide, left + 0.22, top + 0.68, width - 0.44, height - 0.85, body_items, size=14.5, color=C_TEXT)
    else:
        add_bullets(slide, left + 0.22, top + 0.68, width - 0.44, height - 0.85, body_items, size=14.5)


def add_code_block(slide, left, top, width, height, caption, code_str):
    add_rect(slide, left, top, width, height, C_CODE_BG, rounded=True)
    add_text(slide, left + 0.2, top + 0.12, width - 0.4, 0.32, caption, size=12, color=C_MINT, bold=True)
    add_text(slide, left + 0.2, top + 0.44, width - 0.4, height - 0.54, code_str,
             size=12.5, color=C_CODE_TXT, font_name=FONT_CODE)


def add_screenshot_box(slide, left, top, width, height, filename, caption):
    img_path = os.path.join("screenshots", filename)
    add_rect(slide, left, top, width, height, C_WHITE, border_color=C_BORDER, rounded=True)
    if os.path.exists(img_path):
        slide.shapes.add_picture(img_path, Inches(left + 0.1), Inches(top + 0.1),
                                 width=Inches(width - 0.2), height=Inches(height - 0.5))
    else:
        inner = add_rect(slide, left + 0.18, top + 0.18, width - 0.36, height - 0.62, C_MINT_LIGHT,
                         border_color=C_MINT, rounded=True)
        add_text(slide, left + 0.25, top + 0.18, width - 0.5, height - 0.62,
                 f"📸 Вставьте скриншот: screenshots/{filename}", size=15, color=C_COFFEE,
                 bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_text(slide, left + 0.15, top + height - 0.38, width - 0.3, 0.32, caption,
             size=12, color=C_MUTED, align=PP_ALIGN.CENTER)


def add_table_styled(slide, left, top, width, height, headers, rows):
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top),
                                         Inches(width), Inches(height))
    table = table_shape.table
    for c_idx, h_text in enumerate(headers):
        cell = table.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = C_COFFEE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = h_text
        r.font.name = FONT_MAIN
        r.font.size = Pt(14)
        r.font.bold = True
        r.font.color.rgb = C_WHITE

    for r_idx, row_data in enumerate(rows):
        bg_c = C_WHITE if r_idx % 2 == 0 else C_MINT_LIGHT
        for c_idx, val in enumerate(row_data):
            cell = table.cell(r_idx + 1, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg_c
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = val
            r.font.name = FONT_MAIN
            r.font.size = Pt(13.5)
            r.font.bold = (c_idx == 0)
            r.font.color.rgb = C_COFFEE if c_idx == 0 else C_TEXT


# ==============================================================================
# СЛАЙД 01 — ТИТУЛЬНЫЙ
# ==============================================================================
s1 = prs.slides.add_slide(BLANK_LAYOUT)
set_bg(s1, C_COFFEE_DARK)
add_rect(s1, 0, 0, 0.35, 7.5, C_MINT, rounded=False)

badge1 = add_rect(s1, 0.9, 0.85, 2.5, 0.48, C_MINT, rounded=True)
add_text(s1, 0.9, 0.85, 2.5, 0.48, "ОБНОВЛЕНИЕ v3.0", size=14, color=C_COFFEE_DARK,
         bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

add_text(s1, 0.9, 1.55, 11.5, 0.95, "🌿 MintKitchen · Твой кухонный помощник", size=42, color=C_WHITE, bold=True)
add_text(s1, 0.9, 2.55, 11.2, 0.75,
         "Интеграция внешнего API рецептов, полноценные видео-инструкции,\nадмин-панель и строгий каталог продуктов",
         size=20, color=C_MINT_LIGHT)

add_rect(s1, 0.9, 3.65, 11.5, 2.85, C_COFFEE, border_color=C_MINT, rounded=True)
add_text(s1, 1.2, 3.82, 5.0, 0.4, "УЧЕБНАЯ ГРУППА: ЭФБО-06-24", size=14, color=C_MINT, bold=True)
add_text(s1, 1.2, 4.22, 5.0, 0.4, "СОСТАВ КОМАНДЫ РАЗРАБОТКИ:", size=15, color=C_WHITE, bold=True)

team = [
    ("Илюхин Артём Дмитриевич", "Тимлид (архитектура, интеграция, QA)"),
    ("Серов Михаил Евгеньевич", "Аналитик (сценарии UX, исследование API)"),
    ("Славенко Дмитрий Вадимович", "Backend-разработчик (FastAPI, PostgreSQL)"),
    ("Сидельников Иван Андреевич", "Frontend-разработчик (React 18 + Vue 3)"),
]
for idx, (name, role) in enumerate(team):
    col = idx % 2
    row = idx // 2
    x = 1.2 + col * 5.6
    y = 4.72 + row * 0.8
    add_text(s1, x, y, 5.4, 0.35, f"👤 {name}", size=15, color=C_WHITE, bold=True)
    add_text(s1, x + 0.32, y + 0.32, 5.1, 0.32, role, size=13, color=C_MINT)


# ==============================================================================


# СЛАЙД 02 — ОБЗОР ОБНОВЛЕНИЯ v3.0 (ТИМЛИД)


# ==============================================================================

s2 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s2, "02", "Что нового в обновлении v3.0",
"Четыре ключевых направления развития от MVP к полноценному продукту", "Тимлид")
cards_s2 = [
("🌍 Доп. рецепты (RecipeAPI.io)", [
("Внешняя база", "Доступ к тысячам рецептов мировой кухни"),
("Автоперевод", "Параллельный перевод на русский язык"),
("Кэширование", "Защита квоты 500 запросов/мес на диске"),
("Быстрый просмотр", "Карточки (60 симв.) и модалка с шагами"),
]),
("🎬 Видео-рецепты и категории", [
("Таблицы БД", "PostgreSQL: categories и video_recipes"),
("Умная выборка", "5 случайных или 5 по выбранной категории"),
("Мультиплеер", "Поддержка YouTube, RuTube, VK и MP4"),
("Фильтрация", "Компактный выпадающий список категорий"),
]),
("🛡️ Админ-панель и RBAC", [
("Защита маршрутов", "Проверка JWT-роли admin на фронте и бэке"),
("Контент-менеджмент", "Создание категорий, добавление/удаление видео"),
("Белый список", "Расширение каталога разрешённых продуктов"),
("Быстрый старт", "Загрузка 29 базовых рецептов в один клик"),
]),
("🥦 Строгий каталог продуктов", [
("Валидация", "Защита холодильника от некорректных названий"),
("Автокомплит", "Подсказки и единицы измерения из справочника"),
("Умные бейджи", "Флаг needs_quantity при неполных данных"),
("Качество кода", "Покрытие системы 74 автотестами pytest"),
]),
]
for i, (t, b) in enumerate(cards_s2):
    add_card(s2, 0.55 + (i % 2) * 6.2, 1.45 + (i // 2) * 2.75, 6.0, 2.55, t, b, accent_top=True)

# ==============================================================================


# СЛАЙД 03 — ТИМЛИД: УПРАВЛЕНИЕ РАЗРАБОТКОЙ И GIT


# ==============================================================================

s3 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s3, "03", "Управление разработкой и Git-процесс",
"Координация команды из 4 специалистов и контроль версий в монорепозитории", "Тимлид")
add_card(s3, 0.55, 1.45, 5.9, 5.35, "Распределение зон ответственности", [
("Аналитик (М. Серов)", "Проработка UX-сценариев, анализ ограничений внешнего RecipeAPI.io и проектирование кэширования"),
("Backend (Д. Славенко)", "Проектирование таблиц PostgreSQL, интеграция RecipeAPI.io, переводчик, валидация продуктов и 74 теста"),
("Frontend (И. Сидельников)", "Новый микрофронтенд-раздел «Доп. рецепты», страница видео с плеером, админ-панель и RBAC-гарды"),
("Тимлид (А. Илюхин)", "Синхронизация контрактов API, ревью коммитов, разрешение merge-конфликтов и приёмочное тестирование"),
])
add_card(s3, 6.75, 1.45, 6.0, 2.55, "Стратегия работы с Git", [
("Атомарные коммиты", "Разделение изменений по модулям для прозрачной истории"),
("Аддитивные правки", "Изоляция новых моделей и схем для слияния без конфликтов"),
("Безопасность", "Исключение .env и локальных кэшей через .gitignore"),
])
add_code_block(s3, 6.75, 4.2, 6.0, 2.6, "Структура монорепозитория MintKitchen v3.0",
"MintKitchen/\n"
"├── backend/app/         # FastAPI, SQLAlchemy 2.0, RecipeAPI\n"
"├── backend/tests/       # 74 автотеста (pytest + SQLite)\n"
"└── frontend/frontend/\n"
"    ├── apps/{host,auth,home,recipes,video,admin}\n"
"    └── packages/{api,theme,ui}")

# ==============================================================================


# СЛАЙД 04 — ТИМЛИД: АРХИТЕКТУРА И КОНТРОЛЬ КАЧЕСТВА


# ==============================================================================

s4 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s4, "04", "Оркестрация микрофронтендов и QA",
"Обеспечение стабильной работы гибридного стека React 18 + Vue 3 + FastAPI", "Тимлид")
add_table_styled(s4, 0.55, 1.45, 12.2, 3.35,
["Модуль / Порт", "Стек", "Роль в системе v3.0", "Статус сборки"],
[
["apps/host (:5000)", "React 18 + Router", "Единая оболочка, сайдбар, JWT-гарды маршрутов", "tsc + Vite OK"],
["apps/auth (:5001)", "React 18 + Context", "Регистрация, вход, профиль, избранные рецепты", "Vite OK"],
["apps/home (:5002)", "React 18 + Context", "Учёт продуктов, сроки годности, уведомления", "Vite OK"],
["apps/recipes (:5003)", "Vue 3 + Pinia", "Подбор по ингредиентам + «Доп. рецепты» (MF)", "vue-tsc + Vite OK"],
["apps/video (:5004)", "Vue 3 + Pinia", "Выбор категории из списка, случайные 5, плеер", "vue-tsc + Vite OK"],
["apps/admin (:5005)", "Vue 3", "Управление видео/категориями, импорт JSON", "vue-tsc + Vite OK"],
])
add_card(s4, 0.55, 5.05, 12.2, 1.75, "Контроль качества перед релизом v3.0", [
("Единый API-контракт (@mintkitchen/api)", "Устранён старый fallback-интерцептор, приведены типы snake_case → camelCase, увеличен таймаут до 25 с"),
("Сквозное тестирование", "Проверены сценарии от регистрации админа через Swagger до воспроизведения видео и перевода карточек"),
])

# ==============================================================================


# СЛАЙД 05 — АНАЛИТИК: ТРЕБОВАНИЯ И UX-СЦЕНАРИИ


# ==============================================================================

s5 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s5, "05", "Проектирование сценариев и UX-требований",
"Формализация пользовательских историй и правил отображения контента", "Аналитик")
add_card(s5, 0.55, 1.45, 3.9, 5.35, "1. Сценарий «Доп. рецепты»", [
("Проблема", "Пользователям не хватает разнообразия в базовой локальной книге рецептов"),
("Решение", "Отдельная вкладка с поиском по мировой базе рецептов"),
("Формат карточки", "Название, описание (строго 60 символов) и первые 5 ингредиентов"),
("Формат модалки", "Полный рецепт без видео-плеера и списания холодильника"),
("Сохранение при F5", "Фиксация выдачи в sessionStorage до нажатия «Найти»"),
])
add_card(s5, 4.7, 1.45, 3.9, 5.35, "2. Сценарий «Видео-рецепты»", [
("Проблема", "В v2.0 раздел видео использовал статические заглушки"),
("Решение", "Динамическая витрина видео-инструкций по категориям"),
("Логика выборки", "Без фильтра — 5 случайных блюд; с категорией — 5 видео из неё"),
("Ролевая модель", "Просмотр доступен всем; добавление и удаление — только админу"),
])
add_card(s5, 8.85, 1.45, 3.9, 5.35, "3. Учёт продуктов (Холодильник)", [
("Проблема", "Ввод опечаток или готовых блюд ломал расчёт ингредиентов"),
("Решение", "Проверка по белому списку каталога с возвратом 400 Bad Request"),
("Быстрый ввод", "Разрешено добавлять продукт без веса — ставится флаг needs_quantity"),
("Подсказки", "Автокомплит по названию и синонимам при наборе текста"),
])

# ==============================================================================


# СЛАЙД 06 — АНАЛИТИК: ИССЛЕДОВАНИЕ API И ОПТИМИЗАЦИЯ


# ==============================================================================

s6 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s6, "06", "Исследование RecipeAPI.io и экономия ресурсов",
"Анализ ограничений внешнего сервиса и проектирование двухуровневого кэша", "Аналитик")
add_table_styled(s6, 0.55, 1.45, 6.2, 5.35,
["Ограничение RecipeAPI.io", "Выявленный риск", "Архитектурное решение"],
[
["Лимит 500 запросов / мес", "Быстрое исчерпание квоты при отладке", "Дисковый кэш .recipeapi_cache.json на 24 ч"],
["Максимум per_page = 10", "Обрезка выдачи или ошибка параметров", "Клампинг per_page <= 10 на бэкенде"],
["Только английский язык", "Снижение удобства для пользователей РФ", "Автоперевод на русский через deep-translator"],
["Платные lang / servings", "Ошибка 402 Payment Required на Free", "Полное исключение платных query-параметров"],
["Медленный перевод списка", "Таймаут 8 с при переводе 10 рецептов", "Параллельный перевод только превью (1 с)"],
])
add_card(s6, 7.0, 1.45, 5.75, 2.55, "Экономия времени и квоты", [
("Ускорение в 10 раз", "Загрузка 10 переведённых карточек сокращена с ~10 с до 1.01 с"),
("0 лишних запросов", "Повторное открытие карточки или перезагрузка страницы берут данные из кэша"),
])
add_card(s6, 7.0, 4.2, 5.75, 2.6, "Метрики эффективности решения", [
("Режим превью", "Переводятся только title, description и 5 ингредиентов"),
("Режим модалки", "Полный перевод шагов выполняется только по клику на рецепт"),
("Отказоустойчивость", "При недоступности переводчика или API срабатывает безопасный fallback"),
])

# ==============================================================================


# СЛАЙД 07 — BACKEND: ОБЗОР


# ==============================================================================

s7 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s7, "07", "Backend v3.0: Обзор серверных доработок",
"Новые таблицы PostgreSQL, сервисный слой интеграций и расширение REST API", "Backend")
cards_s7 = [
("🗄️ Новые таблицы БД", "Добавлены модели SQLAlchemy 2.0: Category (categories) и VideoRecipe (video_recipes) с каскадным удалением и автосозданием при старте."),
("🎬 Роутер видео-рецептов", "Создан модуль routers/videos.py с публичной выдачей категорий/видео и админскими методами создания и удаления."),
("🌐 Сервис RecipeAPI.io", "Реализован сервисный слой services/recipeapi.py с авторизацией Bearer, санитизацией фильтров, кэшем и автопереводом."),
("🧪 Тестовое покрытие", "Написаны 40+ новых модульных и интеграционных тестов (всего 74 теста в проекте) с изоляцией внешних вызовов."),
]
for i, (t, b) in enumerate(cards_s7):
    add_card(s7, 0.55 + (i % 2) * 6.2, 1.45 + (i // 2) * 2.75, 6.0, 2.55, t, b)

# ==============================================================================


# СЛАЙД 08 — BACKEND: БАЗА ДАННЫХ


# ==============================================================================

s8 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s8, "08", "Backend: Новые таблицы в PostgreSQL",
"Расширение схемы данных для хранения категорий и видео-инструкций", "Backend")
add_table_styled(s8, 0.55, 1.45, 6.0, 2.3,
["Таблица categories", "Тип", "Ограничения / Назначение"],
[
["id", "INTEGER", "PRIMARY KEY, автоинкремент"],
["category", "VARCHAR(100)", "UNIQUE, INDEX, NOT NULL (название)"],
])
add_table_styled(s8, 0.55, 4.05, 6.0, 2.75,
["Таблица video_recipes", "Тип", "Ограничения / Назначение"],
[
["id", "INTEGER", "PRIMARY KEY, автоинкремент"],
["title", "VARCHAR(255)", "NOT NULL (название видео-рецепта)"],
["category_id", "INTEGER", "FK → categories.id, NOT NULL"],
["video_url", "VARCHAR(500)", "NOT NULL (ссылка на видео)"],
])
add_code_block(
    s8,
    6.8,
    1.45,
    5.95,
    5.35,
    'backend/app/models.py (SQLAlchemy 2.0)',
    'class Category(Base):\n'
    "    __tablename__ = 'categories'\n"
    '    id: Mapped[int] = mapped_column(primary_key=True)\n'
    '    category: Mapped[str] = mapped_column(\n'
    '        String(100), unique=True, index=True, nullable=False\n'
    '    )\n'
    '    video_recipes: Mapped[list["VideoRecipe"]] = relationship(\n'
    "        back_populates='category', cascade='all, delete-orphan'\n"
    '    )\n\n'
    'class VideoRecipe(Base):\n'
    "    __tablename__ = 'video_recipes'\n"
    '    id: Mapped[int] = mapped_column(primary_key=True)\n'
    '    title: Mapped[str] = mapped_column(String(255), nullable=False)\n'
    "    category_id: Mapped[int] = mapped_column(ForeignKey('categories.id'))\n"
    '    video_url: Mapped[str] = mapped_column(String(500), nullable=False)',
)


# ==============================================================================


# СЛАЙД 09 — BACKEND: API ВИДЕО-РЕЦЕПТОВ


# ==============================================================================

s9 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s9, "09", "Backend: Эндпоинты видео-рецептов и RBAC",
"Публичная выдача по категориям / случайным образом и администрирование", "Backend")
add_table_styled(s9, 0.55, 1.45, 12.2, 3.1,
["Метод", "Эндпоинт", "Доступ", "Логика работы"],
[
["GET", "/video-categories", "Публичный", "Возвращает все категории, отсортированные по алфавиту"],
["POST", "/video-categories", "require_admin", "Создаёт категорию (400 при дубликате без учёта регистра)"],
["GET", "/video-recipes?category_id=&limit=5", "Публичный", "С category_id → 5 из категории; без → 5 случайных (func.random())"],
["POST", "/video-recipes", "require_admin", "Добавляет видео-рецепт с проверкой существования category_id"],
["DELETE", "/video-recipes/{recipe_id}", "require_admin", "Удаляет видео-рецепт по ID (404 если запись не найдена)"],
])
add_code_block(s9, 0.55, 4.8, 12.2, 2.0, "Выборка 5 по категории или 5 случайных (backend/app/routers/videos.py)",
"query = select(VideoRecipe).options(selectinload(VideoRecipe.category))\n"
"if category_id is not None:\n"
"    query = query.where(VideoRecipe.category_id == category_id).order_by(VideoRecipe.id).limit(limit)\n"
"else:\n"
"    query = query.order_by(func.random()).limit(limit)")

# ==============================================================================


# СЛАЙД 10 — BACKEND: ИНТЕГРАЦИЯ С RECIPEAPI.IO


# ==============================================================================

s10 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s10, "10", "Backend: Интеграция с RecipeAPI.io",
"Подключение внешнего REST API, нормализация данных и защита лимитов", "Backend")
add_card(s10, 0.55, 1.45, 5.9, 5.35, "Реализованные эндпоинты и адаптация", [
("GET /recipes/external", "Поиск по q, фильтрам cuisine и meal_type со случайным выбором страницы при randomize=True"),
("GET /recipes/external/{id}", "Детальный рецепт по ID (автоматическое снятие префикса ext_)"),
("Санитизация фильтров", "Автомаппинг lunch/dinner → main, mediterranean → greek во избежание ошибки 422"),
("Безопасный fallback", "При отсутствии RECIPEAPI_KEY отдаются встроенные mock-рецепты"),
("Коды ошибок без 500", "Корректная трансляция upstream-ошибок в 404, 429, 502 и 504"),
])
add_code_block(
    s10,
    6.75,
    1.45,
    6.0,
    5.35,
    'Формат ответа ExternalRecipe для фронтенда',
    '{\n'
    '  "id": "ext_18066",\n'
    '  "title": "Суп Аньолини (бразильский суп с пастой)",\n'
    '  "description": "Традиционный наваристый бульон...",\n'
    '  "source": "recipeapi",\n'
    '  "is_external": true,\n'
    '  "source_url": "https://recipeapi.io",\n'
    '  "instructions": ["Шаг 1...", "Шаг 2..."],\n'
    '  "ingredients": [\n'
    '    { "name": "Соль", "amount": "1 ч. л.", "raw": "1 ч. л. Соль" }\n'
    '  ]\n'
    '}',
)


# ==============================================================================


# СЛАЙД 11 — BACKEND: ПАРАЛЛЕЛЬНЫЙ АВТОПЕРЕВОД И КЭШ


# ==============================================================================

s11 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s11, "11", "Backend: Параллельный перевод и кэширование",
"Локализация английских рецептов на русский язык без потери производительности", "Backend")
add_card(s11, 0.55, 1.45, 6.0, 2.55, "Двухступенчатый переводчик", [
("Основной движок", "MyMemoryTranslator (en-GB → ru-RU) — стабильная работа из РФ"),
("Резервный движок", "GoogleTranslator (en → ru) при сбое или предупреждении"),
("Батчинг строк", "Склейка полей рецепта через разделитель ||| в один запрос"),
])
add_card(s11, 6.75, 1.45, 6.0, 2.55, "Многопоточность (ThreadPoolExecutor)", [
("10 потоков", "Все 10 карточек списка переводятся одновременно за ~1 с"),
("Раздельные режимы", "Для списка — только превью; для модалки — рецепт целиком"),
("Локальный словарь", "Мгновенный перевод единиц (tsp → ч. л., cup → стакан)"),
])
add_card(s11, 0.55, 4.2, 12.2, 2.6, "Двухуровневая система кэширования", [
("Уровень 1 — Дисковый кэш API (backend/.recipeapi_cache.json)", "Сохраняет сырые ответы RecipeAPI.io на 24 часа, защищая месячный лимит в 500 запросов при отладке и демонстрации"),
("Уровень 2 — Потокобезопасный кэш переводов (_TRANSLATED_RECIPES)", "Хранит готовые русские версии превью и полных рецептов по raw_id (кэшируются только успешные переводы)"),
])

# ==============================================================================


# СЛАЙД 12 — BACKEND: СТРОГИЙ КАТАЛОГ ПРОДУКТОВ


# ==============================================================================

s12 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s12, "12", "Backend: Строгий каталог продуктов и справочники",
"Валидация холодильника пользователя по белому списку ингредиентов", "Backend")
add_card(s12, 0.55, 1.45, 6.0, 5.35, "Обновлённая логика холодильника", [
("POST /users/me/products", "Нормализация строки («молоко простоквашино» → «Молоко») и проверка по белому списку"),
("Защита от мусора (400)", "Готовые блюда («Торт прага») или случайный набор букв отклоняются с понятной ошибкой"),
("Флаг needs_quantity", "Если вес не указан — товар сохраняется с единицей из каталога и предупреждением warning"),
("PATCH /users/me/products/{id}", "После указания количества товар автоматически включается в подбор рецептов"),
])
add_card(s12, 6.75, 1.45, 6.0, 5.35, "Новые справочники и админ-утилиты", [
("GET /ingredients?search=", "Поиск разрешённых продуктов по названию и синонимам для автокомплита"),
("GET /units", "Справочник стандартных единиц измерения (г, кг, мл, л, шт, зубчик, пучок)"),
("POST /ingredients (Admin)", "Добавление новых разрешённых продуктов и синонимов в белый список"),
("POST /recipes/load-defaults", "Наполнение чистой БД 29 базовыми рецептами и 161+ продуктом в один клик"),
])

# ==============================================================================


# СЛАЙД 13 — BACKEND: АВТОТЕСТЫ


# ==============================================================================

s13 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s13, "13", "Backend: Автоматизированное тестирование (74 теста)",
"Полная изоляция тестов в памяти и проверка граничных сценариев", "Backend")
add_table_styled(s13, 0.55, 1.45, 12.2, 3.3,
["Набор тестов", "Кол-во", "Что проверяется"],
[
["test_external_recipes.py", "52 теста", "Конверты RecipeAPI.io, лимит per_page<=10, рандомизация, кэш, параллельный перевод, коды ошибок"],
["test_videos.py", "6 тестов", "Публичная выдача категорий, 5 по категории / 5 случайных, права admin vs user (401/403)"],
["test_product_catalog.py", "7 тестов", "Белый список продуктов, автоподстановка единиц, needs_quantity, автокомплит"],
["test_recipes_and_auth.py", "9 тестов", "JWT HS256, лемматизация pymorphy3, списание продуктов при готовке"],
])
add_code_block(s13, 0.55, 5.0, 12.2, 1.8, "Результат прогона pytest в виртуальном окружении backend",
"$ cd backend && .\.venv\Scripts\python.exe -m pytest -q\n"
"74 passed, 21 warnings in 4.82s")

# ==============================================================================


# СЛАЙД 14 — FRONTEND: ОБЗОР


# ==============================================================================

s14 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s14, "14", "Frontend v3.0: Обзор клиентских доработок",
"Развитие микрофронтендов на React 18 и Vue 3 через Module Federation", "Frontend")
cards_s14 = [
("🌍 Раздел «Доп. рецепты»", "Новый маршрут /external-recipes в host и второй MF-экспорт ./mountExternal в apps/recipes (Vue 3 + Pinia)."),
("🎬 Раздел «Видео-рецепты»", "Выпадающий список категорий (), загрузка 5 случайных или по категории и встроенный плеер."),
("🛡️ Админ-панель и RBAC", "Рабочие формы создания категорий/видео в apps/admin и скрытие раздела от неавторизованных пользователей."),
("🔌 Реальный API-слой", "Очистка packages/api/src/client.ts от заглушек, проброс роли пользователя и увеличение таймаута до 25 с."),
]
for i, (t, b) in enumerate(cards_s14):
    add_card(s14, 0.55 + (i % 2) * 6.2, 1.45 + (i // 2) * 2.75, 6.0, 2.55, t, b)

# ==============================================================================


# СЛАЙД 15 — FRONTEND: СТРАНИЦА «ДОП. РЕЦЕПТЫ» (ЛОГИКА)


# ==============================================================================

s15 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s15, "15", "Frontend: Архитектура страницы «Доп. рецепты»",
"Интеграция нового представления в микрофронтенд recipes без дублирования зависимостей", "Frontend")
add_card(s15, 0.55, 1.45, 5.9, 5.35, "Функциональные особенности", [
("Module Federation", "Экспортирован компонент ./mountExternal из apps/recipes на порту 5003"),
("Поиск и фильтры", "Текстовый запрос q + селекторы кухни (cuisine) и типа блюда (meal_type)"),
("Строгий формат карточки", "Заголовок, первые 60 символов описания с многоточием и первые 5 ингредиентов"),
("Устойчивость к F5", "Хранение текущей подборки в sessionStorage — при перезагрузке рецепты не теряются"),
("Обновление по клику", "Каждое нажатие «Найти» запрашивает новую случайную подборку из 10 блюд"),
])
add_code_block(s15, 6.75, 1.45, 6.0, 5.35, "Форматирование карточки (externalRecipe.ts)",
"export function shortDescription(desc: string): string {\n"
"  const clean = desc.trim();\n"
"  if (clean.length <= 60) return clean;\n"
"  return clean.slice(0, 60) + '…';\n"
"}\n\n"
"// В компоненте ExternalRecipeCard.vue:\n"
"// const previewIngredients = computed(() =>\n"
"//   props.recipe.ingredients.slice(0, 5)\n"
"// );")

# ==============================================================================


# СЛАЙД 16 — FRONTEND: СКРИНШОТ СПИСКА ВНЕШНИХ РЕЦЕПТОВ


# ==============================================================================

s16 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s16, "16", "Frontend: Внешние рецепты в действии",
"Список переведённых карточек с фильтрацией по кухне и типу блюда", "Frontend")
add_screenshot_box(s16, 0.55, 1.4, 8.3, 5.45, "external_list.png",
"Страница /external-recipes: поиск, фильтры и сетка карточек на русском языке")
add_card(s16, 9.05, 1.4, 3.7, 5.45, "Детали интерфейса", [
("Единая дизайн-система", "Использование CSS-переменных --mk-mint и --mk-coffee"),
("Компактность", "Ограничение описания до 60 символов выравнивает высоту карточек"),
("Состав на виду", "Первые 5 ингредиентов сразу показывают базу блюда"),
("Обработка состояний", "Скелетоны загрузки, пустая выдача и кнопка повтора при ошибке"),
])

# ==============================================================================


# СЛАЙД 17 — FRONTEND: МОДАЛЬНОЕ ОКНО ВНЕШНЕГО РЕЦЕПТА


# ==============================================================================

s17 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s17, "17", "Frontend: Детальный просмотр внешнего рецепта",
"Подгрузка полного описания, ингредиентов и пошаговой инструкции без видео", "Frontend")
add_screenshot_box(s17, 0.55, 1.4, 8.3, 5.45, "external_modal.png",
"Модальное окно ExternalRecipeModal.vue с полным переводом шагов приготовления")
add_card(s17, 9.05, 1.4, 3.7, 5.45, "Структура модалки", [
("Название (title)", "Полный переведённый заголовок выбранного блюда"),
("Описание (description)", "Развёрнутое описание без обрезки"),
("Ингредиенты", "Весь список продуктов с локализованными единицами"),
("Инструкция", "Нумерованный пошаговый алгоритм приготовления"),
("Чистый UI", "Без видео-плеера и привязки к списанию холодильника"),
])

# ==============================================================================


# СЛАЙД 18 — FRONTEND: СТРАНИЦА ВИДЕО-РЕЦЕПТОВ


# ==============================================================================

s18 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s18, "18", "Frontend: Раздел «Видео-рецепты»",
"Фильтрация по категориям через выпадающий список и случайная подборка", "Frontend")
add_screenshot_box(s18, 0.55, 1.4, 8.3, 5.45, "video_page.png",
"Страница /video: выпадающий список категорий, кнопка «Обновить» и карточки видео")
add_card(s18, 9.05, 1.4, 3.7, 5.45, "Логика работы /video", [
("Выпадающий список", "Первый пункт «🎲 Случайные 5», далее список категорий из БД"),
("Динамический запрос", "При смене категории загружаются 5 рецептов выбранного раздела"),
("Умные превью", "Автогенерация обложек для ссылок YouTube и RuTube"),
("Кнопка «Обновить»", "Повторная случайная выборка новых видео-рецептов"),
])

# ==============================================================================


# СЛАЙД 19 — FRONTEND: ВСТРОЕННЫЙ ВИДЕОПЛЕЕР


# ==============================================================================

s19 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s19, "19", "Frontend: Встроенный видеоплеер (16:9)",
"Автоматическое распознавание ссылок YouTube, RuTube, VK Видео и MP4", "Frontend")
add_screenshot_box(s19, 0.55, 1.4, 8.3, 5.45, "video_player.png",
"Модальное окно VideoPlayerModal.vue с адаптивным iframe-плеером")
add_card(s19, 9.05, 1.4, 3.7, 5.45, "Парсер videoEmbed.ts", [
("YouTube", "Поддержка watch?v=, youtu.be/ и shorts/ → embed с автозапуском"),
("RuTube и VK", "Автопреобразование ссылок в play/embed и video_ext.php"),
("Прямые файлы", "Воспроизведение .mp4 / .webm через нативный тег "),
("Удобство", "Закрытие по клавише Esc, клику вне окна или крестику"),
])

# ==============================================================================


# СЛАЙД 20 — FRONTEND: АДМИН-ПАНЕЛЬ И ЗАЩИТА МАРШРУТОВ


# ==============================================================================

s20 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s20, "20", "Frontend: Админ-панель и защита маршрутов",
"Управление видео-контентом и разграничение прав доступа по JWT-токену", "Frontend")
add_screenshot_box(s20, 0.55, 1.4, 8.3, 5.45, "admin_page.png",
"Страница /admin: добавление категорий, публикация и удаление видео-рецептов")
add_card(s20, 9.05, 1.4, 3.7, 5.45, "Безопасность и управление", [
("Скрытие в меню", "Пункт «Админ» в сайдбаре виден только при role === 'admin'"),
("Двойная проверка", "Декодирование JWT в session.ts + проверка authApi.me()"),
("Контент-менеджмент", "Создание категорий, добавление и удаление видео из списка"),
("Валидация форм", "Обработка ошибок сервера и мгновенное обновление списков"),
])

# ==============================================================================


# СЛАЙД 21 — ИТОГИ ОБНОВЛЕНИЯ v3.0 (БЫЛО -> СТАЛО)


# ==============================================================================

s21 = prs.slides.add_slide(BLANK_LAYOUT)
add_header(s21, "21", "Итоги обновления v3.0: Было → Стало",
"Сравнение возможностей системы до и после внедрения функционала v3.0", "Команда")
add_table_styled(s21, 0.55, 1.45, 12.2, 5.35,
["Функциональный блок", "Было в v2.0", "Стало в v3.0"],
[
["База рецептов", "Только локальные рецепты из БД", "Локальная база + внешнее API RecipeAPI.io (17 900+ блюд)"],
["Язык внешних рецептов", "Отсутствовали в системе", "Автоматический параллельный перевод на русский язык"],
["Раздел видео-рецептов", "Статические заглушки без БД", "Таблицы PostgreSQL, выбор категории, 5 случайных, плеер"],
["Админ-панель", "Открытый роут без реального API", "RBAC-защита по JWT, управление категориями и видео"],
["Учёт продуктов", "Произвольный ввод любых строк", "Белый список каталога, автокомплит и флаг needs_quantity"],
["Скорость и лимиты API", "Прямые запросы без кэша", "Дисковый кэш на 24 ч + 10-поточный перевод за ~1 с"],
["Покрытие автотестами", "9 базовых тестов", "74 зелёных теста pytest (бэкенд, интеграции, RBAC)"],
])

# ==============================================================================


# СЛАЙД 22 — ФИНАЛЬНЫЙ


# ==============================================================================

s22 = prs.slides.add_slide(BLANK_LAYOUT)
set_bg(s22, C_COFFEE_DARK)
add_rect(s22, 0, 0, 0.35, 7.5, C_MINT, rounded=False)
add_text(s22, 0.9, 1.15, 11.5, 0.9, "🌿 MintKitchen v3.0 · Спасибо за внимание!", size=40, color=C_WHITE, bold=True)
add_text(s22, 0.9, 2.1, 11.2, 0.6,
"Готовы ответить на вопросы по архитектуре, коду и демонстрации приложения",
size=20, color=C_MINT)
metrics = [
("6 модулей", "Микрофронтенды React 18 + Vue 3"),
("17 900+ блюд", "Внешний каталог с автопереводом"),
("74 теста", "100% прохождение pytest"),
("~1.0 сек", "Скорость перевода 10 карточек"),
]
for i, (big, desc) in enumerate(metrics):
    x = 0.9 + i * 2.95
    add_rect(s22, x, 3.25, 2.72, 1.85, C_COFFEE, border_color=C_MINT, rounded=True)
    add_text(s22, x + 0.1, 3.45, 2.52, 0.65, big, size=26, color=C_MINT, bold=True, align=PP_ALIGN.CENTER)
    add_text(s22, x + 0.1, 4.18, 2.52, 0.75, desc, size=13.5, color=C_WHITE, align=PP_ALIGN.CENTER)

add_text(s22, 0.9, 5.85, 11.5, 0.45,
         "Команда группы ЭФБО-06-24: Илюхин Артём · Серов Михаил · Славенко Дмитрий · Сидельников Иван",
         size=15, color=C_MINT_LIGHT, align=PP_ALIGN.CENTER)

output_file = "MintKitchen_v3.0.pptx"
prs.save(output_file)
print(f"Готово! Презентация сохранена в {os.path.abspath(output_file)}")
