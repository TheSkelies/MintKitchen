"""Модерация рецептов, предложенных пользователями.

Пользователь отправляет свой рецепт на проверку, админ одобряет или
отклоняет заявку. При одобрении создаётся полноценный рецепт:
* с ``video_url`` — запись ``VideoRecipe`` (в первую категорию или категорию
  по умолчанию «От пользователей»);
* без видео — обычный ``Recipe`` с шагами и ингредиентами из текста.
"""

from decimal import Decimal
from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin, require_user
from app.db import get_db
from app.models import (
    Category,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeStep,
    RecipeSubmission,
    User,
    VideoRecipe,
)
from app.schemas import (
    RecipeSubmissionCreate,
    RecipeSubmissionRead,
    RecipeSubmissionUpdate,
)
from app.services.product_normalizer import find_catalog_ingredient

router = APIRouter(prefix="/recipe-submissions", tags=["Recipe Submissions"])

# Категория по умолчанию для одобренных видео-рецептов пользователей.
DEFAULT_VIDEO_CATEGORY = "От пользователей"


def _split_lines(text: str | None) -> list[str]:
    """Разбивает многострочный текст на непустые обрезанные строки."""
    if not text:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def _resolve_or_create_ingredient(db: Session, line: str) -> Ingredient:
    """Находит ингредиент по строке в справочнике или создаёт новый."""
    found = find_catalog_ingredient(db, line)
    if found is not None:
        return found

    normalized = line.strip().lower()
    existing = db.scalar(
        select(Ingredient).where(Ingredient.name_normalized == normalized)
    )
    if existing is not None:
        return existing

    ingredient = Ingredient(name_normalized=normalized)
    db.add(ingredient)
    db.flush()
    return ingredient


def _resolve_video_category(db: Session) -> Category:
    """Первая категория видео-рецептов или категория по умолчанию."""
    category = db.scalar(select(Category).order_by(Category.id))
    if category is not None:
        return category

    category = db.scalar(
        select(Category).where(
            func.lower(Category.category) == DEFAULT_VIDEO_CATEGORY.lower()
        )
    )
    if category is None:
        category = Category(category=DEFAULT_VIDEO_CATEGORY)
        db.add(category)
        db.flush()
    return category


def _create_video_recipe(db: Session, submission: RecipeSubmission) -> VideoRecipe:
    """Создаёт видео-рецепт из одобренной заявки."""
    category = _resolve_video_category(db)
    video_recipe = VideoRecipe(
        title=submission.title,
        category_id=category.id,
        video_url=(submission.video_url or "")[:500],
    )
    db.add(video_recipe)
    db.flush()
    return video_recipe


def _create_regular_recipe(db: Session, submission: RecipeSubmission) -> Recipe:
    """Создаёт обычный рецепт из одобренной заявки (без видео)."""
    recipe_id = uuid.uuid4().hex[:12]
    while db.get(Recipe, recipe_id) is not None:
        recipe_id = uuid.uuid4().hex[:12]

    recipe = Recipe(
        id=recipe_id,
        title=submission.title,
        description=submission.description,
    )

    for step_no, instruction in enumerate(
        _split_lines(submission.instructions_text), start=1
    ):
        recipe.steps.append(RecipeStep(step_no=step_no, instruction=instruction))

    for position, line in enumerate(_split_lines(submission.ingredients_text), start=1):
        ingredient = _resolve_or_create_ingredient(db, line)
        recipe.ingredients.append(
            RecipeIngredient(
                ingredient=ingredient,
                position=position,
                amount=Decimal(1),
                unit="шт",
            )
        )

    db.add(recipe)
    db.flush()
    return recipe


@router.post(
    "",
    response_model=RecipeSubmissionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Отправить свой рецепт на проверку",
)
def create_submission(
    payload: RecipeSubmissionCreate,
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> RecipeSubmission:
    submission = RecipeSubmission(
        user_id=current_user.id,
        title=payload.title,
        description=payload.description,
        ingredients_text=payload.ingredients_text,
        instructions_text=payload.instructions_text,
        video_url=payload.video_url,
        status="pending",
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return submission


@router.get(
    "/my",
    response_model=list[RecipeSubmissionRead],
    summary="Мои отправленные заявки со статусами",
)
def list_my_submissions(
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> list[RecipeSubmission]:
    query = (
        select(RecipeSubmission)
        .where(RecipeSubmission.user_id == current_user.id)
        .order_by(RecipeSubmission.created_at.desc(), RecipeSubmission.id.desc())
    )
    return list(db.scalars(query))


@router.get(
    "",
    response_model=list[RecipeSubmissionRead],
    summary="Все заявки на модерацию (Admin only)",
)
def list_submissions(
    current_admin: Annotated[User, Depends(require_admin)],
    status_filter: Literal["pending", "approved", "rejected"] | None = Query(
        default=None, alias="status", description="Фильтр по статусу заявки"
    ),
    db: Session = Depends(get_db),
) -> list[RecipeSubmission]:
    query = select(RecipeSubmission)
    if status_filter is not None:
        query = query.where(RecipeSubmission.status == status_filter)
    query = query.order_by(
        RecipeSubmission.created_at.desc(), RecipeSubmission.id.desc()
    )
    return list(db.scalars(query))


@router.patch(
    "/{submission_id}",
    response_model=RecipeSubmissionRead,
    summary="Одобрить или отклонить заявку (Admin only)",
)
def moderate_submission(
    submission_id: int,
    payload: RecipeSubmissionUpdate,
    current_admin: Annotated[User, Depends(require_admin)],
    db: Session = Depends(get_db),
) -> RecipeSubmission:
    submission = db.get(RecipeSubmission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Recipe submission not found")

    was_approved = submission.status == "approved"
    submission.status = payload.status
    submission.admin_comment = payload.admin_comment

    # Публикуем рецепт только при переходе в статус "approved".
    if payload.status == "approved" and not was_approved:
        if submission.video_url:
            _create_video_recipe(db, submission)
        else:
            _create_regular_recipe(db, submission)

    db.commit()
    db.refresh(submission)
    return submission

