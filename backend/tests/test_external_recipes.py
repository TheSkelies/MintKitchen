import json
import threading
import time
from typing import Any

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.schemas import ExternalRecipe
from app.services import recipeapi

API_BASE = "https://recipeapi.io/api/v1"

# Оригинальная (незамоканная) функция перевода — для проверки fallback в тестах.
REAL_TRANSLATE_TO_RU = recipeapi._translate_to_ru

SAMPLE_RECIPE: dict[str, Any] = {
    "id": 11384,
    "name": "Aab Gosht (Kashmiri Milk-braised Lamb)",
    "description": "A Kashmiri lamb dish gently simmered in milk with whole spices.",
    "difficulty": "medium",
    "meal_type": "main",
    "cuisine": "indian",
    "servings": 4,
    "prep_time": 20,
    "cook_time": 92,
    "instructions": [
        "Cut the lamb into large pieces.",
        "Simmer with spices until tender.",
        "",
    ],
    "ingredients": [
        {"id": 8, "name": "Cheddar cheese", "category": "dairy", "quantity": 100, "unit": "g"},
        {"id": 58, "name": "Chili powder", "category": "spice", "quantity": 1, "unit": "tsp"},
        {"name": "Salt", "category": "condiment", "quantity": 0.5, "unit": "tsp"},
    ],
}


def make_recipe(raw_id: Any, name: str) -> dict[str, Any]:
    return {
        "id": raw_id,
        "name": name,
        "description": f"Description for {name}",
        "instructions": [f"Cook {name} step 1.", f"Cook {name} step 2."],
        "ingredients": [{"name": "Salt", "quantity": 1, "unit": "tsp"}],
    }


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        *,
        json_error: bool = False,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error
        self.text = "" if payload is None else str(payload)

    def json(self) -> Any:
        if self._json_error:
            raise ValueError("invalid json")
        return self._payload


class FakeClient:
    """Мини-двойник httpx.Client: возвращает заранее заданные ответы."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append({"url": url, "params": params})
        if not self._responses:
            raise AssertionError(f"Unexpected extra request: {url} params={params}")
        return self._responses.pop(0)


def patch_client(monkeypatch: pytest.MonkeyPatch, responses: list[Any]) -> FakeClient:
    fake = FakeClient(responses)
    monkeypatch.setattr(recipeapi, "_new_client", lambda: fake)
    return fake


@pytest.fixture()
def configured(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(
        recipeapi,
        "get_settings",
        lambda: Settings(_env_file=None, recipeapi_key="test-key"),
    )
    return "test-key"


@pytest.fixture()
def unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        recipeapi,
        "get_settings",
        lambda: Settings(_env_file=None, recipeapi_key=""),
    )


@pytest.fixture()
def client() -> TestClient:
    # Без `with`, чтобы не запускать startup (create_tables к реальной БД).
    return TestClient(app)


@pytest.fixture(autouse=True)
def no_network_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Тесты не должны ходить в переводчики: возвращаем текст как есть."""
    monkeypatch.setattr(recipeapi, "_translate_to_ru", lambda text: str(text or ""))
    recipeapi._clear_translation_cache()
    yield
    recipeapi._clear_translation_cache()


