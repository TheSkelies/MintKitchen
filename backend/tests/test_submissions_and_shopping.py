"""Тесты модерации пользовательских рецептов и умного списка покупок."""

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
from app.models import (
    Category,
    Ingredient,
    Recipe,
    ShoppingItem,
    User,
    UserProduct,
    VideoRecipe,
)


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
        admin = User(username="mod_admin", role="admin")
        user = User(username="mod_user", role="user")
        other = User(username="mod_other", role="user")
        soups = Category(category="Супы")
        milk = Ingredient(name_normalized="молоко", category="молочное")
        session.add_all([admin, user, other, soups, milk])
        session.commit()
        return {
            "admin_id": admin.id,
            "user_id": user.id,
            "other_id": other.id,
            "category_id": soups.id,
            "milk_id": milk.id,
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


def auth_headers(user_id: int, role: str = "user") -> dict[str, str]:
    token = create_access_token({"sub": str(user_id), "role": role, "username": "u"})
    return {"Authorization": f"Bearer {token}"}


def submission_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": "Бабушкин пирог",
        "description": "Простой пирог",
        "ingredients_text": "мука\nяйца\nмолоко",
        "instructions_text": "Смешать\nИспечь",
    }
    payload.update(overrides)
    return payload


# --- Moderation ---

