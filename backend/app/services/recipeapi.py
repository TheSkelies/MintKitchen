"""Интеграция с внешним API RecipeAPI.io (https://recipeapi.io/api/v1).

Точный формат внешнего API:
- Авторизация: ``Authorization: Bearer <RECIPEAPI_KEY>``.
- Список: ``GET /recipes`` -> ``{"data": [...], "links": {...}, "meta": {...}}``.
- Детали: ``GET /recipes/{id}`` -> ``{"data": {...}, "meta": {...}}``.
- Случайный: ``GET /recipes/random`` -> ``{"data": {...}}`` (ровно один рецепт).

Ограничения Free-тарифа, которые мы соблюдаем:
- ``per_page`` не больше 10;
- не более 10 запросов/сек (random собираем одним запросом к списку);
- платные параметры ``lang``, ``servings``, ``units`` не передаём (иначе 402).

Тексты рецептов приходят на английском, поэтому в маппере они переводятся
на русский через ``deep-translator`` в двух режимах:

- карточка списка (``search_external_recipes``): переводятся только ``title``,
  ``description`` и первые 5 ингредиентов, а все карточки переводятся
  параллельно — ``ThreadPoolExecutor(max_workers=10)`` тратит ~1–1.5 секунды
  на 10 карточек вместо последовательных 10+ секунд;
- детальный просмотр (``get_external_recipe``): рецепт переводится целиком
  (все шаги ``instructions`` и все ингредиенты) и кэшируется по ``raw_id``.

MyMemory принимает тексты короче 500 символов, поэтому строки рецепта делятся
на батчи не длиннее ``TRANSLATION_BATCH_CHARS`` (420 символов с запасом), а
батчи одного рецепта переводятся параллельно. Длинный шаг приготовления, не
поместившийся в лимит, режется на части по границам предложений. Благодаря
этому полный перевод модального окна не сваливается в fallback на Google
Translate и все шаги остаются переведёнными.

Оба режима используют общий кэш переводов по ``raw_id``, а единицы измерения
(«g», «tbsp») локализуются локальным словарём. Сетевой запрос к переводчику
ограничен таймаутом (``TRANSLATION_TIMEOUT``): сначала пробуем MyMemory,
затем Google Translate, а при таймауте/ошибке обоих возвращается оригинальный
английский текст. Рецепты, которые перевести не удалось, не кэшируются —
следующий запрос попробует перевести их снова.

Сырые ответы RecipeAPI.io складываются в ``backend/.recipeapi_cache.json``
(TTL 24 часа), поэтому повторные запросы к тем же страницам и рецептам
не расходуют месячную квоту в 500 запросов.
"""

from __future__ import annotations

import json
import logging
import os
import random as random_module
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

import httpx
from fastapi import HTTPException

from app.config import get_settings
from app.schemas import ExternalRecipe, ExternalRecipeIngredient

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://recipeapi.io/api/v1"
DEFAULT_PER_PAGE = 10
MAX_PER_PAGE = 10
MIN_RANDOM_PER_PAGE = 5
RANDOM_PAGE_MAX = 500
# Случайная подборка без фильтров: страница выбирается наугад из каталога.
RANDOM_PAGE_MAX_UNFILTERED = 300
# Случайная подборка с фильтрами: не уходим дальше 50-й страницы.
RANDOM_PAGE_MAX_FILTERED = 50

# === перевод на русский ===

TRANSLATION_SOURCE = "en"
TRANSLATION_TARGET = "ru"
# MyMemory работает только с парами вида en-GB/ru-RU и текстами до 500 символов.
MYMEMORY_SOURCE = "en-GB"
MYMEMORY_TARGET = "ru-RU"
MYMEMORY_MAX_CHARS = 500
# MyMemory вместо перевода может вернуть предупреждение об исчерпании квоты.
MYMEMORY_WARNING_MARKER = "MYMEMORY WARNING"
TRANSLATION_SEPARATOR = "\n|||\n"
TRANSLATION_SEPARATOR_MARKER = "|||"
TRANSLATION_CACHE_SIZE = 2048
MAX_TRANSLATED_RECIPES = 500
# MyMemory принимает тексты строго короче 500 символов, поэтому один запрос
# к переводчику ограничиваем 420 символами: запас покрывает разделитель
# ``\n|||\n`` и возможные служебные символы в ответе.
TRANSLATION_BATCH_CHARS = 420
# Сколько батчей одного рецепта переводим одновременно.
TRANSLATION_BATCH_WORKERS = 5

# Режимы перевода: общий кэш по ``raw_id``, но разные наборы полей.
TRANSLATION_MODE_PREVIEW = "preview"  # карточка списка: title, description, 5 ингредиентов
TRANSLATION_MODE_FULL = "full"  # модальное окно: весь рецепт целиком
# Сколько ингредиентов переводим для карточки списка.
PREVIEW_INGREDIENTS_LIMIT = 5
# Сколько карточек списка переводим одновременно.
TRANSLATION_PARALLEL_WORKERS = 10
# Таймаут одного сетевого запроса к переводчику (секунды): зависший запрос
# не должен задерживать выдачу — при таймауте отдаём оригинальный текст.
# 10 секунд хватает медленному MyMemory, при этом Google обычно успевает
# ответить за 1–2 секунды и перехватывает эстафету только при сбое.
TRANSLATION_TIMEOUT = 10.0

# Единицы измерения переводим локально: так они не занимают лимит батча
# и не требуют отдельных запросов к переводчику.
_UNIT_TRANSLATIONS = {
    "g": "г",
    "gr": "г",
    "gram": "г",
    "grams": "г",
    "kg": "кг",
    "ml": "мл",
    "l": "л",
    "liter": "л",
    "litre": "л",
    "tbsp": "ст. л.",
    "tbs": "ст. л.",
    "tsp": "ч. л.",
    "piece": "шт.",
    "pieces": "шт.",
    "clove": "зуб.",
    "cloves": "зуб.",
    "cup": "стакан",
    "cups": "стакана",
    "leaf": "лист",
    "leaves": "листья",
    "slice": "ломтик",
    "slices": "ломтика",
    "pinch": "щепотка",
    "can": "банка",
    "cans": "банки",
    "bunch": "пучок",
    "oz": "унция",
    "lb": "фунт",
}
_UNIT_PATTERN = re.compile(r"[A-Za-z]+")

# Кэш переводов рецептов по ``raw_id`` — общий для списка и детального просмотра.
# Внутри записи лежат независимые варианты перевода:
#   ``preview`` — карточка списка (title, description, первые 5 ингредиентов);
#   ``full``    — полный перевод для модального окна (все шаги и ингредиенты).
# Рядом с каждым вариантом хранится «подпись» исходных полей, чтобы при
# изменении данных рецепта перевод пересчитывался.
_TRANSLATED_RECIPES: dict[str, dict[str, Any]] = {}
# Кэш наполняется из потоков параллельного перевода — запись под замком.
_TRANSLATION_CACHE_LOCK = Lock()

