"""
Лемматизация русских слов через pymorphy3 и сравнение названий с опечатками.

Приводит слово к начальной форме:
  «яйца» → «яйцо», «яиц» → «яйцо», «молоко» → «молоко», «молочко» → «молочко».

``is_match`` дополнительно терпит опечатки: «малако» находит «молоко»,
«яицо» — «яйцо», «памедор» — «помидор». Для этого переиспользуется
``fuzzy_match_key`` из ``product_normalizer`` (похожие гласные сводятся к
одной букве) и ``difflib.SequenceMatcher`` (порог ``FUZZY_MATCH_RATIO``).

Используется в matcher.py и cooker.py для сравнения ингредиентов.
"""
import re
from difflib import SequenceMatcher
from functools import lru_cache

try:
    import pymorphy3

    # Единственный экземпляр анализатора на весь процесс (создаётся долго)
    _morph = pymorphy3.MorphAnalyzer()
except Exception:
    _morph = None

# Порог схожести difflib для слов с опечатками: «малако» ↔ «молоко»,
# «памедор» ↔ «помидор». Ниже порога слова считаются разными.
FUZZY_MATCH_RATIO = 0.78
# Нечёткое сравнение применяется только к словам от 4 букв: короткие
# «сор»/«сыр» и «сок»/«суп» не должны давать ложных срабатываний.
FUZZY_MATCH_MIN_LENGTH = 4


@lru_cache(maxsize=1024)
def lemmatize_word(word: str) -> str:
    """Лемматизирует одно слово. Кэширует результаты."""
    if not word:
        return ""
    # Оставляем только буквы и цифры (убираем эмодзи, знаки)
    cleaned = re.sub(r"[^\wа-яё]", "", word.lower()).strip()
    if not cleaned:
        return ""
    if _morph is None:
        return cleaned
    parsed = _morph.parse(cleaned)
    if not parsed:
        return cleaned
    return parsed[0].normal_form.lower()


def lemmatize(text: str) -> str:
    """
    Лемматизирует фразу (несколько слов через пробел).
    Возвращает строку из лемм, разделённых пробелом.
    """
    if not text:
        return ""
    words = text.strip().split()
    return " ".join(lemmatize_word(w) for w in words if w)


@lru_cache(maxsize=2048)
def _fuzzy_key(word: str) -> str:
    """Ключ ``fuzzy_match_key`` для слова (кэшируется).

    Импорт внутри функции: ``product_normalizer`` сам импортирует
    ``lemmatizer`` на уровне модуля, поэтому импорт сверху создал бы цикл.
    """
    from app.services.product_normalizer import fuzzy_match_key

    return fuzzy_match_key(word)


@lru_cache(maxsize=4096)
def _is_word_fuzzy_match(word_a: str, word_b: str) -> bool:
    """Сравнивает два слова с опечатками через ``difflib``.

    Сначала слова сводятся к ``fuzzy_match_key``, затем сравниваются
    ``SequenceMatcher``: «малако» → «молоко» (одинаковый ключ), «памедор» →
    «помидор» (схожесть 0.93). Слова короче ``FUZZY_MATCH_MIN_LENGTH``
    нечётко не сравниваются, чтобы «сор»/«сыр» и «сок»/«суп» не совпадали.
    """
    if word_a == word_b:
        return True
    if min(len(word_a), len(word_b)) < FUZZY_MATCH_MIN_LENGTH:
        return False
    key_a = _fuzzy_key(word_a)
    key_b = _fuzzy_key(word_b)
    if key_a == key_b:
        return True
    return SequenceMatcher(None, key_a, key_b).ratio() >= FUZZY_MATCH_RATIO


def _is_phrase_fuzzy_match(a: str, b: str) -> bool:
    """Нечётко сравнивает фразы: каждому слову короткой ищется пара в длинной.

    «малако простоквашино» ↔ «молоко» → True: слово «молоко» находится
    нечётко среди слов продукта, лишние слова (бренд) не мешают.
    """
    words_a = a.split()
    words_b = b.split()
    if not words_a or not words_b:
        return False
    if len(words_a) > len(words_b):
        words_a, words_b = words_b, words_a
    remaining = list(words_b)
    for word in words_a:
        for index, candidate in enumerate(remaining):
            if _is_word_fuzzy_match(word, candidate):
                del remaining[index]
                break
        else:
            return False
    return True


@lru_cache(maxsize=4096)
def is_match(text_a: str, text_b: str) -> bool:
    """
    Проверяет, совпадают ли два названия после лемматизации.

    Учитывает частичное совпадение (одно содержится в другом) и опечатки:
    слова сводятся к ``fuzzy_match_key`` и сравниваются ``difflib``.

    Примеры:
        is_match("яйца", "яйцо") → True
        is_match("молоко", "молочко") → True (благодаря частичному)
        is_match("малако", "молоко") → True (опечатка)
        is_match("памедор", "помидор") → True (опечатка)
        is_match("сор", "сыр") → False (слишком короткие слова)
        is_match("яйца", "молоко") → False
    """
    a = lemmatize(text_a)
    b = lemmatize(text_b)
    if not a or not b:
        return False
    if a == b:
        return True
    # Частичное совпадение — если одно слово содержится в другом
    if a in b or b in a:
        return True
    return _is_phrase_fuzzy_match(a, b)
