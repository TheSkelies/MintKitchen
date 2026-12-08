from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_admin
from app.db import get_db
from app.models import Category, User, VideoRecipe
from app.schemas import (
    VideoCategoryCreate,
    VideoCategoryRead,
    VideoRecipeCreate,
    VideoRecipeRead,
    VideoRecipeUpdate,
)

router = APIRouter(tags=["Video Recipes"])


def video_recipe_to_read(recipe: VideoRecipe) -> VideoRecipeRead:
    return VideoRecipeRead(
        id=recipe.id,
        title=recipe.title,
        category_id=recipe.category_id,
        category=recipe.category.category,
        video_url=recipe.video_url,
    )


@router.get("/video-categories", response_model=list[VideoCategoryRead])
def list_video_categories(db: Session = Depends(get_db)) -> list[Category]:
    """Список всех категорий видео-рецептов."""
    return list(db.scalars(select(Category).order_by(Category.category)))


@router.post(
    "/video-categories",
    response_model=VideoCategoryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create video category (Admin only)",
)
def create_video_category(
    payload: VideoCategoryCreate,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> Category:
    name = payload.category.strip()
    existing = db.scalar(select(Category).where(func.lower(Category.category) == name.lower()))
    if existing is not None:
        raise HTTPException(status_code=400, detail=f"Category '{name}' already exists")

    category = Category(category=name)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@router.delete(
    "/video-categories/{category_id}",
    summary="Delete video category (Admin only)",
)
def delete_video_category(
    category_id: int,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Удаляет категорию; связанные видео-рецепты удаляются каскадно."""
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Video category not found")

    db.delete(category)
    db.commit()
    return {"ok": True, "deleted_video_category_id": category_id}


@router.get("/video-recipes", response_model=list[VideoRecipeRead])
def list_video_recipes(
    category_id: int | None = Query(default=None, description="Filter by category id"),
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[VideoRecipeRead]:
    """
    Видео-рецепты: до `limit` штук из указанной категории,
    либо `limit` случайных рецептов из всей БД.
    """
    query = select(VideoRecipe).options(selectinload(VideoRecipe.category))
    if category_id is not None:
        query = query.where(VideoRecipe.category_id == category_id).order_by(VideoRecipe.id).limit(limit)
    else:
        query = query.order_by(func.random()).limit(limit)
    return [video_recipe_to_read(recipe) for recipe in db.scalars(query).all()]


@router.post(
    "/video-recipes",
    response_model=VideoRecipeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create video recipe (Admin only)",
)
def create_video_recipe(
    payload: VideoRecipeCreate,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> VideoRecipeRead:
    category = db.get(Category, payload.category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Video category not found")

    recipe = VideoRecipe(
        title=payload.title,
        category_id=payload.category_id,
        video_url=payload.video_url,
    )
    db.add(recipe)
    db.commit()
    db.refresh(recipe)
    return VideoRecipeRead(
        id=recipe.id,
        title=recipe.title,
        category_id=recipe.category_id,
        category=category.category,
        video_url=recipe.video_url,
    )


@router.patch(
    "/video-recipes/{recipe_id}",
    response_model=VideoRecipeRead,
    summary="Update video recipe (Admin only)",
)
def update_video_recipe(
    recipe_id: int,
    payload: VideoRecipeUpdate,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> VideoRecipeRead:
    """Обновляет переданные поля видео-рецепта (название, категорию, ссылку)."""
    recipe = db.get(VideoRecipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Video recipe not found")

    if payload.category_id is not None:
        category = db.get(Category, payload.category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Video category not found")
        recipe.category_id = payload.category_id
    if payload.title is not None:
        recipe.title = payload.title
    if payload.video_url is not None:
        recipe.video_url = payload.video_url

    db.commit()
    db.refresh(recipe)
    return video_recipe_to_read(recipe)


@router.delete("/video-recipes/{recipe_id}", summary="Delete video recipe (Admin only)")
def delete_video_recipe(
    recipe_id: int,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    recipe = db.get(VideoRecipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Video recipe not found")

    db.delete(recipe)
    db.commit()
    return {"ok": True, "deleted_video_recipe_id": recipe_id}