def test_user_can_submit_and_list_own_submissions(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    headers = auth_headers(seeded["user_id"])
    assert client.post("/recipe-submissions", json=submission_payload()).status_code == 401

    created = client.post(
        "/recipe-submissions",
        json=submission_payload(video_url="https://example.com/v"),
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "pending"
    assert body["user_id"] == seeded["user_id"]
    assert body["video_url"] == "https://example.com/v"

    mine = client.get("/recipe-submissions/my", headers=headers)
    assert mine.status_code == 200
    assert [item["title"] for item in mine.json()] == ["Бабушкин пирог"]


def test_only_admin_lists_all_and_filters_by_status(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    user_headers = auth_headers(seeded["user_id"])
    client.post("/recipe-submissions", json=submission_payload(title="Первый"), headers=user_headers)
    client.post("/recipe-submissions", json=submission_payload(title="Второй"), headers=user_headers)

    assert client.get("/recipe-submissions").status_code == 401
    assert client.get("/recipe-submissions", headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], role="admin")
    all_subs = client.get("/recipe-submissions", headers=admin_headers)
    assert all_subs.status_code == 200
    # Новые сверху.
    assert [item["title"] for item in all_subs.json()] == ["Второй", "Первый"]

    pending = client.get("/recipe-submissions?status=pending", headers=admin_headers)
    assert len(pending.json()) == 2
    approved = client.get("/recipe-submissions?status=approved", headers=admin_headers)
    assert approved.json() == []


def test_approve_with_video_creates_video_recipe(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    user_headers = auth_headers(seeded["user_id"])
    submission_id = client.post(
        "/recipe-submissions",
        json=submission_payload(title="Видео-борщ", video_url="https://example.com/borscht"),
        headers=user_headers,
    ).json()["id"]

    admin_headers = auth_headers(seeded["admin_id"], role="admin")
    response = client.patch(
        f"/recipe-submissions/{submission_id}",
        json={"status": "approved", "admin_comment": "Отличный рецепт"},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["admin_comment"] == "Отличный рецепт"

    with session_factory() as session:
        videos = list(session.scalars(select(VideoRecipe)))
        recipes = list(session.scalars(select(Recipe)))

    assert len(videos) == 1
    assert videos[0].title == "Видео-борщ"
    assert videos[0].video_url == "https://example.com/borscht"
    assert videos[0].category_id == seeded["category_id"]
    assert recipes == []


def test_approve_without_video_creates_regular_recipe(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    user_headers = auth_headers(seeded["user_id"])
    submission_id = client.post(
        "/recipe-submissions",
        json=submission_payload(title="Пирог без видео"),
        headers=user_headers,
    ).json()["id"]

    admin_headers = auth_headers(seeded["admin_id"], role="admin")
    response = client.patch(
        f"/recipe-submissions/{submission_id}",
        json={"status": "approved"},
        headers=admin_headers,
    )
    assert response.status_code == 200

    with session_factory() as session:
        recipes = list(session.scalars(select(Recipe)))
        videos = list(session.scalars(select(VideoRecipe)))
        assert len(recipes) == 1
        recipe = recipes[0]
        assert recipe.title == "Пирог без видео"
        assert len(recipe.steps) == 2
        assert len(recipe.ingredients) == 3

    assert videos == []


def test_reject_submission_creates_no_recipe(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    user_headers = auth_headers(seeded["user_id"])
    submission_id = client.post(
        "/recipe-submissions", json=submission_payload(), headers=user_headers
    ).json()["id"]

    admin_headers = auth_headers(seeded["admin_id"], role="admin")
    response = client.patch(
        f"/recipe-submissions/{submission_id}",
        json={"status": "rejected", "admin_comment": "Нужны фото"},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    with session_factory() as session:
        assert list(session.scalars(select(Recipe))) == []
        assert list(session.scalars(select(VideoRecipe))) == []


def test_moderation_requires_admin(client: TestClient, seeded: dict[str, Any]) -> None:
    user_headers = auth_headers(seeded["user_id"])
    submission_id = client.post(
        "/recipe-submissions", json=submission_payload(), headers=user_headers
    ).json()["id"]

    assert (
        client.patch(
            f"/recipe-submissions/{submission_id}", json={"status": "approved"}
        ).status_code
        == 401
    )
    assert (
        client.patch(
            f"/recipe-submissions/{submission_id}",
            json={"status": "approved"},
            headers=user_headers,
        ).status_code
        == 403
    )

    admin_headers = auth_headers(seeded["admin_id"], role="admin")
    assert (
        client.patch(
            "/recipe-submissions/999999",
            json={"status": "approved"},
            headers=admin_headers,
        ).status_code
        == 404
    )


# --- Smart Shopping List ---

def test_add_single_and_bulk_items_then_list(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    headers = auth_headers(seeded["user_id"])
    assert client.get("/shopping-list").status_code == 401

    single = client.post(
        "/shopping-list",
        json={"name": "молоко", "amount": 2, "unit": "л"},
        headers=headers,
    )
    assert single.status_code == 201
    single_body = single.json()
    assert len(single_body) == 1
    assert single_body[0]["name"] == "молоко"
    assert single_body[0]["amount"] == 2
    assert single_body[0]["unit"] == "л"
    assert single_body[0]["is_bought"] is False

    bulk = client.post(
        "/shopping-list",
        json={"items": [{"name": "мука"}, {"name": "яйца", "amount": 10}]},
        headers=headers,
    )
    assert bulk.status_code == 201
    assert len(bulk.json()) == 2

    listed = client.get("/shopping-list", headers=headers)
    assert listed.status_code == 200
    names = [item["name"] for item in listed.json()]
    assert names == ["молоко", "мука", "яйца"]
    # Значения по умолчанию.
    assert listed.json()[1]["amount"] == 1
    assert listed.json()[1]["unit"] == "шт"


def test_mark_bought_and_delete_item(client: TestClient, seeded: dict[str, Any]) -> None:
    headers = auth_headers(seeded["user_id"])
    item_id = client.post(
        "/shopping-list", json={"name": "хлеб"}, headers=headers
    ).json()[0]["id"]

    patched = client.patch(
        f"/shopping-list/{item_id}", json={"is_bought": True}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["is_bought"] is True

    deleted = client.delete(f"/shopping-list/{item_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True, "deleted_item_id": item_id}

    assert client.get("/shopping-list", headers=headers).json() == []
    assert client.delete(f"/shopping-list/{item_id}", headers=headers).status_code == 404


def test_move_bought_to_fridge(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    headers = auth_headers(seeded["user_id"])
    milk_id = client.post(
        "/shopping-list",
        json={"name": "молоко", "amount": 2, "unit": "л"},
        headers=headers,
    ).json()[0]["id"]
    cookies_id = client.post(
        "/shopping-list", json={"name": "Печенье"}, headers=headers
    ).json()[0]["id"]
    unbought_id = client.post(
        "/shopping-list", json={"name": "соль"}, headers=headers
    ).json()[0]["id"]

    client.patch(f"/shopping-list/{milk_id}", json={"is_bought": True}, headers=headers)
    client.patch(f"/shopping-list/{cookies_id}", json={"is_bought": True}, headers=headers)

    moved = client.post("/shopping-list/move-bought-to-fridge", headers=headers)
    assert moved.status_code == 200
    assert moved.json()["moved"] == 2

    remaining = client.get("/shopping-list", headers=headers).json()
    assert [item["id"] for item in remaining] == [unbought_id]

    with session_factory() as session:
        products = list(session.scalars(select(UserProduct)))
        shopping = list(session.scalars(select(ShoppingItem)))

    assert len(products) == 2
    by_name = {p.product_name: p for p in products}
    assert by_name["молоко"].ingredient_id == seeded["milk_id"]
    assert by_name["молоко"].unit == "л"
    # Товар вне справочника сохраняется как есть.
    assert by_name["Печенье"].ingredient_id is None
    assert all(p.expires_at is not None for p in products)
    assert len(shopping) == 1


def test_users_cannot_touch_foreign_items(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    owner_headers = auth_headers(seeded["user_id"])
    other_headers = auth_headers(seeded["other_id"])
    item_id = client.post(
        "/shopping-list", json={"name": "сыр"}, headers=owner_headers
    ).json()[0]["id"]

    assert client.get("/shopping-list", headers=other_headers).json() == []
    assert (
        client.patch(
            f"/shopping-list/{item_id}", json={"is_bought": True}, headers=other_headers
        ).status_code
        == 404
    )
    assert client.delete(f"/shopping-list/{item_id}", headers=other_headers).status_code == 404



