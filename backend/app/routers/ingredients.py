"""Справочник ингредиентов: автокомплит и проверка написания продукта."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Ingredient, IngredientSynonym
from app.schemas import IngredientRead
from app.services.lemmatizer import is_match
from app.services.product_normalizer import (
    find_similar_ingredients,
    ingredient_name_variants,
)

router = APIRouter(tags=["Ingredients"])

# Порог нечёткого поиска для автокомплита: подсказываем даже при заметной
# опечатке («малако» → «Молоко», «яицо» → «Яйцо»).
AUTOCOMPLETE_FUZZY_CUTOFF = 0.65


def _to_read(ingredient: Ingredient) -> IngredientRead:
    """Схема ответа: синонимы отдаются плоским списком строк."""
    return IngredientRead(
        id=ingredient.id,
        name_normalized=ingredient.name_normalized,
        category=ingredient.category,
        synonyms=[syn.synonym for syn in ingredient.synonyms if syn.synonym],
    )


def _catalog(db: Session) -> list[Ingredient]:
    """Весь справочник ингредиентов вместе с синонимами (по алфавиту)."""
    query = (
        select(Ingredient)
        .options(selectinload(Ingredient.synonyms))
        .order_by(Ingredient.name_normalized, Ingredient.id)
    )
    return list(db.scalars(query))


@router.get("/ingredients", response_model=list[IngredientRead])
def list_ingredients(
    search: str = Query(
        default="",
        description="Название, синоним, лемма или опечатка для подсказки",
    ),
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[IngredientRead]:
    """Справочник ингредиентов для автокомплита и проверки написания.

    Поиск идёт в три шага, пока не найдётся хотя бы один ингредиент:

    1. подстрока (``ILIKE``) по названию и синонимам;
    2. лемма (``pymorphy3``) — «яйца» находит «яйцо»;
    3. нечёткое сравнение (``difflib``, ``cutoff=0.65``) — «малако» находит
       «молоко», «яицо» находит «яйцо», «памедор» находит «помидор».
    """
    search_text = search.strip()
    catalog = _catalog(db)
    if not search_text:
        return [_to_read(ingredient) for ingredient in catalog[:limit]]

    pattern = f"%{search_text}%"
    substring_query = (
        select(Ingredient)
        .options(selectinload(Ingredient.synonyms))
        .where(
            or_(
                Ingredient.name_normalized.ilike(pattern),
                Ingredient.synonyms.any(IngredientSynonym.synonym.ilike(pattern)),
            )
        )
        .order_by(Ingredient.name_normalized, Ingredient.id)
        .limit(limit)
    )
    by_substring = list(db.scalars(substring_query))
    if by_substring:
        return [_to_read(ingredient) for ingredient in by_substring]

    by_lemma = [
        ingredient
        for ingredient in catalog
        if any(
            is_match(search_text, variant)
            for variant in ingredient_name_variants(ingredient)
        )
    ]
    if by_lemma:
        return [_to_read(ingredient) for ingredient in by_lemma[:limit]]

    similar = find_similar_ingredients(
        catalog,
        search_text,
        cutoff=AUTOCOMPLETE_FUZZY_CUTOFF,
        limit=limit,
    )
    return [_to_read(ingredient) for ingredient in similar]
