"""Умный список покупок пользователя.

Пользователь ведёт список недостающих продуктов, отмечает купленные и
одной кнопкой переносит их в холодильник (``UserProduct``), удаляя из
списка покупок.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import require_user
from app.db import get_db
from app.models import ShoppingItem, User, UserProduct
from app.schemas import (
    ShoppingItemCreate,
    ShoppingItemRead,
    ShoppingItemsBulkCreate,
    ShoppingItemUpdate,
)
from app.services.product_normalizer import prepare_user_product

router = APIRouter(prefix="/shopping-list", tags=["Smart Shopping List"])

# Срок годности по умолчанию для товаров, перенесённых из списка покупок.
DEFAULT_FRIDGE_SHELF_LIFE_DAYS = 7


def _to_items(payload: ShoppingItemCreate | ShoppingItemsBulkCreate) -> list[ShoppingItemCreate]:
    """Приводит тело запроса (один товар или массив) к списку товаров."""
    if isinstance(payload, ShoppingItemsBulkCreate):
        return list(payload.items)
    return [payload]


def _user_items(db: Session, user_id: int) -> list[ShoppingItem]:
    """Все позиции списка покупок пользователя (в порядке добавления)."""
    query = (
        select(ShoppingItem)
        .where(ShoppingItem.user_id == user_id)
        .order_by(ShoppingItem.id)
    )
    return list(db.scalars(query))


@router.get("", response_model=list[ShoppingItemRead])
def get_shopping_list(
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> list[ShoppingItem]:
    """Получить свой список покупок."""
    return _user_items(db, current_user.id)


@router.post(
    "",
    response_model=list[ShoppingItemRead],
    status_code=status.HTTP_201_CREATED,
    summary="Добавить один товар или массив товаров",
)
def add_shopping_items(
    payload: ShoppingItemCreate | ShoppingItemsBulkCreate,
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> list[ShoppingItem]:
    """Добавляет один товар (объект) или массив товаров (``items``)."""
    created: list[ShoppingItem] = []
    for item in _to_items(payload):
        shopping_item = ShoppingItem(
            user_id=current_user.id,
            name=item.name,
            amount=item.amount,
            unit=item.unit,
        )
        db.add(shopping_item)
        created.append(shopping_item)

    db.commit()
    for shopping_item in created:
        db.refresh(shopping_item)
    return created


@router.post("/move-bought-to-fridge", summary="Перенести купленные товары в холодильник")
def move_bought_to_fridge(
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Переносит все купленные позиции в холодильник и удаляет их из списка.

    Продукт привязывается к справочнику, если он там есть; иначе сохраняется
    как есть (``force=True``) — это удобно для товаров вне каталога.
    """
    bought = [item for item in _user_items(db, current_user.id) if item.is_bought]
    expires_at = date.today() + timedelta(days=DEFAULT_FRIDGE_SHELF_LIFE_DAYS)

    moved = 0
    for item in bought:
        prepared = prepare_user_product(
            db,
            product_name=item.name,
            quantity=Decimal(str(item.amount)),
            unit=item.unit,
            expires_at=expires_at,
            force=True,
        )
        db.add(
            UserProduct(
                user_id=current_user.id,
                product_name=prepared.product_name,
                ingredient_id=prepared.ingredient_id,
                quantity=prepared.quantity,
                unit=prepared.unit,
                expires_at=prepared.expires_at,
            )
        )
        db.delete(item)
        moved += 1

    db.commit()
    return {"ok": True, "moved": moved}


@router.patch("/{item_id}", response_model=ShoppingItemRead)
def update_shopping_item(
    item_id: int,
    payload: ShoppingItemUpdate,
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> ShoppingItem:
    """Отметить позицию купленной (или снять отметку)."""
    item = db.get(ShoppingItem, item_id)
    if item is None or item.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Shopping item not found")

    item.is_bought = payload.is_bought
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{item_id}")
def delete_shopping_item(
    item_id: int,
    current_user: Annotated[User, Depends(require_user)],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Удалить позицию из списка покупок."""
    item = db.get(ShoppingItem, item_id)
    if item is None or item.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Shopping item not found")

    db.delete(item)
    db.commit()
    return {"ok": True, "deleted_item_id": item_id}