# === кэш сырых ответов RecipeAPI.io ===

# Квота Free-тарифа — 500 запросов в месяц, поэтому успешные ответы API
# складываем в файл ``backend/.recipeapi_cache.json`` (TTL 24 часа).
# Файл лежит вне git (см. `.gitignore`), переживает перезапуск сервера.
RECIPEAPI_CACHE_FILE = Path(__file__).resolve().parents[2] / ".recipeapi_cache.json"
RECIPEAPI_CACHE_TTL = 24 * 60 * 60  # 24 часа
RECIPEAPI_CACHE_MAX_ENTRIES = 500
_RESPONSE_CACHE: dict[str, dict[str, Any]] = {}
_RESPONSE_CACHE_LOCK = Lock()
_RESPONSE_CACHE_LOADED = False

# Значения, которые считаются «ключ не настроен» (используем mock-рецепты).
_PLACEHOLDER_KEYS = {
    "",
    "your_api_key_here",
    "your-api-key",
    "your_api_key",
    "changeme",
    "change-me",
    "replace-me",
    "none",
    "null",
    "test",
}

# Разрешённые значения фильтров согласно документации RecipeAPI.io.
_ALLOWED_CUISINES = {
    "american", "brazilian", "british", "chinese", "french", "german", "greek",
    "indian", "italian", "japanese", "korean", "lebanese", "mexican", "moroccan",
    "peruvian", "portuguese", "spanish", "thai", "turkish", "vietnamese",
}
_ALLOWED_MEAL_TYPES = {
    "starter", "main", "dessert", "appetizer", "breakfast", "brunch", "snack",
    "side_dish", "soup", "drink", "sauce",
}
_CUISINE_ALIASES = {"mediterranean": "greek"}
_MEAL_TYPE_ALIASES = {
    "lunch": "main",
    "dinner": "main",
    "supper": "main",
    "side-dish": "side_dish",
}

# Mock-рецепты в «сыром» формате RecipeAPI.io: используются, если ключ пустой
# или дефолтный. Проходят через тот же маппер, что и живые ответы.
MOCK_RECIPES: list[dict[str, Any]] = [
    {
        "id": "mock-1",
        "name": "Creamy Tomato Basil Soup",
        "description": "A smooth tomato soup with fresh basil and a hint of cream.",
        "cuisine": "italian",
        "meal_type": "soup",
        "instructions": [
            "Heat olive oil in a pot and soften the onion and garlic.",
            "Add canned tomatoes and vegetable stock, then simmer for 20 minutes.",
            "Blend until smooth, stir in cream and basil, and season to taste.",
        ],
        "ingredients": [
            {"name": "Tomatoes", "quantity": 800, "unit": "g"},
            {"name": "Onion", "quantity": 1, "unit": "piece"},
            {"name": "Garlic", "quantity": 2, "unit": "clove"},
            {"name": "Vegetable stock", "quantity": 500, "unit": "ml"},
            {"name": "Cream", "quantity": 100, "unit": "ml"},
            {"name": "Fresh basil", "quantity": 10, "unit": "leaf"},
        ],
    },
    {
        "id": "mock-2",
        "name": "Lemon Herb Chicken",
        "description": "Pan-seared chicken breasts with lemon and Mediterranean herbs.",
        "cuisine": "greek",
        "meal_type": "main",
        "instructions": [
            "Season the chicken with salt, pepper and dried oregano.",
            "Sear in olive oil until golden on both sides.",
            "Add lemon juice and garlic, then finish until cooked through.",
        ],
        "ingredients": [
            {"name": "Chicken breast", "quantity": 2, "unit": "piece"},
            {"name": "Lemon", "quantity": 1, "unit": "piece"},
            {"name": "Garlic", "quantity": 2, "unit": "clove"},
            {"name": "Olive oil", "quantity": 2, "unit": "tbsp"},
            {"name": "Dried oregano", "quantity": 1, "unit": "tsp"},
        ],
    },
    {
        "id": "mock-3",
        "name": "Banana Oat Pancakes",
        "description": "Fluffy breakfast pancakes made with ripe bananas and oats.",
        "cuisine": "american",
        "meal_type": "breakfast",
        "instructions": [
            "Blend bananas, oats, eggs and milk into a smooth batter.",
            "Cook small pancakes on a lightly greased pan until golden.",
            "Serve with honey and fresh fruit.",
        ],
        "ingredients": [
            {"name": "Banana", "quantity": 2, "unit": "piece"},
            {"name": "Rolled oats", "quantity": 100, "unit": "g"},
            {"name": "Eggs", "quantity": 2, "unit": "piece"},
            {"name": "Milk", "quantity": 100, "unit": "ml"},
            {"name": "Honey", "quantity": 1, "unit": "tbsp"},
        ],
    },
    {
        "id": "mock-4",
        "name": "Vegetable Fried Rice",
        "description": "Quick stir-fried rice with colourful vegetables and soy sauce.",
        "cuisine": "chinese",
        "meal_type": "main",
        "instructions": [
            "Cook the rice in advance and let it cool completely.",
            "Stir-fry the vegetables in a hot wok with a little oil.",
            "Add the rice and soy sauce, then toss until evenly heated.",
        ],
        "ingredients": [
            {"name": "Cooked rice", "quantity": 400, "unit": "g"},
            {"name": "Carrot", "quantity": 1, "unit": "piece"},
            {"name": "Green peas", "quantity": 100, "unit": "g"},
            {"name": "Soy sauce", "quantity": 2, "unit": "tbsp"},
            {"name": "Eggs", "quantity": 2, "unit": "piece"},
        ],
    },
    {
        "id": "mock-5",
        "name": "Chocolate Avocado Mousse",
        "description": "A silky dairy-free dessert made from avocado and dark chocolate.",
        "cuisine": "american",
        "meal_type": "dessert",
        "instructions": [
            "Melt the dark chocolate and let it cool slightly.",
            "Blend avocado, cocoa, honey and vanilla until smooth.",
            "Fold in the melted chocolate and chill for at least one hour.",
        ],
        "ingredients": [
            {"name": "Avocado", "quantity": 2, "unit": "piece"},
            {"name": "Dark chocolate", "quantity": 100, "unit": "g"},
            {"name": "Cocoa powder", "quantity": 2, "unit": "tbsp"},
            {"name": "Honey", "quantity": 2, "unit": "tbsp"},
        ],
    },
]

# === helpers ===


def _settings():
    return get_settings()


def _configured_key() -> str:
    return str(_settings().recipeapi_key or "").strip()


def _base_url() -> str:
    return str(_settings().recipeapi_base_url or DEFAULT_BASE_URL).rstrip("/")


