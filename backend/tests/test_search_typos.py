"""Тесты поиска рецептов по названиям с опечатками («малако», «яицо», «памедор»).

Проверяем, что ``is_match`` терпит опечатки (переиспользует
``fuzzy_match_key`` + ``difflib``), но не даёт ложных срабатываний на
коротких словах («сор»/«сыр», «сок»/«суп»), и что ``/recipes/suggestions``
находит рецепты по таким запросам.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token
from app.db import Base, get_db
from app.main import app
from app.models import Ingredient, Recipe, RecipeIngredient, User, UserProduct
from app.services.lemmatizer import is_match

# (запрос с опечаткой, каноническое название ингредиента, id рецепта)
TYPO_CASES = [
    ("малако", "молоко", "milk-recipe"),
    ("яицо", "яйцо", "egg-recipe"),
    ("памедор", "помидор", "tomato-recipe"),
]


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def seeded(session_factory):
    with session_factory() as session:
        user = User(username="typo_user", role="user")
        milk = Ingredient(name_normalized="молоко", category="молочное")
        eggs = Ingredient(name_normalized="яйцо", category="яйца")
        tomato = Ingredient(name_normalized="помидор", category="овощи")
        # Короткие слова для проверки отсутствия ложных срабатываний.
        cheese = Ingredient(name_normalized="сыр", category="молочное")
        soup = Ingredient(name_normalized="суп", category="блюда")
        session.add_all([user, milk, eggs, tomato, cheese, soup])
        session.flush()

        recipe_specs = [
            ("milk-recipe", "Молочная каша", milk),
            ("egg-recipe", "Омлет", eggs),
            ("tomato-recipe", "Салат с помидорами", tomato),
            ("cheese-recipe", "Сырная закуска", cheese),
            ("soup-recipe", "Домашний суп", soup),
        ]
        session.add_all([Recipe(id=recipe_id, title=title) for recipe_id, title, _ in recipe_specs])
        session.flush()
        for recipe_id, _, ingredient in recipe_specs:
            session.add(
                RecipeIngredient(
                    recipe_id=recipe_id,
                    ingredient_id=ingredient.id,
                    position=1,
                    amount=Decimal("1"),
                    unit="шт",
                )
            )

        # Продукт добавлен без привязки к справочнику и с опечаткой — поиск
        # по продуктам холодильника тоже должен находить «молоко».
        session.add(
            UserProduct(
                user_id=user.id,
                ingredient_id=None,
                product_name="малако",
                quantity=Decimal("1"),
                unit="л",
                expires_at=date.today() + timedelta(days=3),
            )
        )
        session.commit()
        return {"user_id": user.id}


@pytest.fixture()
def client(session_factory, seeded):
    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    # TestClient без `with`, чтобы не запускать startup (create_tables к реальной БД)
    test_client = TestClient(app)
    try:
        yield test_client
    finally:
        app.dependency_overrides.clear()


def auth_headers(user_id: int) -> dict[str, str]:
    token = create_access_token(
        {"sub": str(user_id), "role": "user", "username": "typo_user"}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(("typed_name", "canonical_name"), [case[:2] for case in TYPO_CASES])
def test_is_match_tolerates_typos(typed_name: str, canonical_name: str) -> None:
    """«малако» ≈ «молоко», «яицо» = «яйцо», «памедор» ≈ «помидор»."""
    assert is_match(typed_name, canonical_name) is True
    assert is_match(canonical_name, typed_name) is True


@pytest.mark.parametrize(("first", "second"), [("сор", "сыр"), ("сок", "суп")])
def test_is_match_does_not_match_short_unrelated_words(first: str, second: str) -> None:
    """Короткие слова (< 4 букв) нечётко не сравниваются — ложных совпадений нет."""
    assert is_match(first, second) is False
    assert is_match(second, first) is False


def test_is_match_keeps_lemma_and_partial_matches() -> None:
    """Прежнее поведение сохраняется: леммы и частичное совпадение."""
    assert is_match("яйца", "яйцо") is True
    assert is_match("молоко", "молочко") is True
    assert is_match("Молоко 3,2%", "молоко") is True
    assert is_match("яйца", "молоко") is False


@pytest.mark.parametrize(("typed_name", "canonical_name", "expected_recipe_id"), TYPO_CASES)
def test_get_suggestions_finds_recipe_by_typo(
    client: TestClient,
    seeded: dict[str, Any],
    typed_name: str,
    canonical_name: str,
    expected_recipe_id: str,
) -> None:
    """GET /recipes/suggestions находит рецепт по слову с опечаткой."""
    response = client.get(
        "/recipes/suggestions",
        params={"ingredients": typed_name, "limit": 100},
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "1"
    items = response.json()
    assert [item["recipe"]["id"] for item in items] == [expected_recipe_id]
    assert items[0]["matched_ingredients"] == [canonical_name]
    assert items[0]["missing_ingredients"] == []
    assert items[0]["match_ratio"] == 1.0


@pytest.mark.parametrize(("typed_name", "canonical_name", "expected_recipe_id"), TYPO_CASES)
def test_post_suggestions_finds_recipe_by_typo(
    client: TestClient,
    seeded: dict[str, Any],
    typed_name: str,
    canonical_name: str,
    expected_recipe_id: str,
) -> None:
    """POST /recipes/suggestions находит рецепт по слову с опечаткой."""
    response = client.post(
        "/recipes/suggestions",
        json={"ingredients": [typed_name], "limit": 100},
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "1"
    items = response.json()
    assert [item["recipe"]["id"] for item in items] == [expected_recipe_id]
    assert items[0]["matched_ingredients"] == [canonical_name]


@pytest.mark.parametrize("typed_name", ["сор", "сок"])
def test_suggestions_do_not_match_short_unrelated_words(
    client: TestClient, seeded: dict[str, Any], typed_name: str
) -> None:
    """Запрос «сор»/«сок» не находит «сыр»/«суп» — ложных совпадений нет."""
    response = client.get(
        "/recipes/suggestions",
        params={"ingredients": typed_name, "limit": 100},
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "0"


def test_suggestions_match_unlinked_product_with_typo(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    """Продукт холодильника «малако» без ingredient_id находит рецепт с молоком."""
    response = client.get(
        "/recipes/suggestions",
        params={"limit": 100},
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 200
    items = response.json()
    matched = [item for item in items if item["matched_count"] > 0]
    assert [item["recipe"]["id"] for item in matched] == ["milk-recipe"]
    assert matched[0]["matched_ingredients"] == ["молоко"]
