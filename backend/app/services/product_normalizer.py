"""Нормализация продуктов пользователя по справочнику ингредиентов.

Холодильник должен пополняться продуктами из белого списка каталога
ингредиентов: иначе опечатки и готовые блюда («Торт Прага») ломают подбор
рецептов. Модуль приводит пользовательское название к записи справочника
(по точному совпадению, синониму, леммам и нечёткому сравнению опечаток),
а при ``force=True`` разрешает сохранить продукт без привязки к справочнику
с предупреждением.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import get_close_matches

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Ingredient
from app.services.lemmatizer import lemmatize

# Текст ошибки для 400 Bad Request: продукта нет в справочнике, а пользователь
# не подтвердил принудительное добавление.
CATALOG_NOT_FOUND_DETAIL = (
    "Продукт не найден в справочнике. Проверьте написание или подтвердите добавление."
)
# Предупреждение в ответе, когда продукт сохранён без привязки к справочнику.
FORCED_PRODUCT_WARNING = "Продукт добавлен без привязки к справочнику"
# Единица по умолчанию для продукта, добавленного принудительно без веса.
DEFAULT_FORCED_UNIT = "шт"
# Порог нечёткого совпадения (difflib) при поиске продукта по опечатке.
FUZZY_MATCH_CUTOFF = 0.72

_PUNCTUATION_RE = re.compile(r"[^0-9a-zа-я]+", re.IGNORECASE)
_SPACES_RE = re.compile(r"\s+")

# Похоже звучащие гласные сводятся к одной букве, чтобы опечатки находились
# через difflib: «малако» → «молоко», «памедор» → «помидор», «яицо» → «яйцо».
_TYPO_KEY_TRANSLATION = str.maketrans(
    {
        "й": "и",
        "ы": "и",
        "е": "и",
        "э": "и",
        "а": "о",
        "я": "о",
        "ю": "у",
    }
)


class ProductNotInCatalog(ValueError):
    """Продукт не найден в справочнике, а пользователь не подтвердил добавление."""


@dataclass(frozen=True)
class PreparedUserProduct:
    """Продукт, готовый к сохранению в холодильник пользователя."""

    product_name: str
    ingredient_id: int | None
    quantity: Decimal | None
    unit: str | None
    expires_at: date
    warning: str | None = None


def normalize_product_name(name: str) -> str:
    """Приводит название продукта к сравнимому виду.

    Нижний регистр, ``ё`` → ``е``, пунктуация заменяется пробелом, повторные
    пробелы схлопываются: «Молоко 3,2%» → «молоко 3 2».
    """
    text = str(name or "").strip().lower().replace("ё", "е")
    text = _PUNCTUATION_RE.sub(" ", text)
    return _SPACES_RE.sub(" ", text).strip()


def fuzzy_match_key(name: str) -> str:
    """Ключ для нечёткого сравнения названий с опечатками.

    Похоже звучащие гласные сводятся к одной букве, поэтому «малако» и
    «молоко» дают одинаковый ключ, как и «памедор» с «помидор» и «яицо» с
    «яйцо».
    """
    return normalize_product_name(name).translate(_TYPO_KEY_TRANSLATION)


def ingredient_name_variants(ingredient: Ingredient) -> list[str]:
    """Название ингредиента справочника и его синонимы в сравнимом виде."""
    variants = [normalize_product_name(ingredient.name_normalized)]
    variants.extend(
        normalize_product_name(syn.synonym) for syn in ingredient.synonyms if syn.synonym
    )
    return [variant for variant in variants if variant]


def find_similar_ingredients(
    catalog: Sequence[Ingredient],
    name: str,
    *,
    cutoff: float = FUZZY_MATCH_CUTOFF,
    limit: int | None = None,
) -> list[Ingredient]:
    """Нечёткий поиск ингредиента по справочнику (опечатки: «малако» → «молоко»).

    ``difflib.get_close_matches`` сравнивает название сначала как есть, затем
    по ключу со сведёнными гласными. Совпадения возвращаются от самого
    похожего к менее похожему, без дублей; названия ингредиентов важнее
    синонимов при одинаковом написании.
    """
    normalized = normalize_product_name(name)
    if not normalized:
        return []

    # Сначала названия ингредиентов, затем синонимы — так при коллизии
    # написаний побеждает каноническое название.
    ordered_variants: list[tuple[Ingredient, str]] = []
    for ingredient in catalog:
        variant = normalize_product_name(ingredient.name_normalized)
        if variant:
            ordered_variants.append((ingredient, variant))
    for ingredient in catalog:
        for synonym in ingredient.synonyms:
            variant = normalize_product_name(synonym.synonym or "")
            if variant:
                ordered_variants.append((ingredient, variant))

    exact_variants: dict[str, Ingredient] = {}
    typo_variants: dict[str, Ingredient] = {}
    for ingredient, variant in ordered_variants:
        exact_variants.setdefault(variant, ingredient)
        typo_variants.setdefault(fuzzy_match_key(variant), ingredient)

    found: list[Ingredient] = []
    for variants, query in (
        (exact_variants, normalized),
        (typo_variants, fuzzy_match_key(normalized)),
    ):
        matches = get_close_matches(
            query,
            list(variants),
            n=limit or len(variants),
            cutoff=cutoff,
        )
        for match in matches:
            ingredient = variants[match]
            if ingredient not in found:
                found.append(ingredient)
        if limit is not None and len(found) >= limit:
            break

    return found[:limit] if limit is not None else found


def _name_tokens(name: str) -> set[str]:
    """Леммы слов названия — «яйца» и «яйцо» дают один и тот же набор."""
    return {token for token in lemmatize(normalize_product_name(name)).split() if token}


def _match_score(name: str, catalog_name: str) -> int:
    """Насколько пользовательское название похоже на запись справочника (0–4)."""
    normalized = normalize_product_name(name)
    catalog_normalized = normalize_product_name(catalog_name)
    if not normalized or not catalog_normalized:
        return 0
    if normalized == catalog_normalized:
        return 4
    name_tokens = _name_tokens(name)
    catalog_tokens = _name_tokens(catalog_name)
    if name_tokens and name_tokens == catalog_tokens:
        return 3
    if catalog_tokens and catalog_tokens <= name_tokens:
        # Пользователь дописал бренд: «молоко простоквашино» → «молоко».
        return 2
    if name_tokens and name_tokens <= catalog_tokens:
        # Пользователь указал только часть названия: «перец» → «перец черный».
        return 1
    return 0


def _catalog_ingredients(db: Session) -> list[Ingredient]:
    """Все ингредиенты справочника вместе с синонимами."""
    query = (
        select(Ingredient)
        .options(selectinload(Ingredient.synonyms))
        .order_by(Ingredient.id)
    )
    return list(db.scalars(query))


def find_catalog_ingredient(db: Session, name: str) -> Ingredient | None:
    """Ищет продукт в справочнике по названию, синонимам, леммам и опечаткам.

    Сначала проверяются точное имя/синоним и леммы (``pymorphy3``), затем —
    нечёткое сравнение (``difflib``), которое ловит опечатки: «малако» →
    «молоко», «яицо» → «яйцо», «памедор» → «помидор». Из совпадений выбирается
    самое точное, при равенстве — самое короткое название справочника.
    """
    if not normalize_product_name(name):
        return None

    catalog = _catalog_ingredients(db)

    best_score = 0
    best_length = 0
    best_ingredient: Ingredient | None = None
    for ingredient in catalog:
        variants = ingredient_name_variants(ingredient)
        score = max((_match_score(name, variant) for variant in variants), default=0)
        if score <= 0:
            continue
        length = len(normalize_product_name(ingredient.name_normalized))
        if score > best_score or (score == best_score and length < best_length):
            best_score, best_length, best_ingredient = score, length, ingredient

    if best_ingredient is not None:
        return best_ingredient

    # Ничего точного не нашли — пробуем распознать опечатку.
    similar = find_similar_ingredients(
        catalog, name, cutoff=FUZZY_MATCH_CUTOFF, limit=1
    )
    return similar[0] if similar else None


def prepare_user_product(
    db: Session,
    *,
    product_name: str,
    ingredient_id: int | None = None,
    quantity: Decimal | None = None,
    unit: str | None = None,
    expires_at: date,
    force: bool = False,
) -> PreparedUserProduct:
    """Проверяет продукт по справочнику и готовит запись для холодильника.

    * ``force=False`` (по умолчанию) — продукт обязан быть в справочнике
      (по ``ingredient_id``, названию или синониму), иначе поднимается
      ``ProductNotInCatalog`` и роутер возвращает 400 Bad Request;
    * ``force=True`` — продукт сохраняется с введённым пользователем названием,
      даже если его нет в каталоге: ``ingredient_id=None``, единица из запроса
      или ``"шт"``, плюс предупреждение в ответе.
    """
    clean_name = str(product_name or "").strip()
    clean_unit = str(unit or "").strip() or None

    ingredient: Ingredient | None = None
    if ingredient_id is not None:
        ingredient = db.get(Ingredient, ingredient_id)
        if ingredient is None and not force:
            raise ProductNotInCatalog(CATALOG_NOT_FOUND_DETAIL)

    if ingredient is None and clean_name:
        ingredient = find_catalog_ingredient(db, clean_name)
        if ingredient is None and not force:
            raise ProductNotInCatalog(CATALOG_NOT_FOUND_DETAIL)

    if ingredient is None and not clean_name:
        raise ProductNotInCatalog(CATALOG_NOT_FOUND_DETAIL)

    if ingredient is not None:
        return PreparedUserProduct(
            product_name=clean_name,
            ingredient_id=ingredient.id,
            quantity=quantity,
            unit=clean_unit,
            expires_at=expires_at,
        )

    return PreparedUserProduct(
        product_name=clean_name,
        ingredient_id=None,
        quantity=quantity,
        unit=clean_unit or DEFAULT_FORCED_UNIT,
        expires_at=expires_at,
        warning=FORCED_PRODUCT_WARNING,
    )
