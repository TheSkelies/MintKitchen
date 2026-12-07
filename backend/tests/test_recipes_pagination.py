"""Тесты пагинации локальных рецептов и рекомендаций (limit/offset/total)."""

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
        user = User(username="pagination_user", role="user")
        eggs = Ingredient(name_normalized="яйцо", category="яйца")
        session.add_all([user, eggs])
        session.flush()

        recipes = [Recipe(id=f"recipe-{number}", title=f"Рецепт {number}") for number in range(1, 6)]
        session.add_all(recipes)
        session.flush()

        for recipe in recipes[:3]:
            session.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=eggs.id,
                    position=1,
                    amount=Decimal("1"),
                    unit="шт",
                )
            )
        session.add(
            UserProduct(
                user_id=user.id,
                ingredient_id=eggs.id,
                product_name="яйцо",
                quantity=Decimal("10"),
                unit="шт",
                expires_at=date.today() + timedelta(days=5),
            )
        )
        session.commit()
        return {
            "user_id": user.id,
            "recipe_ids": [recipe.id for recipe in recipes],
            "matching_ids": [recipe.id for recipe in recipes[:3]],
        }


@pytest.fixture()
def client(session_factory, seeded):
    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    try:
        yield test_client
    finally:
        app.dependency_overrides.clear()


def auth_headers(user_id: int) -> dict[str, str]:
    token = create_access_token(
        {"sub": str(user_id), "role": "user", "username": "pagination_user"}
    )
    return {"Authorization": f"Bearer {token}"}


def test_list_recipes_limit_offset_and_total(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    full = client.get("/recipes", params={"limit": 100})
    assert full.status_code == 200
    assert full.headers["X-Total-Count"] == "5"
    full_ids = [recipe["id"] for recipe in full.json()]
    assert len(full_ids) == 5

    page = client.get("/recipes", params={"limit": 2, "offset": 2})
    assert page.status_code == 200
    assert page.headers["X-Total-Count"] == "5"
    assert page.headers["X-Limit"] == "2"
    assert page.headers["X-Offset"] == "2"
    assert [recipe["id"] for recipe in page.json()] == full_ids[2:4]

    # Страницы не пересекаются и вместе дают полный список.
    pages = [
        client.get("/recipes", params={"limit": 2, "offset": offset}).json()
        for offset in (0, 2, 4)
    ]
    assert [recipe["id"] for page_items in pages for recipe in page_items] == full_ids


def test_list_recipes_offset_beyond_total_returns_empty_page(client: TestClient) -> None:
    response = client.get("/recipes", params={"limit": 10, "offset": 50})

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "5"


def test_list_recipes_total_respects_search_filter(client: TestClient) -> None:
    response = client.get("/recipes", params={"q": "Рецепт 1", "limit": 10})

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "1"
    assert [recipe["title"] for recipe in response.json()] == ["Рецепт 1"]


def test_get_suggestions_limit_offset_and_total(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    headers = auth_headers(seeded["user_id"])
    full = client.get(
        "/recipes/suggestions",
        params={"ingredients": "яйцо", "limit": 100},
        headers=headers,
    )
    assert full.status_code == 200
    assert len(full.json()) == 3
    assert full.headers["X-Total-Count"] == "3"

    first = client.get(
        "/recipes/suggestions",
        params={"ingredients": "яйцо", "limit": 2, "offset": 0},
        headers=headers,
    )
    second = client.get(
        "/recipes/suggestions",
        params={"ingredients": "яйцо", "limit": 2, "offset": 2},
        headers=headers,
    )

    assert second.headers["X-Total-Count"] == "3"
    combined = [item["recipe"]["id"] for item in first.json() + second.json()]
    assert combined == [item["recipe"]["id"] for item in full.json()]


def test_post_suggestions_paginates_by_ingredients(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    headers = auth_headers(seeded["user_id"])
    full = client.get(
        "/recipes/suggestions",
        params={"ingredients": "яйцо", "limit": 100},
        headers=headers,
    ).json()

    response = client.post(
        "/recipes/suggestions",
        json={"ingredients": ["яйцо"], "limit": 2, "offset": 1},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "3"
    assert response.json() == full[1:3]


def test_post_suggestions_paginates_by_user_products(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    headers = auth_headers(seeded["user_id"])

    response = client.post(
        "/recipes/suggestions",
        json={"limit": 1, "offset": 2},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "3"
    assert len(response.json()) == 1
    assert response.json()[0]["recipe"]["id"] in seeded["matching_ids"]


def test_post_suggestions_requires_auth(client: TestClient) -> None:
    response = client.post("/recipes/suggestions", json={"limit": 5})

    assert response.status_code == 401


def test_post_suggestions_validates_pagination(client: TestClient, seeded: dict[str, Any]) -> None:
    headers = auth_headers(seeded["user_id"])

    assert client.post(
        "/recipes/suggestions", json={"limit": 0}, headers=headers
    ).status_code == 422
    assert client.post(
        "/recipes/suggestions", json={"offset": -1}, headers=headers
    ).status_code == 422