def is_recipeapi_configured() -> bool:
    """True, если в настройках задан рабочий (не placeholder) API-ключ."""
    key = _configured_key()
    if not key:
        return False
    if key.lower() in _PLACEHOLDER_KEYS:
        return False
    if "..." in key:
        return False
    return True


def _new_client() -> httpx.Client:
    """Фабрика HTTP-клиента (отдельная функция — удобно мокать в тестах)."""
    return httpx.Client(
        timeout=_settings().recipeapi_timeout,
        headers={
            "Authorization": f"Bearer {_configured_key()}",
            "Accept": "application/json",
        },
    )


def _clamp_per_page(per_page: int | None) -> int:
    try:
        value = int(per_page) if per_page is not None else DEFAULT_PER_PAGE
    except (TypeError, ValueError):
        value = DEFAULT_PER_PAGE
    return max(1, min(value, MAX_PER_PAGE))


def _normalise_filter(value: Any, allowed: set[str], aliases: dict[str, str]) -> str | None:
    text = str(value or "").strip().lower()
    if not text:
        return None
    text = aliases.get(text, text)
    return text if text in allowed else None


def _format_number(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        if float(value).is_integer():
            return str(int(value))
        return f"{value:g}"
    return str(value).strip()


def _localize_amount(amount: str) -> str:
    """Переводит единицы измерения локально («100 g» → «100 г»).

    Неизвестные слова остаются как есть, поэтому «to taste» не ломается.
    """
    text = str(amount or "").strip()
    if not text:
        return text

    def replace(match: re.Match[str]) -> str:
        word = match.group(0)
        return _UNIT_TRANSLATIONS.get(word.lower(), word)

    return _UNIT_PATTERN.sub(replace, text)


def _map_instructions(value: Any) -> list[str]:
    if isinstance(value, str):
        items: list[Any] = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    result: list[str] = []
    for item in items:
        text = str(item).strip() if item is not None else ""
        if text:
            result.append(text)
    return result


def _map_ingredients(value: Any) -> list[ExternalRecipeIngredient]:
    if not isinstance(value, (list, tuple)):
        return []
    result: list[ExternalRecipeIngredient] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        amount = str(item.get("amount") or "").strip()
        if not amount and item.get("quantity") is not None:
            parts = [_format_number(item["quantity"])]
            unit = str(item.get("unit") or "").strip()
            if unit:
                parts.append(unit)
            amount = " ".join(parts)
        elif not amount:
            amount = str(item.get("unit") or "").strip()
        raw = " ".join(part for part in (amount, name) if part).strip()
        result.append(ExternalRecipeIngredient(name=name, amount=amount, raw=raw))
    return result


# Общий пул для сетевых запросов к переводчику: создаётся лениво, чтобы импорт
# модуля не плодил потоки. Благодаря нему у каждого запроса есть жёсткий таймаут.
_TRANSLATION_EXECUTOR: ThreadPoolExecutor | None = None
_TRANSLATION_EXECUTOR_LOCK = Lock()


def _translation_executor() -> ThreadPoolExecutor:
    """Возвращает общий пул потоков для сетевых запросов переводчика."""
    global _TRANSLATION_EXECUTOR
    if _TRANSLATION_EXECUTOR is None:
        with _TRANSLATION_EXECUTOR_LOCK:
            if _TRANSLATION_EXECUTOR is None:
                _TRANSLATION_EXECUTOR = ThreadPoolExecutor(
                    max_workers=TRANSLATION_PARALLEL_WORKERS,
                    thread_name_prefix="recipe-translate",
                )
    return _TRANSLATION_EXECUTOR


def _needs_translation(text: str) -> bool:
    """True, если в строке есть латиница — такую строку нужно перевести."""
    return any(char.isalpha() and char.isascii() for char in str(text or ""))


def _is_untranslated(source: str, translated: str) -> bool:
    """Строка осталась без перевода: результат пуст или совпал с оригиналом."""
    if not _needs_translation(source):
        return False
    result = str(translated or "").strip()
    return not result or result == str(source or "").strip()


def _mymemory_translate(text: str) -> str:
    """Один «сырой» сетевой вызов MyMemory через ``deep-translator``.

    MyMemory принимает не больше 500 символов, а на исчерпанную квоту отвечает
    текстом-предупреждением ``MYMEMORY WARNING...`` вместо перевода — такие
    ответы считаем ошибкой, чтобы сработал fallback на Google Translate.
    """
    from deep_translator import MyMemoryTranslator

    if len(text) >= MYMEMORY_MAX_CHARS:
        raise RuntimeError("text is too long for MyMemory")
    translated = MyMemoryTranslator(
        source=MYMEMORY_SOURCE, target=MYMEMORY_TARGET
    ).translate(text)
    result = str(translated or "").strip()
    if MYMEMORY_WARNING_MARKER in result.upper():
        raise RuntimeError("MyMemory quota exceeded")
    return result


def _google_translate(text: str) -> str:
    """Один «сырой» сетевой вызов Google Translate через ``deep-translator``."""
    from deep_translator import GoogleTranslator

    translated = GoogleTranslator(
        source=TRANSLATION_SOURCE, target=TRANSLATION_TARGET
    ).translate(text)
    return str(translated or "").strip()


def _translate_remote(text: str) -> str:
    """Переводит текст: сначала MyMemory, при сбое — Google Translate.

    ``deep-translator`` ходит в сеть через ``requests`` без таймаута, поэтому
    каждый вызов выполняется в общем пуле потоков и ждётся не дольше
    ``TRANSLATION_TIMEOUT`` секунд. Если оба переводчика недоступны, поднимаем
    последнюю ошибку — вызывающий код отдаст оригинал и не закэширует его.
    """
    errors: list[Exception] = []
    for translator in (_mymemory_translate, _google_translate):
        future = _translation_executor().submit(translator, text)
        try:
            translated = future.result(timeout=TRANSLATION_TIMEOUT)
        except FutureTimeoutError as error:
            # Запрос уже мог уйти в сеть: отменяем ожидание и больше его не ждём.
            future.cancel()
            logger.warning(
                "Recipe translation via %s timed out after %.1fs",
                translator.__name__,
                TRANSLATION_TIMEOUT,
            )
            errors.append(error)
            continue
        except Exception as error:  # noqa: BLE001 — пробуем следующий переводчик
            logger.warning(
                "Recipe translation via %s failed: %s", translator.__name__, error
            )
            errors.append(error)
            continue
        if translated:
            return translated
        errors.append(RuntimeError(f"{translator.__name__} returned empty text"))
    raise errors[-1] if errors else RuntimeError("no translator is available")


class TranslationUnavailable(RuntimeError):
    """Перевод не удался: текст остался английским и не должен кэшироваться."""


@lru_cache(maxsize=TRANSLATION_CACHE_SIZE)
def _translate_to_ru_cached(text: str) -> str:
    """Перевод строки: ``lru_cache`` запоминает только успешные результаты.

    Исключения ``lru_cache`` не кэширует, поэтому после сбоя переводчика
    следующая попытка снова сходит в сеть, а не вернёт сохранённый оригинал.
    """
    translated = _translate_remote(text)
    if not translated:
        raise TranslationUnavailable("translator returned empty text")
    return translated


def _translate_to_ru(text: str) -> str:
    """Переводит английский текст на русский (MyMemory -> Google Translate).

    Успешный перевод кэшируется по исходной строке. При таймауте или любой
    ошибке (нет сети, исчерпана квота и т.п.) возвращаем исходный текст, чтобы
    внешние рецепты продолжали отдаваться даже без доступа к переводчику.
    """
    source_text = str(text or "").strip()
    if not source_text:
        return ""
    # В строке нет латиницы (уже кириллица/цифры) — переводить нечего.
    if not _needs_translation(source_text):
        return source_text
    try:
        translated = _translate_to_ru_cached(source_text)
    except FutureTimeoutError:
        logger.warning(
            "Recipe translation timed out after %.1fs, returning source text",
            TRANSLATION_TIMEOUT,
        )
        return source_text
    except Exception as error:  # noqa: BLE001 — перевод не должен ломать выдачу рецептов
        logger.warning("Recipe translation failed, returning source text: %s", error)
        return source_text
    return translated or source_text


def _clear_translation_cache() -> None:
    """Сбрасывает кэш переводов строк и рецептов (используется в тестах)."""
    _translate_to_ru_cached.cache_clear()
    with _TRANSLATION_CACHE_LOCK:
        _TRANSLATED_RECIPES.clear()


def _split_translation_groups(indexes: list[int], lines: list[str]) -> list[list[int]]:
    """Делит строки на группы, каждая из которых проходит в лимит переводчика.

    Ограничение — ``TRANSLATION_BATCH_CHARS`` (420 символов): столько принимает
    MyMemory. В размер группы входит и разделитель ``\n|||\n`` между строками,
    поэтому склеенный запрос гарантированно короче 500 символов.
    """
    groups: list[list[int]] = []
    current: list[int] = []
    current_size = 0
    for index in indexes:
        line_size = len(lines[index]) + len(TRANSLATION_SEPARATOR)
        if current and current_size + line_size > TRANSLATION_BATCH_CHARS:
            groups.append(current)
            current, current_size = [], 0
        current.append(index)
        current_size += line_size
    if current:
        groups.append(current)
    return groups


def _split_long_text(text: str, limit: int = TRANSLATION_BATCH_CHARS) -> list[str]:
    """Режет слишком длинную строку на куски не длиннее ``limit`` символов.

    Один шаг приготовления может быть длиннее лимита MyMemory. Делим его по
    границам предложений (точка/восклицательный/вопросительный знак/точка с
    запятой), а если предложение всё ещё длинное — по последнему пробелу.
    """
    source = str(text or "").strip()
    if len(source) <= limit:
        return [source] if source else []

    chunks: list[str] = []
    remaining = source
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = max(
            window.rfind(". "),
            window.rfind("! "),
            window.rfind("? "),
            window.rfind("; "),
        )
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut < 1:
            # Ни пробела, ни знаков препинания — режем ровно по лимиту.
            cut = limit
        elif window[cut] in ".!?;":
            # Знак конца предложения оставляем в текущем куске.
            cut += 1
        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def _translate_group(indexes: list[int], source: list[str], result: list[str]) -> None:
    """Переводит группу строк одним запросом, склеивая их разделителем ``|||``.

    Если переводчик «съел» разделители, группа делится пополам: так вместо
    десятков построчных запросов получаем несколько (2–4) крупных. Если же
    перевод не удался целиком (переводчик недоступен), группу не дробим:
    иначе одна карточка превратилась бы в десятки сетевых запросов.
    """
    if not indexes:
        return
    if len(indexes) == 1:
        index = indexes[0]
        result[index] = _translate_to_ru(source[index]) or source[index]
        return

    joined = TRANSLATION_SEPARATOR.join(source[index] for index in indexes)
    translated_joined = _translate_to_ru(joined)
    if _is_untranslated(joined, translated_joined):
        # Переводчик не ответил — оставляем оригинал всей группы.
        for index in indexes:
            result[index] = source[index]
        return

    parts = [
        part.strip()
        for part in translated_joined.split(TRANSLATION_SEPARATOR_MARKER)
    ]
    if len(parts) == len(indexes):
        for position, index in enumerate(indexes):
            result[index] = parts[position] or source[index]
        return

    middle = len(indexes) // 2
    _translate_group(indexes[:middle], source, result)
    _translate_group(indexes[middle:], source, result)


def _translate_parts(parts: list[str]) -> list[str]:
    """Переводит части строк: делит их на батчи ≤420 символов и идёт параллельно.

    ``ThreadPoolExecutor`` здесь ключевой: полный рецепт распадается на 4–8
    батчей, и последовательный перевод занял бы в разы больше времени.
    Каждая группа пишет только в свои индексы ``result``, поэтому гонок нет.
    """
    if not parts:
        return []
    result = list(parts)
    groups = _split_translation_groups(list(range(len(parts))), parts)
    if not groups:
        return result
    if len(groups) == 1:
        _translate_group(groups[0], parts, result)
        return result

    workers = max(1, min(len(groups), TRANSLATION_BATCH_WORKERS))
    with ThreadPoolExecutor(
        max_workers=workers, thread_name_prefix="recipe-batch"
    ) as executor:
        # executor.map дожидается всех групп и сохраняет порядок обхода.
        list(executor.map(lambda group: _translate_group(group, parts, result), groups))
    return result


def _translate_batch(lines: list[str]) -> list[str]:
    """Переводит набор строк батчами не более ``TRANSLATION_BATCH_CHARS``.

    Полный рецепт (заголовок, описание, все шаги и ингредиенты) заметно
    длиннее лимита MyMemory в 500 символов. Поэтому:

    1. слишком длинные строки режутся на части (``_split_long_text``);
    2. части складываются в батчи по 420 символов;
    3. батчи переводятся параллельно через ``ThreadPoolExecutor``;
    4. переведённые части собираются обратно в исходные строки.

    Так каждый запрос к MyMemory проходит без fallback, и в модальном окне
    переведёнными оказываются и шаги, и все ингредиенты.
    """
    cleaned = [str(line or "").strip() for line in lines]
    if not any(cleaned):
        return cleaned

    parts: list[str] = []
    owners: list[int] = []
    for index, line in enumerate(cleaned):
        if not line:
            continue
        for part in _split_long_text(line):
            parts.append(part)
            owners.append(index)
    if not parts:
        return cleaned

    translated_parts = _translate_parts(parts)

    result = list(cleaned)
    buckets: dict[int, list[str]] = {}
    for owner, part in zip(owners, translated_parts):
        buckets.setdefault(owner, []).append(part)
    for owner, translated_line_parts in buckets.items():
        joined = " ".join(piece for piece in translated_line_parts if piece).strip()
        result[owner] = joined or cleaned[owner]
    return result


def _batch_translation_failed(source: list[str], translated: list[str]) -> bool:
    """True, если ни одна строка батча так и не была переведена.

    Такой рецепт не попадает в ``_TRANSLATED_RECIPES``: иначе английский
    оригинал «залип» бы в кэше до перезапуска сервера. Без кэша следующий
    запрос снова попытается перевести карточку.
    """
    pairs = [
        (source_line, translated_line)
        for source_line, translated_line in zip(source, translated)
        if _needs_translation(source_line)
    ]
    if not pairs:
        return False
    return all(
        _is_untranslated(source_line, translated_line)
        for source_line, translated_line in pairs
    )


TRANSLATED_FIELDS = tuple[str, str, list[str], list[ExternalRecipeIngredient]]


def _recipe_signature(
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> tuple[Any, ...]:
    """«Подпись» исходных полей: если она изменилась — перевод пересчитывается."""
    return (
        title,
        description,
        tuple(instructions),
        tuple((item.name, item.amount, item.raw) for item in ingredients),
    )


def _full_translation_lines(
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> list[str]:
    """Строки полного перевода (модальное окно): заголовок, описание, шаги, продукты.

    Количества и единицы («100 g», «2 tbsp») в запрос не попадают — их переводит
    локальный словарь ``_UNIT_TRANSLATIONS``.
    """
    lines = [title, description, *instructions]
    lines.extend(item.name for item in ingredients)
    return lines


def _preview_translation_lines(
    title: str,
    description: str,
    ingredients: list[ExternalRecipeIngredient],
) -> list[str]:
    """Строки перевода карточки списка: заголовок, описание и первые 5 продуктов.

    Шаги и «хвост» ингредиентов намеренно не переводим: карточке они не нужны,
    а длинные ``instructions`` — самая дорогая часть перевода.
    """
    lines = [title, description]
    lines.extend(item.name for item in ingredients[:PREVIEW_INGREDIENTS_LIMIT])
    return lines


def _cached_translation(
    raw_id: str, mode: str, signature: tuple[Any, ...]
) -> TRANSLATED_FIELDS | None:
    """Достаёт перевод нужного режима из общего кэша по ``raw_id``."""
    with _TRANSLATION_CACHE_LOCK:
        entry = _TRANSLATED_RECIPES.get(str(raw_id))
        cached = entry.get(mode) if entry else None
        if not cached or cached.get("signature") != signature:
            return None
        title = cached["title"]
        description = cached["description"]
        instructions = list(cached["instructions"])
        ingredients = list(cached["ingredients"])
    return (
        title,
        description,
        instructions,
        [ExternalRecipeIngredient(name=name, amount=amount, raw=raw) for name, amount, raw in ingredients],
    )


def _store_translation(
    raw_id: str, mode: str, signature: tuple[Any, ...], fields: TRANSLATED_FIELDS
) -> None:
    """Складывает перевод в общий кэш по ``raw_id`` (режимы не перетирают друг друга)."""
    title, description, instructions, ingredients = fields
    payload = {
        "signature": signature,
        "title": title,
        "description": description,
        "instructions": tuple(instructions),
        "ingredients": tuple((item.name, item.amount, item.raw) for item in ingredients),
    }
    key = str(raw_id)
    with _TRANSLATION_CACHE_LOCK:
        _TRANSLATED_RECIPES.setdefault(key, {})[mode] = payload
        while len(_TRANSLATED_RECIPES) > MAX_TRANSLATED_RECIPES:
            # Простейшая инвалидация: удаляем самый старый по порядку вставки ключ.
            oldest = next((name for name in _TRANSLATED_RECIPES if name != key), None)
            if oldest is None:
                break
            _TRANSLATED_RECIPES.pop(oldest, None)


def _apply_translation(
    translated: list[str],
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> TRANSLATED_FIELDS:
    """Собирает полный перевод рецепта из строк, полученных одним батчем."""

    def pick(position: int) -> str:
        if 0 <= position < len(translated):
            return translated[position]
        return ""

    translated_title = pick(0) or title
    translated_description = pick(1) or description
    translated_instructions = [
        pick(2 + offset) or instruction for offset, instruction in enumerate(instructions)
    ]

    cursor = 2 + len(instructions)
    translated_ingredients: list[ExternalRecipeIngredient] = []
    for item in ingredients:
        name = pick(cursor) or item.name
        cursor += 1
        amount = _localize_amount(item.amount)
        raw = " ".join(part for part in (amount, name) if part).strip() or item.raw
        translated_ingredients.append(
            ExternalRecipeIngredient(name=name, amount=amount, raw=raw)
        )

    return (
        translated_title,
        translated_description,
        translated_instructions,
        translated_ingredients,
    )


def _apply_preview_translation(
    translated: list[str],
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> TRANSLATED_FIELDS:
    """Собирает карточку списка: переводятся только первые 5 ингредиентов.

    Шаги и остальные ингредиенты отдаются в оригинале: их переведёт детальный
    просмотр, когда пользователь откроет модальное окно.
    """

    def pick(position: int) -> str:
        if 0 <= position < len(translated):
            return translated[position]
        return ""

    translated_ingredients: list[ExternalRecipeIngredient] = []
    for index, item in enumerate(ingredients):
        name = item.name
        if index < PREVIEW_INGREDIENTS_LIMIT:
            name = pick(2 + index) or item.name
        amount = _localize_amount(item.amount)
        raw = " ".join(part for part in (amount, name) if part).strip() or item.raw
        translated_ingredients.append(
            ExternalRecipeIngredient(name=name, amount=amount, raw=raw)
        )

    return (
        pick(0) or title,
        pick(1) or description,
        list(instructions),
        translated_ingredients,
    )


def _translate_recipe_fields(
    raw_id: str,
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> TRANSLATED_FIELDS:
    """Переводит рецепт целиком для модального окна (полный кэш по ``raw_id``)."""
    signature = _recipe_signature(title, description, instructions, ingredients)
    cached = _cached_translation(raw_id, TRANSLATION_MODE_FULL, signature)
    if cached is not None:
        return cached

    source_lines = _full_translation_lines(
        title, description, instructions, ingredients
    )
    translated = _translate_batch(source_lines)
    fields = _apply_translation(translated, title, description, instructions, ingredients)
    if not _batch_translation_failed(source_lines, translated):
        _store_translation(raw_id, TRANSLATION_MODE_FULL, signature, fields)
    return fields


def _translate_recipe_preview(
    raw_id: str,
    title: str,
    description: str,
    instructions: list[str],
    ingredients: list[ExternalRecipeIngredient],
) -> TRANSLATED_FIELDS:
    """Переводит только карточку списка (title, description, 5 ингредиентов).

    Результат кэшируется по ``raw_id`` отдельно от полного перевода. Если рецепт
    уже открывали в модальном окне, берём готовый полный перевод — тогда запрос
    к переводчику не нужен вовсе.
    """
    signature = _recipe_signature(title, description, instructions, ingredients)
    cached = _cached_translation(raw_id, TRANSLATION_MODE_PREVIEW, signature)
    if cached is None:
        cached = _cached_translation(raw_id, TRANSLATION_MODE_FULL, signature)
    if cached is not None:
        return cached

    source_lines = _preview_translation_lines(title, description, ingredients)
    translated = _translate_batch(source_lines)
    fields = _apply_preview_translation(
        translated, title, description, instructions, ingredients
    )
    if not _batch_translation_failed(source_lines, translated):
        _store_translation(raw_id, TRANSLATION_MODE_PREVIEW, signature, fields)
    return fields


def _prepare_recipe(raw: Any) -> dict[str, Any] | None:
    """Извлекает из «сырого» рецепта поля, которые нужно перевести."""
    if not isinstance(raw, dict):
        return None
    raw_id = raw.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        return None
    title = str(raw.get("name") or raw.get("title") or "").strip()
    if not title:
        return None

    source_url = str(raw.get("source_url") or "").strip()
    if not source_url:
        source_url = f"{_base_url()}/recipes/{raw_id}"

    return {
        "raw_id": str(raw_id),
        "title": title,
        "description": str(raw.get("description") or "").strip(),
        "instructions": _map_instructions(raw.get("instructions")),
        "ingredients": _map_ingredients(raw.get("ingredients")),
        "source_url": source_url,
    }


def _build_recipe(prepared: dict[str, Any], fields: TRANSLATED_FIELDS) -> ExternalRecipe:
    title, description, instructions, ingredients = fields
    return ExternalRecipe(
        id=f"ext_{prepared['raw_id']}",
        title=title,
        description=description,
        source="recipeapi",
        is_external=True,
        source_url=prepared["source_url"],
        instructions=instructions,
        ingredients=ingredients,
    )


def _map_recipe(raw: Any) -> ExternalRecipe | None:
    """Приводит «сырой» рецепт RecipeAPI.io к нашей схеме ExternalRecipe.

    Используется для детального просмотра: переводится весь рецепт целиком
    (все шаги и все ингредиенты) с кэшем полного перевода по ``raw_id``.
    """
    prepared = _prepare_recipe(raw)
    if prepared is None:
        return None
    fields = _translate_recipe_fields(
        prepared["raw_id"],
        prepared["title"],
        prepared["description"],
        prepared["instructions"],
        prepared["ingredients"],
    )
    return _build_recipe(prepared, fields)


def _map_recipe_preview(prepared: dict[str, Any]) -> ExternalRecipe:
    """Маппит карточку списка: title, description и первые 5 ингредиентов."""
    fields = _translate_recipe_preview(
        prepared["raw_id"],
        prepared["title"],
        prepared["description"],
        prepared["instructions"],
        prepared["ingredients"],
    )
    return _build_recipe(prepared, fields)


def _map_recipes(raws: list[Any]) -> list[ExternalRecipe]:
    """Маппит пачку рецептов для карточек списка — перевод параллельный.

    Каждая карточка переводится в отдельном потоке
    (``ThreadPoolExecutor(max_workers=10)``), поэтому 10 карточек переводятся
    одновременно за ~1–1.5 секунды, а не по очереди. Уже переведённые рецепты
    берутся из общего кэша по ``raw_id`` и не тратят ни одного запроса.
    """
    prepared_list = [prepared for prepared in (_prepare_recipe(raw) for raw in raws) if prepared]
    if not prepared_list:
        return []
    if len(prepared_list) == 1:
        return [_map_recipe_preview(prepared_list[0])]

    with ThreadPoolExecutor(max_workers=TRANSLATION_PARALLEL_WORKERS) as executor:
        # executor.map сохраняет порядок исходной пачки рецептов.
        return list(executor.map(_map_recipe_preview, prepared_list))


# === request ===


def _extract_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        return [data]
    if isinstance(payload, dict) and ("id" in payload or "name" in payload):
        return [payload]
    return []


def _extract_single(payload: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                return item
        return None
    if "id" in payload or "name" in payload:
        return payload
    return None


def _error_payload(response: httpx.Response) -> tuple[str, str]:
    try:
        body = response.json()
    except ValueError:
        return "", ""
    if not isinstance(body, dict):
        return "", ""
    error = body.get("error")
    if isinstance(error, dict):
        return str(error.get("code") or ""), str(error.get("message") or "")
    if isinstance(error, str):
        return "", error
    return "", ""


def _raise_for_upstream(response: httpx.Response, context: str) -> None:
    status_code = int(response.status_code)
    code, message = _error_payload(response)
    if not message:
        message = "upstream service error" if status_code >= 500 else f"HTTP {status_code}"
    message = message.rstrip(".")
    code_part = f" [{code}]" if code else ""

    if status_code in (401, 402, 403):
        raise HTTPException(
            status_code=502,
            detail=(
                f"RecipeAPI.io rejected the request ({status_code}{code_part}): {message}. "
                "Check RECIPEAPI_KEY and your RecipeAPI.io subscription plan."
            ),
        )
    if status_code == 404:
        raise HTTPException(
            status_code=404,
            detail=f"RecipeAPI.io resource not found{code_part}: {message}",
        )
    if status_code == 429:
        raise HTTPException(
            status_code=429,
            detail=f"RecipeAPI.io rate limit exceeded{code_part}: {message}. Please retry shortly.",
        )
    if status_code == 422:
        our_status = 404 if code == "NO_RECIPE_FOUND" else 400
        raise HTTPException(
            status_code=our_status,
            detail=f"RecipeAPI.io rejected the parameters{code_part}: {message}",
        )
    raise HTTPException(
        status_code=502,
        detail=f"RecipeAPI.io error during {context} ({status_code}{code_part}): {message}",
    )


# === кэш ответов на диске ===


def _cache_path() -> Path:
    """Путь к файлу кэша ответов RecipeAPI.io (подменяется в тестах)."""
    return Path(RECIPEAPI_CACHE_FILE)


def _response_cache_key(path: str, params: dict[str, Any] | None) -> str:
    """Ключ кэша: путь запроса плюс отсортированные параметры."""
    return json.dumps(
        {"path": path, "params": params or {}},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def _read_cache_file() -> dict[str, dict[str, Any]]:
    """Читает файл кэша; битый или отсутствующий файл считается пустым."""
    path = _cache_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as error:
        logger.warning("Could not read RecipeAPI.io cache %s: %s", path, error)
        return {}
    try:
        stored = json.loads(raw)
    except ValueError:
        logger.warning("RecipeAPI.io cache %s is corrupted, ignoring it", path)
        return {}
    entries = stored.get("entries") if isinstance(stored, dict) else None
    if not isinstance(entries, dict):
        return {}
    return {key: value for key, value in entries.items() if isinstance(value, dict)}


def _is_cache_entry_fresh(entry: dict[str, Any], now: float) -> bool:
    """True, если запись моложе ``RECIPEAPI_CACHE_TTL`` и содержит ответ."""
    try:
        stored_at = float(entry.get("stored_at") or 0)
    except (TypeError, ValueError):
        return False
    return (
        0 <= now - stored_at < RECIPEAPI_CACHE_TTL
        and isinstance(entry.get("payload"), dict)
    )


def _prune_response_cache(
    entries: dict[str, dict[str, Any]], now: float
) -> dict[str, dict[str, Any]]:
    """Выкидывает просроченные записи и ограничивает размер файла."""
    fresh = {
        key: value
        for key, value in entries.items()
        if isinstance(value, dict) and _is_cache_entry_fresh(value, now)
    }
    if len(fresh) <= RECIPEAPI_CACHE_MAX_ENTRIES:
        return fresh
    newest = sorted(
        fresh.items(),
        key=lambda item: float(item[1].get("stored_at") or 0),
        reverse=True,
    )
    return dict(newest[:RECIPEAPI_CACHE_MAX_ENTRIES])


def _write_cache_file(entries: dict[str, dict[str, Any]]) -> None:
    """Атомарно пишет кэш на диск; ошибки записи не ломают выдачу рецептов."""
    path = _cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.tmp")
        tmp_path.write_text(
            json.dumps({"version": 1, "entries": entries}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, path)
    except OSError as error:
        logger.warning("Could not write RecipeAPI.io cache %s: %s", path, error)


def _ensure_response_cache_loaded() -> None:
    """Ленивая загрузка кэша с диска (вызывается под ``_RESPONSE_CACHE_LOCK``)."""
    global _RESPONSE_CACHE_LOADED
    if _RESPONSE_CACHE_LOADED:
        return
    _RESPONSE_CACHE.update(_read_cache_file())
    _RESPONSE_CACHE_LOADED = True


def _cached_response(
    path: str, params: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Возвращает свежий ответ из кэша или ``None``."""
    key = _response_cache_key(path, params)
    now = time.time()
    with _RESPONSE_CACHE_LOCK:
        _ensure_response_cache_loaded()
        entry = _RESPONSE_CACHE.get(key)
        if not isinstance(entry, dict) or not _is_cache_entry_fresh(entry, now):
            _RESPONSE_CACHE.pop(key, None)
            return None
        payload = entry.get("payload")
        return payload if isinstance(payload, dict) else None


def _store_response(
    path: str, params: dict[str, Any] | None, payload: dict[str, Any]
) -> None:
    """Складывает сырой ответ в кэш и сохраняет его в ``.recipeapi_cache.json``."""
    key = _response_cache_key(path, params)
    now = time.time()
    with _RESPONSE_CACHE_LOCK:
        _ensure_response_cache_loaded()
        # Перечитываем файл, чтобы не потерять записи других процессов.
        merged = _read_cache_file()
        merged.update(_RESPONSE_CACHE)
        merged[key] = {"stored_at": now, "payload": payload}
        merged = _prune_response_cache(merged, now)
        _RESPONSE_CACHE.clear()
        _RESPONSE_CACHE.update(merged)
        _write_cache_file(merged)


def _reset_response_cache() -> None:
    """Сбрасывает кэш ответов в памяти (тесты, смена файла кэша)."""
    global _RESPONSE_CACHE_LOADED
    with _RESPONSE_CACHE_LOCK:
        _RESPONSE_CACHE.clear()
        _RESPONSE_CACHE_LOADED = False


def _request(
    path: str,
    params: dict[str, Any] | None = None,
    *,
    context: str,
    use_cache: bool = True,
) -> dict[str, Any]:
    """GET-запрос к RecipeAPI.io с кэшем сырых ответов на 24 часа.

    Кэш экономит месячную квоту (500 запросов): повторный запрос той же
    страницы или рецепта отдаётся из ``backend/.recipeapi_cache.json``.
    """
    if use_cache:
        cached = _cached_response(path, params)
        if cached is not None:
            logger.debug("RecipeAPI.io cache hit for %s %s", path, params)
            return cached

    url = f"{_base_url()}{path}"
    try:
        with _new_client() as client:
            response = client.get(url, params=params or None)
    except httpx.TimeoutException as error:
        raise HTTPException(
            status_code=504,
            detail=f"RecipeAPI.io did not respond in time during {context}. Please retry.",
        ) from error
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Could not reach RecipeAPI.io during {context}: {error}",
        ) from error

    if response.status_code >= 400:
        _raise_for_upstream(response, context)

    try:
        payload = response.json()
    except ValueError as error:
        raise HTTPException(
            status_code=502,
            detail=f"RecipeAPI.io returned invalid JSON during {context}.",
        ) from error
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=502,
            detail=f"Unexpected RecipeAPI.io response envelope during {context}.",
        )
    if use_cache:
        _store_response(path, params, payload)
    return payload


# === public ===


def _extract_last_page(payload: dict[str, Any]) -> int:
    """Достаёт номер последней страницы из ``meta`` (поддерживает разные формы)."""
    if not isinstance(payload, dict):
        return 1

    candidates: list[Any] = [payload.get("meta"), payload]
    meta = payload.get("meta")
    if isinstance(meta, dict):
        candidates.append(meta.get("pagination"))

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        for key in ("last_page", "lastPage", "total_pages", "totalPages"):
            value = candidate.get(key)
            try:
                page = int(value)
            except (TypeError, ValueError):
                continue
            if page >= 1:
                return page
    return 1


def _mock_mapped_recipes() -> list[tuple[dict[str, Any], ExternalRecipe]]:
    """MOCK_RECIPES, прогнанные через маппер карточек списка (быстрый перевод)."""
    by_id = {recipe.id: recipe for recipe in _map_recipes(list(MOCK_RECIPES))}
    pairs: list[tuple[dict[str, Any], ExternalRecipe]] = []
    for raw in MOCK_RECIPES:
        mapped = by_id.get(f"ext_{raw.get('id')}")
        if mapped is not None:
            pairs.append((raw, mapped))
    return pairs


def _mock_search(
    *, q: str | None = None, cuisine: str | None = None, meal_type: str | None = None
) -> list[ExternalRecipe]:
    text = str(q or "").strip().lower()
    cuisine_filter = _normalise_filter(cuisine, _ALLOWED_CUISINES, _CUISINE_ALIASES)
    meal_filter = _normalise_filter(meal_type, _ALLOWED_MEAL_TYPES, _MEAL_TYPE_ALIASES)
    results: list[ExternalRecipe] = []
    for raw, mapped in _mock_mapped_recipes():
        if text and text not in mapped.title.lower():
            continue
        if cuisine_filter and str(raw.get("cuisine") or "").lower() != cuisine_filter:
            continue
        if meal_filter and str(raw.get("meal_type") or "").lower() != meal_filter:
            continue
        results.append(mapped)
    return results


def _mock_by_id(raw_id: str) -> ExternalRecipe | None:
    """Детали mock-рецепта: переводим только найденный рецепт и целиком."""
    target = raw_id.strip().lower()
    for raw in MOCK_RECIPES:
        if str(raw.get("id") or "").lower() == target:
            return _map_recipe(raw)
    return None


def _mock_random(limit: int) -> list[ExternalRecipe]:
    recipes = [mapped for _, mapped in _mock_mapped_recipes()]
    if limit >= len(recipes):
        shuffled = recipes[:]
        random_module.shuffle(shuffled)
        return shuffled
    return random_module.sample(recipes, limit)


def search_external_recipes(
    *,
    q: str | None = None,
    ingredients: str | None = None,
    page: int = 1,
    per_page: int = DEFAULT_PER_PAGE,
    cuisine: str | None = None,
    meal_type: str | None = None,
    randomize: bool = False,
) -> list[ExternalRecipe]:
    """Поиск/список рецептов через ``GET /recipes`` (только Free-параметры).

    При ``randomize=True`` возвращает свежую случайную подборку из ``per_page``
    рецептов по выбранным фильтрам (страница выбирается наугад, результат
    перемешивается). Карточки переводятся параллельно, и только ``title``,
    ``description`` и первые 5 ингредиентов — модальное окно дочитает рецепт.
    """
    if not is_recipeapi_configured():
        mocked = _mock_search(q=q, cuisine=cuisine, meal_type=meal_type)
        if randomize:
            mocked = list(mocked)
            random_module.shuffle(mocked)
        return mocked

    params: dict[str, Any] = {"per_page": _clamp_per_page(per_page)}
    search = str(q or "").strip()
    if search:
        params["search"] = search
    ingredient_text = str(ingredients or "").strip()
    if ingredient_text:
        params["ingredients"] = ingredient_text

    normalised_cuisine = _normalise_filter(cuisine, _ALLOWED_CUISINES, _CUISINE_ALIASES)
    if normalised_cuisine:
        params["cuisine"] = normalised_cuisine
    normalised_meal = _normalise_filter(meal_type, _ALLOWED_MEAL_TYPES, _MEAL_TYPE_ALIASES)
    if normalised_meal:
        params["meal_type"] = normalised_meal

    def fetch(page_number: int) -> dict[str, Any]:
        # lang / servings / units намеренно не передаём: на Free-тарифе это 402.
        request_params = dict(params, page=max(1, page_number))
        return _request("/recipes", request_params, context="recipe search")

    if not randomize:
        try:
            requested_page = max(1, int(page))
        except (TypeError, ValueError):
            requested_page = 1
        return _map_recipes(_extract_items(fetch(requested_page)))

    has_filters = bool(search or ingredient_text or normalised_cuisine or normalised_meal)
    raws: list[dict[str, Any]] = []

    if has_filters:
        # Сначала узнаём размер выдачи по фильтрам, потом берём случайную страницу.
        payload = fetch(1)
        raws = _extract_items(payload)
        last_page = _extract_last_page(payload)
        if last_page > 1:
            random_page = random_module.randint(1, min(last_page, RANDOM_PAGE_MAX_FILTERED))
            if random_page != 1:
                random_raws = _extract_items(fetch(random_page))
                # Пустая случайная страница — оставляем результаты с первой.
                if random_raws:
                    raws = random_raws
    else:
        random_page = random_module.randint(1, RANDOM_PAGE_MAX_UNFILTERED)
        raws = _extract_items(fetch(random_page))
        if not raws and random_page != 1:
            # Случайная страница оказалась за пределами каталога — берём первую.
            raws = _extract_items(fetch(1))

    recipes = _map_recipes(raws)
    random_module.shuffle(recipes)
    return recipes


def _strip_external_prefix(recipe_id: str) -> str:
    text = str(recipe_id or "").strip()
    if text[:4].lower() == "ext_":
        text = text[4:].strip()
    return text


def get_external_recipe(recipe_id: str) -> ExternalRecipe:
    """Детали рецепта через ``GET /recipes/{raw_id}`` (префикс ``ext_`` снимается).

    В отличие от карточки списка рецепт переводится целиком — все шаги
    ``instructions`` и все ингредиенты. Полный перевод кэшируется по ``raw_id``,
    поэтому повторное открытие модального окна не тратит запросы к переводчику.
    """
    raw_id = _strip_external_prefix(recipe_id)
    if not raw_id:
        raise HTTPException(status_code=404, detail="External recipe id is empty.")

    if not is_recipeapi_configured():
        mocked = _mock_by_id(raw_id)
        if mocked is not None:
            return mocked
        raise HTTPException(status_code=404, detail=f"External recipe '{recipe_id}' not found.")

    if not raw_id.isdigit():
        raise HTTPException(status_code=404, detail=f"External recipe '{recipe_id}' not found.")

    payload = _request(f"/recipes/{raw_id}", None, context="recipe details")
    recipe = _map_recipe(_extract_single(payload))
    if recipe is None:
        raise HTTPException(
            status_code=502,
            detail="Unexpected RecipeAPI.io response: recipe payload is missing required fields.",
        )
    return recipe


def get_random_external_recipes(limit: int = 5) -> list[ExternalRecipe]:
    """Собирает до ``limit`` случайных рецептов за один запрос к списку.

    ``GET /recipes/random`` отдаёт ровно один рецепт, поэтому 5 карточек — это
    5 последовательных запросов (медленно и с риском rate limit). Вместо этого
    берём случайную страницу ``GET /recipes`` и перемешиваем результат локально.
    """
    try:
        wanted = int(limit)
    except (TypeError, ValueError):
        wanted = 5
    wanted = max(1, min(wanted, MAX_PER_PAGE))

    if not is_recipeapi_configured():
        return _mock_random(wanted)

    per_page = _clamp_per_page(max(wanted, MIN_RANDOM_PER_PAGE))
    page = random_module.randint(1, RANDOM_PAGE_MAX)
    payload = _request(
        "/recipes",
        {"page": page, "per_page": per_page},
        context="random recipes",
    )
    raws = _extract_items(payload)
    if not raws and page != 1:
        # Случайная страница оказалась за пределами каталога — берём первую.
        payload = _request(
            "/recipes",
            {"page": 1, "per_page": per_page},
            context="random recipes",
        )
        raws = _extract_items(payload)

    unique: dict[str, ExternalRecipe] = {}
    for mapped in _map_recipes(raws):
        unique.setdefault(mapped.id, mapped)

    if not unique:
        raise HTTPException(status_code=404, detail="RecipeAPI.io did not return any random recipe.")

    recipes = list(unique.values())
    random_module.shuffle(recipes)
    return recipes[:wanted]





