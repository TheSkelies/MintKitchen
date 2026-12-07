"""Тесты белого списка каталога при добавлении продукта в холодильник."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token
from app.db import Base, get_db
from app.main import app
from app.models import Ingredient, IngredientSynonym, User, UserProduct
from app.services.product_normalizer import (
    CATALOG_NOT_FOUND_DETAIL,
    DEFAULT_FORCED_UNIT,
    FORCED_PRODUCT_WARNING,
    find_catalog_ingredient,
    normalize_product_name,
)

EXPIRES_AT = (date.today() + timedelta(days=7)).isoformat()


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
        user = User(username="pantry_user", role="user")
        milk = Ingredient(name_normalized="молоко", category="молочное")
        eggs = Ingredient(name_normalized="яйцо", category="яйца")
        tomato = Ingredient(name_normalized="помидор", category="овощи")
        session.add_all([user, milk, eggs, tomato])
        session.flush()
        session.add(IngredientSynonym(ingredient_id=eggs.id, synonym="яйца"))
        session.commit()
        return {
            "user_id": user.id,
            "milk_id": milk.id,
            "eggs_id": eggs.id,
            "tomato_id": tomato.id,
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
        {"sub": str(user_id), "role": "user", "username": "pantry_user"}
    )
    return {"Authorization": f"Bearer {token}"}


def product_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "product_name": "Торт Прага",
        "expires_at": EXPIRES_AT,
    }
    payload.update(overrides)
    return payload


def stored_products(session_factory) -> list[UserProduct]:
    with session_factory() as session:
        return list(session.scalars(select(UserProduct)))


def test_normalize_product_name_strips_punctuation_and_case() -> None:
    assert normalize_product_name("  Молоко 3,2%  ") == "молоко 3 2"
    assert normalize_product_name("ЯЙЦА") == "яйца"


def test_catalog_lookup_uses_synonyms_and_lemmas(session_factory, seeded) -> None:
    with session_factory() as session:
        assert find_catalog_ingredient(session, "молоко").id == seeded["milk_id"]
        assert find_catalog_ingredient(session, "Молоко 3,2%").id == seeded["milk_id"]
        assert find_catalog_ingredient(session, "яйца").id == seeded["eggs_id"]
        assert find_catalog_ingredient(session, "Торт Прага") is None


@pytest.mark.parametrize(
    ("typed_name", "expected_key"),
    [
        ("малако", "milk_id"),
        ("яицо", "eggs_id"),
        ("памедор", "tomato_id"),
    ],
)
def test_catalog_lookup_tolerates_typos(
    session_factory, seeded: dict[str, Any], typed_name: str, expected_key: str
) -> None:
    """Опечатки распознаются нечётким поиском и ведут к каноническому продукту."""
    with session_factory() as session:
        found = find_catalog_ingredient(session, typed_name)

    assert found is not None
    assert found.id == seeded[expected_key]


def test_catalog_lookup_returns_none_for_unrelated_word(session_factory, seeded) -> None:
    with session_factory() as session:
        assert find_catalog_ingredient(session, "абракадабра") is None


def test_unknown_product_without_force_returns_400(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name="Торт Прага"),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == CATALOG_NOT_FOUND_DETAIL
    assert stored_products(session_factory) == []


def test_force_adds_product_with_user_name_and_warning(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(
            product_name="Домашний соус песто",
            force=True,
            quantity=1,
            unit="л",
        ),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["product_name"] == "Домашний соус песто"
    assert body["ingredient_id"] is None
    assert body["unit"] == "л"
    assert body["warning"] == FORCED_PRODUCT_WARNING
    # force — флаг запроса, в ответ он не попадает.
    assert "force" not in body

    products = stored_products(session_factory)
    assert len(products) == 1
    assert products[0].ingredient_id is None
    assert products[0].quantity == 1
    assert products[0].unit == "л"


def test_force_without_unit_defaults_to_piece(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name="Бабушкин компот", force=True),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["unit"] == DEFAULT_FORCED_UNIT == "шт"
    assert body["warning"] == FORCED_PRODUCT_WARNING


def test_known_product_is_linked_to_catalog_without_force(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name="Молоко 3,2%"),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["ingredient_id"] == seeded["milk_id"]
    assert body["warning"] is None
    # Название, введённое пользователем, сохраняется как есть.
    assert body["product_name"] == "Молоко 3,2%"


def test_synonym_product_is_linked_to_catalog(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name="ЯЙЦА", unit="шт"),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    assert response.json()["ingredient_id"] == seeded["eggs_id"]


@pytest.mark.parametrize(
    ("typed_name", "expected_key"),
    [
        ("малако", "milk_id"),
        ("яицо", "eggs_id"),
        ("памедор", "tomato_id"),
    ],
)
def test_typo_product_is_linked_to_catalog(
    client: TestClient,
    seeded: dict[str, Any],
    typed_name: str,
    expected_key: str,
) -> None:
    """Опечатка («малако», «яицо») не даёт 400 и привязывается к справочнику."""
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name=typed_name),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["ingredient_id"] == seeded[expected_key]
    assert body["warning"] is None


def test_unknown_ingredient_id_without_force_returns_400(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(product_name="Неизвестный продукт", ingredient_id=999999),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == CATALOG_NOT_FOUND_DETAIL


def test_force_ignores_unknown_ingredient_id(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    response = client.post(
        "/users/me/products",
        json=product_payload(
            product_name="Неизвестный продукт", ingredient_id=999999, force=True
        ),
        headers=auth_headers(seeded["user_id"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["ingredient_id"] is None
    assert body["unit"] == DEFAULT_FORCED_UNIT
    assert body["warning"] == FORCED_PRODUCT_WARNING


def test_legacy_endpoint_uses_same_catalog_check(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    user_id = seeded["user_id"]
    headers = auth_headers(user_id)

    rejected = client.post(
        f"/users/{user_id}/products",
        json=product_payload(product_name="Торт Прага"),
        headers=headers,
    )
    assert rejected.status_code == 400

    accepted = client.post(
        f"/users/{user_id}/products",
        json=product_payload(product_name="Торт Прага", force=True),
        headers=headers,
    )
    assert accepted.status_code == 201
    assert accepted.json()["warning"] == FORCED_PRODUCT_WARNING
