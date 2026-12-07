"""Тесты батчевого перевода внешних рецептов.

MyMemory принимает тексты короче 500 символов, поэтому полный рецепт должен
уходить в переводчик батчами не длиннее ``TRANSLATION_BATCH_CHARS`` (420),
причём батчи одного рецепта переводятся параллельно.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from app.services import recipeapi

BATCH_LIMIT = recipeapi.TRANSLATION_BATCH_CHARS

FULL_RECIPE: dict[str, Any] = {
    "id": 4242,
    "name": "Lemon Herb Chicken",
    "description": "Pan-seared chicken with lemon and Mediterranean herbs.",
    "instructions": [
        "Mix lemon juice with chopped herbs and olive oil.",
        "Sear the chicken until golden on both sides.",
        "Bake for twenty minutes and serve warm.",
    ],
    "ingredients": [
        {"name": "Chicken breast", "quantity": 2, "unit": "piece"},
        {"name": "Lemon", "quantity": 1, "unit": "piece"},
        {"name": "Olive oil", "quantity": 2, "unit": "tbsp"},
        {"name": "Dried oregano", "quantity": 1, "unit": "tsp"},
    ],
}


@pytest.fixture(autouse=True)
def isolated_translation_cache():
    recipeapi._clear_translation_cache()
    yield
    recipeapi._clear_translation_cache()


def make_long_text(label: str, length: int = 320) -> str:
    """Строка ровно ``length`` символов, начинающаяся с ``label``."""
    padding = "very tasty and delicious " * ((length // 26) + 2)
    text = f"{label} {padding}"[:length]
    return text.rstrip()


def has_latin(text: str) -> bool:
    return any(char.isalpha() and char.isascii() for char in str(text))


def test_batch_limit_is_below_mymemory_limit() -> None:
    assert BATCH_LIMIT == 420
    assert BATCH_LIMIT < recipeapi.MYMEMORY_MAX_CHARS


def test_long_recipe_is_split_into_batches_under_420_chars(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace("Step", "Шаг")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)

    lines = [make_long_text(f"Step {index}", 320) for index in range(1, 9)]
    translated = recipeapi._translate_batch(lines)

    # Восемь строк по 320 символов не влезают в один батч.
    assert len(calls) > 1
    assert all(len(call) <= BATCH_LIMIT for call in calls)
    assert len(translated) == len(lines)
    assert all(line.startswith("Шаг") for line in translated)


def test_batches_are_translated_in_parallel(monkeypatch) -> None:
    threads: list[str] = []
    lock = threading.Lock()

    def slow_translate(text: str) -> str:
        with lock:
            threads.append(threading.current_thread().name)
        time.sleep(0.15)
        return f"перевод {text[-10:]}"

    monkeypatch.setattr(recipeapi, "_translate_to_ru", slow_translate)

    lines = [make_long_text(f"Step {index}", 320) for index in range(1, 9)]
    started = time.perf_counter()
    translated = recipeapi._translate_batch(lines)
    elapsed = time.perf_counter() - started

    assert len(translated) == len(lines)
    # Батчи обрабатывались разными потоками пула, а не по очереди.
    assert len(set(threads)) > 1
    # Последовательно 8 запросов заняли бы >= 1.2 c.
    assert elapsed < 0.9


def test_full_mode_translates_title_description_steps_and_ingredients(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        # Заменяем каждую латинскую букву — так видно, что переведено всё.
        return "".join("я" if char.isalpha() and char.isascii() else char for char in text)

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)

    recipe = recipeapi._map_recipe(FULL_RECIPE)

    assert recipe is not None
    assert recipe.id == "ext_4242"
    assert not has_latin(recipe.title)
    assert not has_latin(recipe.description)
    assert len(recipe.instructions) == len(FULL_RECIPE["instructions"])
    assert all(not has_latin(step) for step in recipe.instructions)
    assert len(recipe.ingredients) == len(FULL_RECIPE["ingredients"])
    assert all(not has_latin(item.name) for item in recipe.ingredients)
    # Все шаги попали в запрос к переводчику.
    joined_calls = " ".join(calls)
    for step in FULL_RECIPE["instructions"]:
        assert step in joined_calls

    # Полный перевод закэширован по raw_id: повтор не тратит запросы.
    calls.clear()
    again = recipeapi._map_recipe(FULL_RECIPE)
    assert again is not None
    assert calls == []
    assert again.instructions == recipe.instructions
    assert recipeapi.TRANSLATION_MODE_FULL in recipeapi._TRANSLATED_RECIPES["4242"]


def test_long_recipe_needs_several_batches_and_is_cached(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return "".join("я" if char.isalpha() and char.isascii() else char for char in text)

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)

    raw: dict[str, Any] = {
        "id": 777001,
        "name": "Very Long Braised Lamb Shoulder",
        "description": "A slow-cooked lamb shoulder with aromatic spices.",
        "instructions": [make_long_text(f"Step {index}", 400) for index in range(1, 7)],
        "ingredients": [
            {"name": f"Ingredient {index}", "quantity": index, "unit": "g"}
            for index in range(1, 7)
        ],
    }

    recipe = recipeapi._map_recipe(raw)

    assert recipe is not None
    assert len(calls) > 1
    assert all(len(call) <= BATCH_LIMIT for call in calls)
    assert all(not has_latin(step) for step in recipe.instructions)
    assert all(not has_latin(item.name) for item in recipe.ingredients)

    calls.clear()
    recipeapi._map_recipe(raw)
    assert calls == []


def test_single_long_instruction_is_split_into_chunks(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace("Simmer", "Тушить")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)

    long_step = make_long_text("Simmer the soup with vegetables", 1000)
    chunks = recipeapi._split_long_text(long_step)
    assert len(chunks) > 1
    assert all(len(chunk) <= BATCH_LIMIT for chunk in chunks)

    translated = recipeapi._translate_batch([long_step])

    assert len(translated) == 1
    assert translated[0].startswith("Тушить")
    assert len(calls) > 1
    assert all(len(call) <= BATCH_LIMIT for call in calls)


def test_empty_lines_are_kept_as_is(monkeypatch) -> None:
    calls: list[str] = []

    monkeypatch.setattr(
        recipeapi, "_translate_to_ru", lambda text: calls.append(text) or "перевод"
    )

    assert recipeapi._translate_batch([]) == []
    assert recipeapi._translate_batch(["", "  "]) == ["", ""]
    assert calls == []