@pytest.fixture(autouse=True)
def isolated_recipeapi_cache(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Кэш ответов RecipeAPI.io живёт в tmp-файле и не протекает между тестами."""
    monkeypatch.setattr(
        recipeapi, "RECIPEAPI_CACHE_FILE", tmp_path / ".recipeapi_cache.json"
    )
    recipeapi._reset_response_cache()
    yield
    recipeapi._reset_response_cache()


# === mapping tests ===


def test_search_maps_data_envelope_and_name(monkeypatch, configured) -> None:
    patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": [SAMPLE_RECIPE], "meta": {"language": "en"}})],
    )

    recipes = recipeapi.search_external_recipes(q="lamb")

    assert len(recipes) == 1
    recipe = recipes[0]
    assert isinstance(recipe, ExternalRecipe)
    assert recipe.id == "ext_11384"
    assert recipe.title == SAMPLE_RECIPE["name"]
    assert recipe.description == SAMPLE_RECIPE["description"]
    assert recipe.source == "recipeapi"
    assert recipe.is_external is True
    assert recipe.source_url == f"{API_BASE}/recipes/11384"
    assert recipe.instructions == [
        "Cut the lamb into large pieces.",
        "Simmer with spices until tender.",
    ]
    assert [(i.name, i.amount, i.raw) for i in recipe.ingredients] == [
        ("Cheddar cheese", "100 г", "100 г Cheddar cheese"),
        ("Chili powder", "1 ч. л.", "1 ч. л. Chili powder"),
        ("Salt", "0.5 ч. л.", "0.5 ч. л. Salt"),
    ]


def test_map_recipe_translates_whole_recipe_in_one_request_and_caches(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace("Cheddar cheese", "Чеддер").replace(
            "Simmer with spices until tender.", "Тушить со специями до мягкости."
        )

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    first = recipeapi._map_recipe(SAMPLE_RECIPE)
    second = recipeapi._map_recipe(SAMPLE_RECIPE)

    assert first is not None and second is not None
    # Весь рецепт (название, описание, шаги, ингредиенты) — один запрос.
    assert len(calls) == 1
    assert "|||" in calls[0]
    assert first.title == SAMPLE_RECIPE["name"]
    assert first.ingredients[0].name == "Чеддер"
    assert first.instructions[1] == "Тушить со специями до мягкости."
    # Повторный маппинг того же raw_id берётся из кэша.
    assert second.ingredients[0].name == first.ingredients[0].name
    assert len(calls) == 1


def test_map_recipes_translates_card_fields_in_parallel(monkeypatch) -> None:
    calls: list[str] = []
    threads: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        threads.append(threading.current_thread().name)
        return text.replace("Recipe", "Рецепт")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 11)]
    recipes = recipeapi._map_recipes(raws)

    assert len(recipes) == 10
    # По одному запросу на карточку: 10 карточек = 10 запросов.
    assert len(calls) == 10
    # Шаги приготовления в запрос карточки не попадают — их переводит модальное окно.
    assert all("Cook" not in call for call in calls)
    # Запросы уходят одновременно из разных потоков пула.
    assert len(set(threads)) > 1
    assert all(recipe.title.startswith("Рецепт") for recipe in recipes)
    # Шаги карточки остаются оригинальными.
    assert recipes[0].instructions == ["Cook Recipe 1 step 1.", "Cook Recipe 1 step 2."]

    # Повторный запрос той же пачки — полностью из кэша по raw_id.
    calls.clear()
    again = recipeapi._map_recipes(raws)
    assert calls == []
    assert [recipe.id for recipe in again] == [recipe.id for recipe in recipes]


def test_map_recipes_translates_cards_concurrently(monkeypatch) -> None:
    """10 карточек переводятся параллельно, а не по очереди."""

    def fake_translate(text: str) -> str:
        time.sleep(0.1)
        return text

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 11)]
    started = time.perf_counter()
    recipes = recipeapi._map_recipes(raws)
    elapsed = time.perf_counter() - started

    assert len(recipes) == 10
    # Последовательно 10 карточек заняли бы >= 1.0 c.
    assert elapsed < 0.8


def test_map_recipes_translates_only_first_five_ingredients(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace("Ingredient", "Ингредиент")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    raw: dict[str, Any] = {
        "id": 777,
        "name": "Big Recipe",
        "description": "Lots of ingredients",
        "instructions": ["Step one.", "Step two."],
        "ingredients": [
            {"name": f"Ingredient {index}", "quantity": index, "unit": "g"}
            for index in range(1, 9)
        ],
    }

    recipes = recipeapi._map_recipes([raw])

    assert len(calls) == 1
    assert "Ingredient 5" in calls[0]
    assert "Ingredient 6" not in calls[0]  # «хвост» ингредиентов не переводим

    names = [item.name for item in recipes[0].ingredients]
    assert names[:5] == [f"Ингредиент {index}" for index in range(1, 6)]
    assert names[5:] == [f"Ingredient {index}" for index in range(6, 9)]
    # Единицы локализуются локально даже у непереведённых ингредиентов.
    assert recipes[0].ingredients[7].amount == "8 г"
    assert recipes[0].instructions == ["Step one.", "Step two."]


def test_map_recipes_translates_only_new_recipes(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace("Recipe", "Рецепт")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    first_batch = [make_recipe(index, f"Recipe {index}") for index in range(1, 5)]
    recipeapi._map_recipes(first_batch)
    assert len(calls) == 4

    calls.clear()
    recipeapi._map_recipes([*first_batch, make_recipe(99, "Recipe 99")])
    # Переводится только новая карточка — один запрос.
    assert len(calls) == 1
    assert "Recipe 99" in calls[0]


def test_list_and_detail_share_cache_without_mixing_modes(monkeypatch) -> None:
    calls: list[str] = []

    def fake_translate(text: str) -> str:
        calls.append(text)
        return text.replace(
            "Simmer with spices until tender.", "Тушить со специями до мягкости."
        ).replace("Cheddar cheese", "Чеддер")

    monkeypatch.setattr(recipeapi, "_translate_to_ru", fake_translate)
    recipeapi._TRANSLATED_RECIPES.clear()

    # Карточка списка: шаги не переводятся.
    preview = recipeapi._map_recipes([SAMPLE_RECIPE])[0]
    assert preview.instructions[1] == "Simmer with spices until tender."
    assert preview.ingredients[0].name == "Чеддер"
    assert len(calls) == 1

    # Модальное окно переводит рецепт целиком — это отдельный кэш.
    detail = recipeapi._map_recipe(SAMPLE_RECIPE)
    assert detail is not None
    assert detail.instructions[1] == "Тушить со специями до мягкости."
    assert detail.ingredients[0].name == "Чеддер"
    assert len(calls) == 2

    # Оба режима лежат в общем кэше по raw_id: повторы не тратят запросы.
    calls.clear()
    recipeapi._map_recipes([SAMPLE_RECIPE])
    recipeapi._map_recipe(SAMPLE_RECIPE)
    assert calls == []

    # Карточка без своего кэша берётся из полного перевода — тоже без запроса.
    recipeapi._TRANSLATED_RECIPES["11384"].pop(recipeapi.TRANSLATION_MODE_PREVIEW)
    recipeapi._map_recipes([SAMPLE_RECIPE])
    assert calls == []


def test_localize_amount_uses_local_dictionary() -> None:
    assert recipeapi._localize_amount("100 g") == "100 г"
    assert recipeapi._localize_amount("2 tbsp") == "2 ст. л."
    assert recipeapi._localize_amount("to taste") == "to taste"
    assert recipeapi._localize_amount("") == ""


def test_translate_to_ru_returns_source_on_translator_failure(monkeypatch) -> None:
    calls: list[str] = []

    class BrokenTranslator:
        def __init__(self, **kwargs: Any) -> None:
            calls.append(str(kwargs.get("source") or ""))
            raise RuntimeError("network is down")

    monkeypatch.setattr("deep_translator.MyMemoryTranslator", BrokenTranslator)
    monkeypatch.setattr("deep_translator.GoogleTranslator", BrokenTranslator)
    recipeapi._clear_translation_cache()

    assert REAL_TRANSLATE_TO_RU("Braised lamb with quince") == "Braised lamb with quince"
    # Неудачный перевод не кэшируется: вторая попытка снова идёт в сеть.
    assert REAL_TRANSLATE_TO_RU("Braised lamb with quince") == "Braised lamb with quince"
    assert len(calls) == 4
    recipeapi._clear_translation_cache()


def test_translate_to_ru_prefers_mymemory(monkeypatch) -> None:
    pairs: list[tuple[str, str]] = []

    class FakeMyMemory:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

        def translate(self, text: str) -> str:
            pairs.append((self.kwargs.get("source", ""), self.kwargs.get("target", "")))
            return "Тушёная баранина с айвой"

    class UnusedGoogle:
        def __init__(self, **kwargs: Any) -> None:
            raise AssertionError("Google Translate не должен вызываться")

    monkeypatch.setattr("deep_translator.MyMemoryTranslator", FakeMyMemory)
    monkeypatch.setattr("deep_translator.GoogleTranslator", UnusedGoogle)
    recipeapi._clear_translation_cache()

    assert REAL_TRANSLATE_TO_RU("Braised lamb with quince") == "Тушёная баранина с айвой"
    assert pairs == [("en-GB", "ru-RU")]
    recipeapi._clear_translation_cache()


def test_translate_to_ru_falls_back_to_google_when_mymemory_warns(monkeypatch) -> None:
    class QuotaMyMemory:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def translate(self, text: str) -> str:
            return "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY."

    google_calls: list[str] = []

    class FakeGoogle:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def translate(self, text: str) -> str:
            google_calls.append(text)
            return "Тушёная баранина с айвой"

    monkeypatch.setattr("deep_translator.MyMemoryTranslator", QuotaMyMemory)
    monkeypatch.setattr("deep_translator.GoogleTranslator", FakeGoogle)
    recipeapi._clear_translation_cache()

    assert REAL_TRANSLATE_TO_RU("Braised lamb with quince") == "Тушёная баранина с айвой"
    assert google_calls == ["Braised lamb with quince"]
    recipeapi._clear_translation_cache()


def test_translate_to_ru_falls_back_on_timeout(monkeypatch) -> None:
    class SlowTranslator:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def translate(self, text: str) -> str:
            time.sleep(0.5)
            return "Тушёная баранина с айвой"

    class BrokenMyMemory:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def translate(self, text: str) -> str:
            raise RuntimeError("MyMemory is down")

    monkeypatch.setattr("deep_translator.MyMemoryTranslator", BrokenMyMemory)
    monkeypatch.setattr("deep_translator.GoogleTranslator", SlowTranslator)
    monkeypatch.setattr(recipeapi, "TRANSLATION_TIMEOUT", 0.05)
    recipeapi._clear_translation_cache()

    started = time.perf_counter()
    result = REAL_TRANSLATE_TO_RU("Braised lamb with quince")
    elapsed = time.perf_counter() - started

    # Таймаут не ждём до конца: отдаём оригинал и не держим выдачу.
    assert result == "Braised lamb with quince"
    assert elapsed < 0.4
    recipeapi._clear_translation_cache()


def test_translation_settings() -> None:
    assert recipeapi.TRANSLATION_TIMEOUT == 10.0
    assert recipeapi.MYMEMORY_SOURCE == "en-GB"
    assert recipeapi.MYMEMORY_TARGET == "ru-RU"
    assert recipeapi.TRANSLATION_PARALLEL_WORKERS == 10
    assert recipeapi.PREVIEW_INGREDIENTS_LIMIT == 5


def test_failed_translation_is_not_cached_for_recipes(monkeypatch) -> None:
    calls: list[str] = []

    def failing_translate(text: str) -> str:
        calls.append(text)
        # Переводчик недоступен и вернул английский оригинал.
        return text

    monkeypatch.setattr(recipeapi, "_translate_to_ru", failing_translate)
    recipeapi._clear_translation_cache()

    first = recipeapi._map_recipe(SAMPLE_RECIPE)
    assert first is not None
    assert first.ingredients[0].name == "Cheddar cheese"
    assert "11384" not in recipeapi._TRANSLATED_RECIPES

    # Следующий запрос снова пытается перевести рецепт, а не берёт кэш.
    recipeapi._map_recipe(SAMPLE_RECIPE)
    assert len(calls) == 2


def test_search_uses_only_free_tier_parameters(monkeypatch, configured) -> None:
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": []})])

    recipeapi.search_external_recipes(
        q="  chicken  ",
        ingredients="tomato, basil",
        page=2,
        per_page=50,
        cuisine="italian",
        meal_type="dinner",
    )

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["url"] == f"{API_BASE}/recipes"

    params = call["params"]
    assert params["search"] == "chicken"
    assert params["ingredients"] == "tomato, basil"
    assert params["page"] == 2
    assert params["per_page"] == 10  # Free plan: жёстко ограничиваем
    assert "lang" not in params
    assert "servings" not in params
    assert "units" not in params
    # lunch/dinner не входят в enum Free-тарифа -> маппим в main.
    assert params["meal_type"] == "main"


def test_unknown_filters_are_not_sent(monkeypatch, configured) -> None:
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": []})])

    recipeapi.search_external_recipes(cuisine="martian", meal_type="second-breakfast")

    params = fake.calls[0]["params"]
    assert "cuisine" not in params
    assert "meal_type" not in params


def test_client_sets_bearer_authorization(configured) -> None:
    with recipeapi._new_client() as http_client:
        assert http_client.headers["authorization"] == "Bearer test-key"
        assert http_client.headers["accept"] == "application/json"


def test_get_recipe_strips_ext_prefix(monkeypatch, configured) -> None:
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": SAMPLE_RECIPE})])

    recipe = recipeapi.get_external_recipe("ext_11384")

    assert fake.calls[0]["url"] == f"{API_BASE}/recipes/11384"
    assert recipe.id == "ext_11384"
    assert recipe.title == SAMPLE_RECIPE["name"]


# === random tests ===


def test_random_uses_single_page_request_and_shuffles(monkeypatch, configured) -> None:
    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 6)]
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": raws, "meta": {"page": 42}})],
    )
    monkeypatch.setattr(recipeapi.random_module, "randint", lambda start, end: 42)

    recipes = recipeapi.get_random_external_recipes(limit=5)

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["url"] == f"{API_BASE}/recipes"
    assert call["params"] == {"page": 42, "per_page": 5}
    assert len(recipes) == 5
    assert {recipe.id for recipe in recipes} == {f"ext_{index}" for index in range(1, 6)}


def test_random_falls_back_to_first_page_when_random_page_is_empty(monkeypatch, configured) -> None:
    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 4)]
    fake = patch_client(
        monkeypatch,
        [
            FakeResponse(payload={"data": []}),
            FakeResponse(payload={"data": raws}),
        ],
    )
    monkeypatch.setattr(recipeapi.random_module, "randint", lambda start, end: 500)

    recipes = recipeapi.get_random_external_recipes(limit=3)

    assert len(fake.calls) == 2
    assert fake.calls[0]["params"] == {"page": 500, "per_page": 5}
    assert fake.calls[1]["params"] == {"page": 1, "per_page": 5}
    assert {recipe.id for recipe in recipes} == {"ext_1", "ext_2", "ext_3"}


def test_random_limit_is_capped_to_ten(monkeypatch, configured) -> None:
    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 13)]
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": raws})])

    recipes = recipeapi.get_random_external_recipes(limit=50)

    assert fake.calls[0]["params"]["per_page"] == 10
    assert len(recipes) == 10
    assert len({recipe.id for recipe in recipes}) == 10


def test_random_returns_404_when_no_recipes_found(monkeypatch, configured) -> None:
    patch_client(
        monkeypatch,
        [
            FakeResponse(payload={"data": []}),
            FakeResponse(payload={"data": []}),
        ],
    )

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.get_random_external_recipes(limit=5)

    assert exc_info.value.status_code == 404


# === randomize tests (основной поиск = 10 случайных рецептов) ===


def test_search_randomize_without_filters_uses_random_page(monkeypatch, configured) -> None:
    raws = [make_recipe(index, f"Recipe {index}") for index in range(1, 11)]
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": raws})])

    bounds: list[tuple[int, int]] = []

    def fake_randint(start: int, end: int) -> int:
        bounds.append((start, end))
        return 7

    monkeypatch.setattr(recipeapi.random_module, "randint", fake_randint)

    recipes = recipeapi.search_external_recipes(randomize=True, per_page=10)

    assert bounds == [(1, 300)]
    assert len(fake.calls) == 1
    assert fake.calls[0]["params"] == {"per_page": 10, "page": 7}
    assert len(recipes) == 10
    assert {recipe.id for recipe in recipes} == {f"ext_{index}" for index in range(1, 11)}


def test_search_randomize_without_filters_falls_back_to_first_page(monkeypatch, configured) -> None:
    raws = [make_recipe(1, "Recipe 1")]
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": []}), FakeResponse(payload={"data": raws})],
    )
    monkeypatch.setattr(recipeapi.random_module, "randint", lambda start, end: 300)

    recipes = recipeapi.search_external_recipes(randomize=True)

    assert [call["params"]["page"] for call in fake.calls] == [300, 1]
    assert [recipe.id for recipe in recipes] == ["ext_1"]


def test_search_randomize_with_filters_uses_last_page(monkeypatch, configured) -> None:
    fake = patch_client(
        monkeypatch,
        [
            FakeResponse(payload={"data": [make_recipe(1, "Recipe 1")], "meta": {"last_page": 12}}),
            FakeResponse(
                payload={
                    "data": [make_recipe(2, "Recipe 2"), make_recipe(3, "Recipe 3")],
                    "meta": {"last_page": 12},
                }
            ),
        ],
    )

    bounds: list[tuple[int, int]] = []

    def fake_randint(start: int, end: int) -> int:
        bounds.append((start, end))
        return 5

    monkeypatch.setattr(recipeapi.random_module, "randint", fake_randint)

    recipes = recipeapi.search_external_recipes(q="chicken", meal_type="dinner", randomize=True)

    assert bounds == [(1, 12)]
    assert len(fake.calls) == 2
    assert fake.calls[0]["params"]["page"] == 1
    assert fake.calls[1]["params"]["page"] == 5
    assert fake.calls[1]["params"]["search"] == "chicken"
    assert fake.calls[1]["params"]["meal_type"] == "main"
    assert {recipe.id for recipe in recipes} == {"ext_2", "ext_3"}


def test_search_randomize_with_filters_caps_random_page_to_fifty(monkeypatch, configured) -> None:
    patch_client(
        monkeypatch,
        [
            FakeResponse(payload={"data": [], "meta": {"total_pages": 900}}),
            FakeResponse(payload={"data": []}),
        ],
    )

    bounds: list[tuple[int, int]] = []

    def fake_randint(start: int, end: int) -> int:
        bounds.append((start, end))
        return 2

    monkeypatch.setattr(recipeapi.random_module, "randint", fake_randint)

    recipeapi.search_external_recipes(cuisine="italian", randomize=True)

    assert bounds == [(1, 50)]


def test_search_randomize_with_single_page_keeps_first_page_result(monkeypatch, configured) -> None:
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": [make_recipe(1, "Recipe 1")], "meta": {"last_page": 1}})],
    )

    recipes = recipeapi.search_external_recipes(q="lamb", randomize=True)

    assert len(fake.calls) == 1
    assert fake.calls[0]["params"]["page"] == 1
    assert [recipe.id for recipe in recipes] == ["ext_1"]


def test_search_without_randomize_keeps_requested_page(monkeypatch, configured) -> None:
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": [make_recipe(1, "Recipe 1")], "meta": {"last_page": 12}})],
    )

    recipes = recipeapi.search_external_recipes(q="lamb", page=3, randomize=False)

    assert len(fake.calls) == 1
    assert fake.calls[0]["params"]["page"] == 3
    assert [recipe.id for recipe in recipes] == ["ext_1"]


# === response cache tests (квота RecipeAPI.io) ===


def test_response_cache_serves_repeated_requests_without_network(
    monkeypatch, configured
) -> None:
    raws = [make_recipe(1, "Recipe 1")]
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload={"data": raws, "meta": {"last_page": 12}})],
    )

    first = recipeapi.search_external_recipes(q="lamb", page=1)
    second = recipeapi.search_external_recipes(q="lamb", page=1)

    # Второй запрос той же страницы идёт из кэша — квота не тратится.
    assert len(fake.calls) == 1
    assert [recipe.id for recipe in first] == ["ext_1"]
    assert [recipe.id for recipe in second] == ["ext_1"]

    cache_file = recipeapi._cache_path()
    assert cache_file.exists()
    stored = json.loads(cache_file.read_text(encoding="utf-8"))
    assert stored["entries"]


def test_response_cache_expires_after_twenty_four_hours(monkeypatch, configured) -> None:
    payload = {"data": [make_recipe(1, "Recipe 1")]}
    fake = patch_client(
        monkeypatch,
        [FakeResponse(payload=payload), FakeResponse(payload=payload)],
    )

    recipeapi._request("/recipes", {"page": 1, "per_page": 10}, context="test")
    cache_file = recipeapi._cache_path()
    stored = json.loads(cache_file.read_text(encoding="utf-8"))
    assert stored["entries"]
    # Состарили запись: она старше TTL и должна быть проигнорирована.
    for entry in stored["entries"].values():
        entry["stored_at"] = time.time() - recipeapi.RECIPEAPI_CACHE_TTL - 1
    cache_file.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
    recipeapi._reset_response_cache()

    recipeapi._request("/recipes", {"page": 1, "per_page": 10}, context="test")

    assert len(fake.calls) == 2


def test_response_cache_survives_restart(monkeypatch, configured) -> None:
    payload = {"data": [make_recipe(1, "Recipe 1")]}
    fake = patch_client(monkeypatch, [FakeResponse(payload=payload)])

    recipeapi._request("/recipes", {"page": 3, "per_page": 10}, context="test")
    assert len(fake.calls) == 1

    # Имитируем перезапуск процесса: память пуста, файл кэша остался.
    recipeapi._reset_response_cache()
    again = recipeapi._request(
        "/recipes", {"page": 3, "per_page": 10}, context="test"
    )

    assert again == payload
    assert len(fake.calls) == 1


def test_response_cache_keeps_requests_with_different_params_apart(
    monkeypatch, configured
) -> None:
    fake = patch_client(
        monkeypatch,
        [
            FakeResponse(payload={"data": [make_recipe(1, "Recipe 1")]}),
            FakeResponse(payload={"data": [make_recipe(2, "Recipe 2")]}),
        ],
    )

    first = recipeapi._request("/recipes", {"page": 1, "per_page": 10}, context="test")
    second = recipeapi._request("/recipes", {"page": 2, "per_page": 10}, context="test")

    assert len(fake.calls) == 2
    assert first["data"][0]["id"] == 1
    assert second["data"][0]["id"] == 2


# === error tests ===


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [(401, 502), (402, 502), (403, 502), (404, 404), (429, 429), (500, 502)],
)
def test_upstream_errors_become_http_exceptions(
    monkeypatch, configured, upstream_status: int, expected_status: int
) -> None:
    patch_client(
        monkeypatch,
        [
            FakeResponse(
                status_code=upstream_status,
                payload={"error": {"code": "UPSTREAM", "message": "upstream says no"}},
            )
        ],
    )

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.search_external_recipes(q="x")

    assert exc_info.value.status_code == expected_status
    assert "upstream says no" in exc_info.value.detail


def test_upstream_validation_error_is_mapped_to_400(monkeypatch, configured) -> None:
    patch_client(
        monkeypatch,
        [
            FakeResponse(
                status_code=422,
                payload={
                    "error": {
                        "code": "INVALID_PARAMETER",
                        "message": "The servings parameter must be an integer between 1 and 100.",
                    }
                },
            )
        ],
    )

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.search_external_recipes(q="x")

    assert exc_info.value.status_code == 400


class RaisingClient(FakeClient):
    def __init__(self, error: Exception) -> None:
        super().__init__([])
        self._error = error

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append({"url": url, "params": params})
        raise self._error


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (httpx.TimeoutException("timed out"), 504),
        (httpx.ConnectError("connection refused"), 502),
    ],
)
def test_network_errors_are_mapped(
    monkeypatch, configured, error: Exception, expected_status: int
) -> None:
    fake = RaisingClient(error)
    monkeypatch.setattr(recipeapi, "_new_client", lambda: fake)

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.search_external_recipes(q="x")

    assert exc_info.value.status_code == expected_status
    assert len(fake.calls) == 1


def test_invalid_json_is_mapped_to_502(monkeypatch, configured) -> None:
    patch_client(monkeypatch, [FakeResponse(json_error=True)])

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.search_external_recipes(q="x")

    assert exc_info.value.status_code == 502


def test_detail_without_required_fields_is_mapped_to_502(monkeypatch, configured) -> None:
    patch_client(monkeypatch, [FakeResponse(payload={"data": {"foo": "bar"}})])

    with pytest.raises(HTTPException) as exc_info:
        recipeapi.get_external_recipe("ext_1")

    assert exc_info.value.status_code == 502


# === fallback tests ===


def test_empty_key_uses_mock_fallback(monkeypatch, unconfigured) -> None:
    def fail_client() -> None:
        raise AssertionError("HTTP client must not be created without an API key")

    monkeypatch.setattr(recipeapi, "_new_client", fail_client)

    results = recipeapi.search_external_recipes(q="chicken")
    assert results
    assert all(recipe.id.startswith("ext_mock-") for recipe in results)
    assert all(recipe.source == "recipeapi" and recipe.is_external for recipe in results)

    detail = recipeapi.get_external_recipe(results[0].id)
    assert detail.id == results[0].id

    random_recipes = recipeapi.get_random_external_recipes(limit=5)
    assert len(random_recipes) == 5
    assert len({recipe.id for recipe in random_recipes}) == 5


@pytest.mark.parametrize(
    "key",
    ["", "your_api_key_here", "sk_live_...", "changeme", "test", "none"],
)
def test_placeholder_keys_disable_live_api(monkeypatch, key: str) -> None:
    monkeypatch.setattr(
        recipeapi,
        "get_settings",
        lambda: Settings(_env_file=None, recipeapi_key=key),
    )
    assert recipeapi.is_recipeapi_configured() is False


def test_real_looking_key_enables_live_api(monkeypatch) -> None:
    monkeypatch.setattr(
        recipeapi,
        "get_settings",
        lambda: Settings(_env_file=None, recipeapi_key="sk_live_abc123"),
    )
    assert recipeapi.is_recipeapi_configured() is True


# === endpoint tests ===


def make_external(raw_id: str = "mock-1", title: str = "Chicken Soup") -> ExternalRecipe:
    return ExternalRecipe(
        id=f"ext_{raw_id}",
        title=title,
        description="A test external recipe",
        source="recipeapi",
        is_external=True,
        source_url=f"{API_BASE}/recipes/{raw_id}",
        instructions=["Mix everything.", "Cook until done."],
        ingredients=[{"name": "Salt", "amount": "1 tsp", "raw": "1 tsp Salt"}],
    )


def test_external_routes_are_registered_before_local_detail(monkeypatch, client) -> None:
    recipe = make_external()
    captured: dict[str, Any] = {}

    def fake_search(**kwargs: Any) -> list[ExternalRecipe]:
        captured.update(kwargs)
        return [recipe]

    monkeypatch.setattr(recipeapi, "search_external_recipes", fake_search)
    monkeypatch.setattr(recipeapi, "get_random_external_recipes", lambda **kwargs: [recipe])
    monkeypatch.setattr(recipeapi, "get_external_recipe", lambda recipe_id: recipe)

    search_response = client.get("/recipes/external", params={"q": "chicken", "per_page": 20})
    assert search_response.status_code == 200
    body = search_response.json()
    assert isinstance(body, list)
    assert body[0]["id"] == "ext_mock-1"
    assert body[0]["title"] == "Chicken Soup"
    assert body[0]["source"] == "recipeapi"
    assert body[0]["is_external"] is True
    assert captured["q"] == "chicken"
    assert captured["per_page"] == 20
    # По умолчанию основной поиск отдаёт случайную подборку.
    assert captured["randomize"] is True

    random_response = client.get("/recipes/external/random", params={"limit": 5})
    assert random_response.status_code == 200
    assert isinstance(random_response.json(), list)

    detail_response = client.get("/recipes/external/ext_mock-1")
    assert detail_response.status_code == 200
    assert detail_response.json()["id"] == "ext_mock-1"


def test_external_endpoint_randomize_can_be_disabled(monkeypatch, client) -> None:
    recipe = make_external()
    captured: dict[str, Any] = {}

    def fake_search(**kwargs: Any) -> list[ExternalRecipe]:
        captured.update(kwargs)
        return [recipe]

    monkeypatch.setattr(recipeapi, "search_external_recipes", fake_search)

    response = client.get("/recipes/external", params={"randomize": "false"})

    assert response.status_code == 200
    assert captured["randomize"] is False


def test_endpoint_detail_strips_ext_prefix(monkeypatch, configured, client) -> None:
    fake = patch_client(monkeypatch, [FakeResponse(payload={"data": SAMPLE_RECIPE})])

    response = client.get("/recipes/external/ext_11384")

    assert response.status_code == 200
    assert response.json()["id"] == "ext_11384"
    assert fake.calls[0]["url"].endswith("/recipes/11384")


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [(401, 502), (402, 502), (404, 404), (429, 429)],
)
def test_endpoint_never_crashes_with_500(
    monkeypatch, configured, client, upstream_status: int, expected_status: int
) -> None:
    patch_client(
        monkeypatch,
        [
            FakeResponse(
                status_code=upstream_status,
                payload={"error": {"code": "UPSTREAM", "message": "provider error"}},
            )
        ],
    )

    response = client.get("/recipes/external", params={"q": "x"})

    assert response.status_code == expected_status
    assert "provider error" in response.json()["detail"]


def test_endpoints_use_mock_fallback_without_key(client, unconfigured) -> None:
    search_response = client.get("/recipes/external", params={"q": "chicken"})
    assert search_response.status_code == 200
    search_items = search_response.json()
    assert search_items

    detail_response = client.get(f"/recipes/external/{search_items[0]['id']}")
    assert detail_response.status_code == 200
    assert detail_response.json()["id"] == search_items[0]["id"]

    random_response = client.get("/recipes/external/random", params={"limit": 5})
    assert random_response.status_code == 200
    assert len(random_response.json()) == 5




