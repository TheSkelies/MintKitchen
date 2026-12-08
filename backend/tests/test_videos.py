from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token
from app.db import Base, get_db
from app.main import app
from app.models import Category, User, VideoRecipe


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
        admin = User(username="video_admin", role="admin")
        user = User(username="video_user", role="user")
        soups = Category(category="Супы")
        desserts = Category(category="Десерты")
        session.add_all([admin, user, soups, desserts])
        session.flush()

        for index in range(7):
            session.add(
                VideoRecipe(
                    title=f"Суп {index}",
                    category_id=soups.id,
                    video_url=f"https://example.com/soup/{index}",
                )
            )
        for index in range(3):
            session.add(
                VideoRecipe(
                    title=f"Десерт {index}",
                    category_id=desserts.id,
                    video_url=f"https://example.com/dessert/{index}",
                )
            )
        session.commit()

        return {
            "admin_id": admin.id,
            "user_id": user.id,
            "soups_id": soups.id,
            "desserts_id": desserts.id,
        }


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


def auth_headers(user_id: int, role: str, username: str) -> dict[str, str]:
    token = create_access_token({"sub": str(user_id), "role": role, "username": username})
    return {"Authorization": f"Bearer {token}"}


def test_list_video_categories_is_public(client: TestClient) -> None:
    response = client.get("/video-categories")
    assert response.status_code == 200
    assert {item["category"] for item in response.json()} == {"Супы", "Десерты"}


def test_create_video_category_requires_admin(client: TestClient, seeded: dict[str, Any]) -> None:
    payload = {"category": "Салаты"}
    assert client.post("/video-categories", json=payload).status_code == 401

    user_headers = auth_headers(seeded["user_id"], "user", "video_user")
    assert client.post("/video-categories", json=payload, headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], "admin", "video_admin")
    response = client.post("/video-categories", json=payload, headers=admin_headers)
    assert response.status_code == 201
    assert response.json()["category"] == "Салаты"


def test_create_video_recipe_requires_admin(client: TestClient, seeded: dict[str, Any]) -> None:
    payload = {
        "title": "Борщ",
        "category_id": seeded["soups_id"],
        "video_url": "https://example.com/borscht",
    }
    assert client.post("/video-recipes", json=payload).status_code == 401

    user_headers = auth_headers(seeded["user_id"], "user", "video_user")
    assert client.post("/video-recipes", json=payload, headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], "admin", "video_admin")
    response = client.post("/video-recipes", json=payload, headers=admin_headers)
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Борщ"
    assert body["category"] == "Супы"
    assert body["video_url"] == payload["video_url"]

    unknown_category = {**payload, "category_id": 99999}
    assert client.post("/video-recipes", json=unknown_category, headers=admin_headers).status_code == 404


def test_video_recipes_by_category_returns_max_five(client: TestClient, seeded: dict[str, Any]) -> None:
    response = client.get(f"/video-recipes?category_id={seeded['soups_id']}")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 5
    assert all(item["category_id"] == seeded["soups_id"] for item in items)
    assert all(item["category"] == "Супы" for item in items)

    limited = client.get(f"/video-recipes?category_id={seeded['soups_id']}&limit=2")
    assert limited.status_code == 200
    assert len(limited.json()) == 2


def test_random_video_recipes_default_limit_is_five(client: TestClient) -> None:
    response = client.get("/video-recipes")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 5
    assert len({item["id"] for item in items}) == 5
    assert {item["category"] for item in items} <= {"Супы", "Десерты"}


def test_delete_video_recipe_requires_admin(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    recipe_id = client.get(f"/video-recipes?category_id={seeded['desserts_id']}&limit=1").json()[0]["id"]
    assert client.delete(f"/video-recipes/{recipe_id}").status_code == 401

    user_headers = auth_headers(seeded["user_id"], "user", "video_user")
    assert client.delete(f"/video-recipes/{recipe_id}", headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], "admin", "video_admin")
    response = client.delete(f"/video-recipes/{recipe_id}", headers=admin_headers)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "deleted_video_recipe_id": recipe_id}

    with session_factory() as session:
        assert session.get(VideoRecipe, recipe_id) is None

    assert client.delete(f"/video-recipes/{recipe_id}", headers=admin_headers).status_code == 404


def test_update_video_recipe_requires_admin(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    recipe = client.get(f"/video-recipes?category_id={seeded['soups_id']}&limit=1").json()[0]
    recipe_id = recipe["id"]

    payload = {
        "title": "Щи",
        "category_id": seeded["desserts_id"],
        "video_url": "https://example.com/schi",
    }
    assert client.patch(f"/video-recipes/{recipe_id}", json=payload).status_code == 401

    user_headers = auth_headers(seeded["user_id"], "user", "video_user")
    assert client.patch(f"/video-recipes/{recipe_id}", json=payload, headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], "admin", "video_admin")

    # Частичное обновление: только название, категория и ссылка не меняются.
    renamed = client.patch(f"/video-recipes/{recipe_id}", json={"title": "Щи"}, headers=admin_headers)
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Щи"
    assert renamed.json()["category_id"] == seeded["soups_id"]
    assert renamed.json()["video_url"] == recipe["video_url"]

    # Перенос в другую категорию + новая ссылка.
    moved = client.patch(
        f"/video-recipes/{recipe_id}",
        json={"category_id": seeded["desserts_id"], "video_url": "https://example.com/schi-moved"},
        headers=admin_headers,
    )
    assert moved.status_code == 200
    moved_body = moved.json()
    assert moved_body["title"] == "Щи"
    assert moved_body["category_id"] == seeded["desserts_id"]
    assert moved_body["category"] == "Десерты"
    assert moved_body["video_url"] == "https://example.com/schi-moved"

    with session_factory() as session:
        stored = session.get(VideoRecipe, recipe_id)
        assert stored is not None
        assert stored.category_id == seeded["desserts_id"]
        assert stored.title == "Щи"
        assert stored.video_url == "https://example.com/schi-moved"

    # Несуществующая категория и несуществующий рецепт → 404.
    assert (
        client.patch(
            f"/video-recipes/{recipe_id}",
            json={"category_id": 99999},
            headers=admin_headers,
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/video-recipes/99999",
            json={"title": "Нет такого"},
            headers=admin_headers,
        ).status_code
        == 404
    )


def test_delete_video_category_requires_admin_and_cascades(
    client: TestClient, seeded: dict[str, Any], session_factory
) -> None:
    category_id = seeded["desserts_id"]
    assert client.delete(f"/video-categories/{category_id}").status_code == 401

    user_headers = auth_headers(seeded["user_id"], "user", "video_user")
    assert client.delete(f"/video-categories/{category_id}", headers=user_headers).status_code == 403

    admin_headers = auth_headers(seeded["admin_id"], "admin", "video_admin")
    response = client.delete(f"/video-categories/{category_id}", headers=admin_headers)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "deleted_video_category_id": category_id}

    # Категория удалена, связанные видео-рецепты удалились каскадно.
    with session_factory() as session:
        assert session.get(Category, category_id) is None
        leftovers = session.scalars(
            select(VideoRecipe).where(VideoRecipe.category_id == category_id)
        ).all()
        assert leftovers == []

    categories = client.get("/video-categories").json()
    assert {item["category"] for item in categories} == {"Супы"}

    # Оставшиеся видео другой категории не затронуты.
    soups = client.get(f"/video-recipes?category_id={seeded['soups_id']}&limit=50").json()
    assert len(soups) == 7

    assert client.delete(f"/video-categories/{category_id}", headers=admin_headers).status_code == 404

