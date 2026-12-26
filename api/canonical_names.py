"""Канонические названия карточек через DeepSeek + кеш.

Сырые заголовки магазинов («POCO / Смартфон C85 4G 8 ГБ 256 ГБ с NFC…»)
превращаются в одно имя на модель: «Смартфон POCO C85, 8/256».
Кеш хранится в api/name_cache.json, модель вызывается только для новых заголовков.
"""
import json
import os
import threading

import deepseek_client
from product_names import card_name, card_key

CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "name_cache.json")

_lock = threading.Lock()
_cache = {}
_loaded = False

SYSTEM = (
    "Ты приводишь названия товаров из интернет-магазинов к одному аккуратному виду. "
    "Для каждого заголовка верни короткое каноническое название карточки.\n"
    "Правила:\n"
    "— формат: «Тип Бренд Модель, Память». Пример: «Смартфон POCO C85, 8/256», "
    "«Ноутбук Honor MagicBook X16, 16/512», «Наушники JBL Tune 770NC».\n"
    "— убери цвет, «Ростест», «Global», «Nano-SIM», подарки, «с наушниками», "
    "описания характеристик (экран, процессор, батарея, NFC, Гц, мАч) и прочий маркетинг.\n"
    "— у одной и той же модели должны получаться ОДИНАКОВЫЕ имена, даже если магазины "
    "написали по-разному: «Xiaomi POCO C85 8/256GB» и «POCO C85 4G 8 ГБ 256 ГБ» — "
    "это «Смартфон POCO C85, 8/256».\n"
    "— бренд пиши один раз, как принято: POCO (а не Xiaomi POCO), Redmi, realme, TECNO, "
    "HUAWEI → Huawei.\n"
    "— память в виде «8/256» (ОЗУ/накопитель); если указана только одна цифра — «256 ГБ». "
    "Не путай номер модели с памятью: TECNO Spark Go 3 с 3/64 — это «TECNO Spark Go 3, 3/64».\n"
    "— ничего не выдумывай; если название — мусор без модели, исправь максимально близко.\n"
    "Ответь только JSON: {\"items\": [{\"id\": 1, \"name\": \"…\"}]}."
)


def _load():
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as handle:
            _cache.update(json.load(handle))
    except Exception:
        pass


def _save():
    try:
        with open(CACHE_PATH, "w", encoding="utf-8") as handle:
            json.dump(_cache, handle, ensure_ascii=False, indent=1)
    except Exception as error:
        print(f"[names] не сохранил кеш: {error}")


def _ask(titles):
    """Спрашивает у модели названия для пачки заголовков. Возвращает {raw: clean}."""
    payload = [{"id": index + 1, "raw": title[:200]} for index, title in enumerate(titles)]
    user = "Заголовки магазинов:\n" + json.dumps(payload, ensure_ascii=False)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ]
    answer = deepseek_client.chat(messages, temperature=0.1, max_tokens=6000)
    data = deepseek_client.extract_json(answer)

    entries = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = data.get("items") or data.get("names") or data.get("result") or []

    result = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        number = entry.get("id")
        name = (entry.get("name") or entry.get("clean") or "").strip()
        if not name:
            continue
        if isinstance(number, int) and 1 <= number <= len(titles):
            result[titles[number - 1]] = name[:120]
        elif entry.get("raw") in titles:
            result[entry["raw"]] = name[:120]
    return result


_warming = False


def _fill(missing):
    """Досчитывает имена пачками через DeepSeek (вызывается без удержания _lock)."""
    for start in range(0, len(missing), 12):
        chunk = missing[start:start + 12]
        try:
            got = _ask(chunk)
        except Exception as error:
            print(f"[names] модель не ответила: {error}")
            got = {}
        with _lock:
            for raw in chunk:
                clean = got.get(raw)
                if not clean:
                    clean = card_name(raw) or raw[:100]
                _cache[raw] = clean
            _save()


def names_map(titles, allow_llm: bool = True):
    """{сырой заголовок: каноническое имя}.

    allow_llm=False — быстро, только кеш и правила: каталог не ждёт DeepSeek.
    """
    titles = [title for title in dict.fromkeys(titles) if title]
    if not titles:
        return {}

    _load()
    with _lock:
        missing = [title for title in titles if title not in _cache]

    if missing and allow_llm:
        _fill(missing)

    with _lock:
        return {title: _cache.get(title) or card_name(title) or title for title in titles}


def warm_async(titles):
    """Фоновое досчитывание имён для новых заголовков (не блокирует запрос)."""
    global _warming
    titles = [title for title in dict.fromkeys(titles) if title]
    if not titles:
        return
    _load()
    with _lock:
        missing = [title for title in titles if title not in _cache]
        if not missing or _warming:
            return
        _warming = True

    def job():
        global _warming
        try:
            _fill(missing)
        finally:
            with _lock:
                _warming = False

    threading.Thread(target=job, daemon=True, name="names-warm").start()


def clean(title):
    return names_map([title]).get(title, title)


def key(clean_name):
    """Ключ группировки из канонического названия: без типа товара, цвета и шума."""
    return card_key(clean_name)
