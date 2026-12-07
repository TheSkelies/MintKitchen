"""Тесты автокомплита справочника ингредиентов (GET /ingredients)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.models import Ingredient, IngredientSynonym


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
        milk = Ingredient(name_normalized="молоко", category="молочное")
        eggs = Ingredient(name_normalized="яйцо", category="яйца")
        tomato = Ingredient(name_normalized="помидор", category="овощи")
        session.add_all([milk, eggs, tomato])
        session.flush()
        session.add_all(
            [
                IngredientSynonym(ingredient_id=milk.id, synonym="молоко пастеризованное"),
                IngredientSynonym(ingredient_id=tomato.id, synonym="томат"),
            ]
        )
        session.commit()
        return {"milk_id": milk.id, "eggs_id": eggs.id, "tomato_id": tomato.id}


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


def ingredient_names(response) -> list[str]:
    return [item["name_normalized"] for item in response.json()]


def test_ingredients_endpoint_returns_catalog(client: TestClient) -> None:
    response = client.get("/ingredients")

    assert response.status_code == 200
    items = response.json()
    assert {item["name_normalized"] for item in items} == {"молоко", "яйцо", "помидор"}
    for item in items:
        assert {"id", "name_normalized", "category", "synonyms"} <= set(item)
    milk = next(item for item in items if item["name_normalized"] == "молоко")
    assert milk["category"] == "молочное"
    assert milk["synonyms"] == ["молоко пастеризованное"]


def test_ingredients_endpoint_respects_limit(client: TestClient) -> None:
    response = client.get("/ingredients", params={"limit": 2})

    assert response.status_code == 200
    assert len(response.json()) == 2
    # limit вне допустимого диапазона — 422.
    assert client.get("/ingredients", params={"limit": 0}).status_code == 422


def test_search_by_name_substring(client: TestClient) -> None:
    response = client.get("/ingredients", params={"search": "мол"})

    assert response.status_code == 200
    assert ingredient_names(response) == ["молоко"]


def test_search_by_synonym_substring(client: TestClient) -> None:
    response = client.get("/ingredients", params={"search": "томат"})

    assert response.status_code == 200
    assert ingredient_names(response) == ["помидор"]


def test_search_by_lemma(client: TestClient) -> None:
    response = client.get("/ingredients", params={"search": "яйца"})

    assert response.status_code == 200
    assert ingredient_names(response) == ["яйцо"]


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        ("малако", "молоко"),
        ("яицо", "яйцо"),
        ("памедор", "помидор"),
    ],
)
def test_search_tolerates_typos(client: TestClient, search: str, expected: str) -> None:
    """Автокомплит подсказывает канонический продукт даже при опечатке."""
    response = client.get("/ingredients", params={"search": search})

    assert response.status_code == 200
    names = ingredient_names(response)
    assert names == [expected]


def test_search_with_unrelated_word_returns_empty_list(client: TestClient) -> None:
    response = client.get("/ingredients", params={"search": "абракадабра"})

    assert response.status_code == 200
    assert response.json() == []


def test_search_respects_limit(client: TestClient, seeded: dict[str, Any]) -> None:
    response = client.get("/ingredients", params={"search": "о", "limit": 1})

    assert response.status_code == 200
    assert len(response.json()) == 1
