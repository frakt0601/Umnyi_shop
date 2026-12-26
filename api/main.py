import hashlib
import json
from urllib.parse import quote
import re
import sys
import time

from fastapi import Body, FastAPI, Depends, HTTPException, Query, Response
from urllib.parse import urlparse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from database import SessionLocal, ItemDB, Base, engine
from parsers.manager import search_all_stores, search_models, detect_category, shops_for_text
import gigachat_client
import deepseek_client
from product_names import card_name, card_key
import canonical_names
import categories


# Инициализация


def _llm_chat(*args, **kwargs):
    """DeepSeek, если ключ задан в .env, иначе GigaChat."""
    if deepseek_client.available():
        return deepseek_client.chat(*args, **kwargs)
    return gigachat_client.chat(*args, **kwargs)

Base.metadata.create_all(bind=engine)


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

app = FastAPI(
    title="Умный шоппинг API",
    description="Бэкенд сервиса сравнения цен с парсингом Wildberries, Ozon и Яндекс Маркета",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _item_to_dict(item: ItemDB) -> dict:
    return {
        "id": item.id,
        "title": item.name,
        "shop": item.shop_name,
        "price": item.price,
        "product_url": item.product_url,
        "image_url": item.image_url,
        "rating": item.rating,
        "reviews_count": item.reviews_count,
        "seller_name": getattr(item, "seller_name", "") or "",
        "seller_rating": float(getattr(item, "seller_rating", 0.0) or 0.0),
        "stock_count": getattr(item, "stock_count", None),
        "warranty": getattr(item, "warranty", "") or "",
        "return_policy": getattr(item, "return_policy", "") or "",
    }


# Поиск и каталог


@app.get("/search")
def search_products(
    query: str = Query(..., min_length=2, description="Запрос из поисковой строки сайта"),
    force_parse: bool = Query(True, description="Запускать ли живой парсинг магазинов"),
    limit: int = Query(5, ge=1, le=20, description="Сколько товаров брать с каждого магазина"),
    db: Session = Depends(get_db),
):
    clean_query = query.strip()

    if force_parse:
        parsed_data = search_all_stores(query=clean_query, limit_per_store=limit)
        if parsed_data["items"]:
            return parsed_data

    # Учитываем порядок слов и окончания.
    wanted = [token for token in _normalize(clean_query).split() if len(token) > 1] or _normalize(clean_query).split()
    db_items = [
        item for item in db.query(ItemDB).order_by(ItemDB.price.asc()).all()
        if _title_matches(item.name or "", wanted)
    ]
    formatted_items = [_item_to_dict(item) for item in db_items]

    return {
        "query": clean_query,
        "total_found": len(formatted_items),
        "best_price": formatted_items[0] if formatted_items else None,
        "items": formatted_items,
    }


@app.get("/items")
def get_all_saved_items(limit: int = 50, db: Session = Depends(get_db)):
    db_items = db.query(ItemDB).order_by(ItemDB.id.desc()).limit(limit).all()
    return [_item_to_dict(item) for item in db_items]


# Минимум предложений перед запуском парсеров.
MIN_RESULTS = 3
# Повторный запуск парсинга — не чаще раза в 10 минут.
PARSE_COOLDOWN = 600
_recent_parses: dict[str, float] = {}


def _may_parse(query: str) -> bool:
    last = _recent_parses.get(query.lower())
    return last is None or (time.time() - last) > PARSE_COOLDOWN


def _mark_parsed(query: str) -> None:
    _recent_parses[query.lower()] = time.time()


def _normalize(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^0-9a-zа-я]+", " ", text)
    return " ".join(text.split())


def _word_matches(query_word: str, title_word: str) -> bool:
    """Слово запроса совпадает с словом названия без точного окончания.

    Сравниваем не только подстроки, но и общую основу: «сковородка» ↔ «сковорода»,
    «антипригарная» ↔ «антипригарным». Разрешаем расхождение только в последних
    двух символах и требуем общий префикс минимум из четырёх букв.
    """
    if not query_word or not title_word:
        return False
    if query_word in title_word:
        return True
    # Ограничиваем совпадения по коротким частям слов.
    if abs(len(query_word) - len(title_word)) > 2:
        return False
    # Обратное совпадение учитываем только для слов от четырёх букв.
    if len(title_word) >= 4 and title_word in query_word:
        return True
    if len(query_word) < 4 or len(title_word) < 4:
        return False
    common = 0
    for left, right in zip(query_word, title_word):
        if left != right:
            break
        common += 1
    shorter = min(len(query_word), len(title_word))
    return common >= 4 and common >= shorter - 2


def _title_matches(title: str, wanted_words) -> bool:
    words = _normalize(title).split()
    return all(
        any(_word_matches(word, title_word) for title_word in words)
        for word in wanted_words
    )


def _group_items(items):
    """Одна модель — одна карточка. Имена сводит DeepSeek (кеш в name_cache.json)."""
    titles = [item.name for item in items if item.name]
    # Новые названия обновляются в фоне.
    names = canonical_names.names_map(titles, allow_llm=False)
    canonical_names.warm_async(titles)
    groups = {}
    for item in items:
        clean = names.get(item.name) or card_name(item.name) or item.name
        key = card_key(clean) or _normalize(clean)
        groups.setdefault(key, []).append(item)
    return [{"key": key, "items": group} for key, group in groups.items()]


def _offer_sort_key(item):
    # Предложения с отзывами идут выше.
    reviews = int(item.reviews_count or 0)
    return (0 if reviews > 0 else 1, float(item.price))


def _build_product(group, title: str | None = None):
    items = group["items"]
    if not title:
        mapping = canonical_names.names_map([item.name for item in items if item.name], allow_llm=False)
        names = [mapping.get(item.name) or card_name(item.name) for item in items if item.name]
        title = max(set(names), key=names.count) if names else "Товар"
    product_title = title
    offers = [
        {
            "shop": item.shop_name,
            "price": float(item.price),
            "productUrl": item.product_url or "",
            "rating": float(item.rating or 0.0),
            "reviewsCount": int(item.reviews_count or 0),
            "sellerName": getattr(item, "seller_name", "") or "",
            "sellerRating": float(getattr(item, "seller_rating", 0.0) or 0.0),
            "stockCount": getattr(item, "stock_count", None),
            "warranty": getattr(item, "warranty", "") or "",
            "returnPolicy": getattr(item, "return_policy", "") or "",
        }
        for item in sorted(items, key=_offer_sort_key)
    ]
    ratings = [offer["rating"] for offer in offers if offer["rating"] > 0]
    shops = {offer["shop"] for offer in offers}

    # Берём первое доступное изображение.
    image = ""
    for item in items:
        if getattr(item, "image_url", ""):
            image = item.image_url
            break

    category_values = [item.category for item in items if getattr(item, "category", "")]
    subcategory_values = [item.subcategory for item in items if getattr(item, "subcategory", "")]
    category = max(set(category_values), key=category_values.count) if category_values else ""
    subcategory = max(set(subcategory_values), key=subcategory_values.count) if subcategory_values else ""
    reviews_total = sum(int(item.reviews_count or 0) for item in items)

    return {
        "id": hashlib.md5(group["key"].encode("utf-8")).hexdigest()[:10],
        "title": product_title,
        "image": image,
        "minPrice": offers[0]["price"],
        "shops": len(shops),
        "shopNames": sorted(shops),
        "rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
        "category": category,
        "subcategory": subcategory,
        "reviewsTotal": reviews_total,
        "offers": offers,
    }


def _sort_products(products, sort: str):
    """Сортировка карточек каталога. sort: relevance | price-asc | price-desc | rating | reviews."""
    if sort == "price-desc":
        return sorted(products, key=lambda item: -(item.get("minPrice") or 0))
    if sort == "rating":
        return sorted(products, key=lambda item: (-(item.get("rating") or 0), item.get("minPrice") or 0))
    if sort == "reviews":
        return sorted(products, key=lambda item: (-(item.get("reviewsTotal") or 0), item.get("minPrice") or 0))
    if sort == "price-asc":
        return sorted(products, key=lambda item: item.get("minPrice") or 0)
    # Сортировка по отзывам, рейтингу и цене.
    return sorted(
        products,
        key=lambda item: (-(item.get("reviewsTotal") or 0), -(item.get("rating") or 0), item.get("minPrice") or 0),
    )


@app.get("/products")
def products(
    query: str = Query(..., min_length=2, description="Запрос из поисковой строки сайта"),
    limit: int = Query(5, ge=1, le=20, description="Сколько товаров брать с каждого магазина"),
    auto_parse: bool = Query(True, description="Запускать парсеры, если товаров мало"),
    category: str = Query("", description="Фильтр по категории"),
    subcategory: str = Query("", description="Фильтр по подкатегории"),
    sort: str = Query("relevance", description="relevance | price-asc | price-desc | rating | reviews"),
    db: Session = Depends(get_db),
):
    clean_query = query.strip()
    tokens = [token for token in _normalize(clean_query).split() if len(token) > 1]

    def find_items():
        # Все слова запроса должны совпасть с учётом окончаний.
        wanted = tokens or _normalize(clean_query).split()
        return [
            item for item in db.query(ItemDB).order_by(ItemDB.price.asc()).all()
            if _title_matches(item.name or "", wanted)
        ]

    items = find_items()
    parsed = False

    # При неудаче пробуем поиск по первому слову.
    if not items and len(tokens) > 1:
        tokens = tokens[:1]
        items = find_items()

    # При нехватке результатов запускаем парсеры с ограничением частоты.
    if auto_parse and len(items) < MIN_RESULTS and _may_parse(clean_query):
        try:
            search_query = " ".join(tokens) or clean_query
            print(f"[API] По «{clean_query}» нашлось {len(items)} — запускаем парсеры по «{search_query}»")
            search_all_stores(query=search_query, limit_per_store=limit)
            _mark_parsed(clean_query)
            parsed = True
        except Exception as error:  # noqa: BLE001
            print(f"[API] Парсеры не сработали: {error}")
        items = find_items()

    groups = _group_items(items) if items else []

    result = [_build_product(group) for group in groups]
    if category:
        result = [product for product in result if product.get("category") == category]
    subcategories = sorted({product["subcategory"] for product in result if product.get("subcategory")})
    if subcategory:
        result = [product for product in result if product.get("subcategory") == subcategory]
    result = _sort_products(result, sort)

    return {
        "query": clean_query,
        "total": len(result),
        "parsed": parsed,
        "items": result,
        "subcategories": subcategories,
    }


@app.get("/catalog")
def catalog(
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=50),
    category: str = Query("", description="Фильтр по категории"),
    subcategory: str = Query("", description="Фильтр по подкатегории"),
    sort: str = Query("relevance", description="relevance | price-asc | price-desc | rating | reviews"),
    ids: str = Query("", description="id через запятую — вернуть только эти карточки (избранное)"),
    db: Session = Depends(get_db),
):
    items = db.query(ItemDB).all()
    categories.warm_async()  # Категории новых товаров определяются в фоне.

    if category:
        items = [item for item in items if (item.category or "") == category]

    products = [_build_product(group) for group in _group_items(items)]
    subcategories = sorted({product["subcategory"] for product in products if product.get("subcategory")})

    if subcategory:
        products = [product for product in products if product.get("subcategory") == subcategory]
    if ids:
        wanted = {value.strip() for value in ids.split(",") if value.strip()}
        products = [product for product in products if product["id"] in wanted]

    products = _sort_products(products, sort)
    start = (page - 1) * limit
    page_items = products[start:start + limit]

    return {
        "page": page,
        "total": len(products),
        "hasMore": start + len(page_items) < len(products),
        "items": page_items,
        "subcategories": subcategories,
    }


# Умный поиск и сравнение моделей

SMART_SYSTEM = (
    "Ты — помощник по выбору товаров в сервисе «Умный Шопинг». "
    "Сегодня {today}. Учитывай только технику, которая продаётся сейчас. "
    "Пользователь описывает, что хочет купить. Ты сравниваешь 3-4 реальные модели "
    "и коротко объясняешь, какая лучше и где её искать. "
    "Отвечай только на русском языке, без вступлений и извинений. "
    "Не упоминай источники, сайты, базы, парсеры, инструменты и ИИ-модель. "
    "Не пиши о недостающих данных и не проси уточнить характеристики. "
    "Всегда возвращай один JSON-объект (не массив), без пояснений вокруг него."
)

SMART_TEMPLATE = """Запрос пользователя: {query}
{live_block}

Подбери 3-4 модели, которые подходят под запрос, и сравни их.

Верни один JSON-объект строго такого вида:
{{
  "summary": "одно-два предложения, что важно в этом запросе",
  "devices": [
    {{
      "name": "бренд и модель",
      "pros": ["короткий плюс этой модели по сравнению с остальными"],
      "specs": [
        {{"key": "название характеристики", "value": "значение"}}
      ]
    }}
  ],
  "best": "какая модель лучше и почему, одно-два предложения",
  "where": "где искать: конкретные площадки или тип магазина"
}}

Требования:
- если ниже есть список реальных товаров из магазинов, выбирай модели ТОЛЬКО из него и бери названия дословно: это то, что продаётся сейчас;
- у всех моделей одинаковый набор характеристик, не больше 5 строк, значения коротко (без пояснений);
- характеристики по делу: экран, батарея, память, вес, гарантия — то, что важно для этого товара;
- не пиши варианты через слэш («16/32 ГБ»): указывай одну реальную конфигурацию;
- тип товара бери строго из запроса: просили планшет — предлагай планшеты, а не ноутбуки;
- типовые параметры (вес, гарантия, объём памяти) указывай конкретно;
- если характеристики нет — просто не включай эту строку: не пиши «уточняется», «нет данных», «неизвестно» и не проси уточнить характеристики;
- не упоминай источники, сайты, базы, парсеры, инструменты и модель; просто давай готовое сравнение;
- цены НЕ указывай: их подставит сервис из реальных магазинов;
- если в списке нет товаров строго в рамках бюджета, выбери ближайшие по цене и честно скажи об этом в summary; пустой список недопустим, если данные есть;
- в pros добавь 1-2 коротких плюса этой модели именно относительно других из списка («камера лучше, чем у …», «легче и компактнее», «дольше держит заряд»);
- если запрос непонятный, верни одну модель-пример и коротко спроси о бюджете или сценарии использования (не о характеристиках)."""


def _device_specs(device: dict):
    """Характеристики могут прийти списком пар или обычным словарём."""
    raw_specs = device.get("specs") or device.get("характеристики") or device.get("specs_list")
    if isinstance(raw_specs, dict):
        return [{"key": str(key), "value": str(value)} for key, value in raw_specs.items()]
    return raw_specs or []


def _split_spec(key: str, value: str):
    """DeepSeek любит писать «Экран: 6.1\"; Процессор: A15; ...» одной строкой — режем на строки."""
    parts = [part.strip() for part in value.split(";") if part.strip()]
    if len(parts) <= 1:
        return [{"key": key, "value": value}]
    result = []
    for part in parts:
        if ":" in part:
            head, tail = part.split(":", 1)
            if 0 < len(head.strip()) <= 30:
                result.append({"key": head.strip(), "value": tail.strip()[:120]})
                continue
        result.append({"key": key, "value": part[:120]})
    return result


def _normalize_smart(raw: dict) -> dict:
    if isinstance(raw, list):
        raw = {"devices": [item for item in raw if isinstance(item, dict)]}

    devices = []
    for device in raw.get("devices") or raw.get("товары") or []:
        if not isinstance(device, dict):
            continue
        specs = []
        for spec in _device_specs(device):
            if isinstance(spec, dict) and spec.get("key"):
                for piece in _split_spec(str(spec["key"])[:60], str(spec.get("value", ""))[:300]):
                    specs.append({"key": piece["key"][:60], "value": piece["value"][:120]})
            elif isinstance(spec, (list, tuple)) and len(spec) == 2:
                specs.append({"key": str(spec[0])[:60], "value": str(spec[1])[:120]})
        name = device.get("name") or device.get("model") or "Модель"
        raw_pros = device.get("pros") or device.get("плюсы") or []
        if isinstance(raw_pros, str):
            raw_pros = [raw_pros]
        pros = [str(item)[:110] for item in raw_pros if str(item).strip()][:3]

        devices.append(
            {
                "name": str(name)[:120],
                "pros": pros,
                "specs": specs[:8],
            }
        )
    return {
        "summary": str(raw.get("summary") or "").strip(),
        "devices": devices[:4],
        "best": str(raw.get("best") or "").strip(),
        "where": str(raw.get("where") or "").strip(),
        "clarify": str(raw.get("clarify") or "").strip()[:400],
    }


SANITY_RULES = (
    # Ключ характеристики, максимальное значение и единица.
    ("озу", 64, "ГБ"),
    ("ram", 64, "ГБ"),
    ("аккум", 30000, "мА·ч"),
    ("батар", 30000, "мА·ч"),
    ("вес", 3000, "г"),
)


def _suspicious_specs(devices) -> list:
    """Ищет только невозможные значения: «8/12 ГБ» — нормальный вариант, «16/32 ГБ» — нет."""
    problems = []
    for device in devices:
        for spec in device.get("specs", []):
            key = spec.get("key") or ""
            value = spec.get("value") or ""
            segments = [part.strip() for part in value.split(",")]

            for segment in segments:
                limit = _limit_for(key, segment)
                if limit is None:
                    continue
                if "rom" in segment.lower() or "встроен" in segment.lower():
                    continue
                numbers = [int(num) for num in re.findall(r"\d{1,6}", segment)]
                if any(num > limit for num in numbers):
                    problems.append(f"{device.get('name')}: {key} = {value}")
                    break
    return problems

def _fallback_devices(candidates, limit: int = 3):
    """Ответ модели пустой: берём товары из магазинов, чтобы таблица не была пустой."""
    devices = []
    seen = set()
    for item in candidates:
        key = re.sub(r"[^0-9a-zа-я]", "", item["title"].lower())[:30]
        if key in seen:
            continue
        seen.add(key)
        devices.append({
            "name": item["title"][:80],
            "pros": [],
            "specs": [{"key": "Магазин", "value": item["shop"]}, {"key": "Цена", "value": f"{item['price']} ₽"}],
        })
        if len(devices) >= limit:
            break
    return devices


def _named_tokens(model: str):
    words = re.sub(r"[^0-9a-zа-я ]", " ", model.lower()).split()
    return [word for word in words if len(word) >= 2 or word.isdigit()]


def _filter_named(devices, requested):
    """Если пользователь назвал конкретные модели — оставляем только их."""
    if not requested or not devices:
        return devices

    kept = []
    for device in devices:
        name = (device.get("name") or "").lower()
        name_flat = re.sub(r"[^0-9a-zа-я]", "", name)
        for model in requested:
            tokens = _named_tokens(model)
            if not tokens:
                continue
            hits = sum(1 for token in tokens if token in name or token in name_flat)
            if hits >= max(1, len(tokens) - 1):
                kept.append(device)
                break

    if kept and len(kept) < len(devices):
        print(f"[smart] убрал лишние модели: было {len(devices)}, осталось {len(kept)}")
    return kept or devices


def _verify_devices(data: dict) -> dict:
    """Второй проход: модель проверяет себя и возвращает исправленные характеристики."""
    problems = _suspicious_specs(data.get("devices", []))
    if not problems:
        return data

    print(f"[smart] перепроверка, спорные значения: {'; '.join(problems[:4])}")
    payload = json.dumps(
        {"devices": data["devices"], "summary": data.get("summary"), "best": data.get("best")},
        ensure_ascii=False,
    )
    try:
        fixed = _llm_chat(
            [
                {"role": "system", "content": SMART_SYSTEM},
                {"role": "user", "content": VERIFY_TEMPLATE.format(payload=payload[:4000])},
            ],
            temperature=0.1,
            max_tokens=3200,
        )
        checked = _normalize_smart(deepseek_client.extract_json(fixed))
    except Exception as error:
        print(f"[smart] перепроверка не удалась: {error}")
        return data

    if not checked.get("devices"):
        return data

    merged = _merge_verified(data, checked)
    merged["fixed"] = problems[:4]
    return merged


# Предельные значения характеристик.
LIMITS = (
    ("озу", 24),
    ("ram", 24),
    ("аккум", 20000),
    ("батар", 20000),
    ("вес", 2500),
)


def _limit_for(key: str, value: str = ""):
    haystack = (key + " " + value).lower()
    for needle, limit in LIMITS:
        if needle in haystack:
            return limit
    return None


def _clean_value(key: str, value: str) -> str:
    """Убирает невозможные варианты, реальные оставляет как есть: «8/12 ГБ» не трогаем."""
    segments = [part.strip() for part in value.split(",")]
    result = []

    for segment in segments:
        lowered = segment.lower()
        limit = _limit_for(key, segment)
        if limit is None or "rom" in lowered or "встроен" in lowered or "накопит" in lowered:
            result.append(segment)
            continue

        def repl(match):
            numbers = [int(num) for num in re.findall(r"\d{1,6}", match.group(0))]
            kept = [str(num) for num in numbers if num <= limit]
            return "/".join(kept) if kept else "уточняется"

        if re.search(r"\d+(?:\s*/\s*\d+)+", segment):
            result.append(re.sub(r"\d+(?:\s*/\s*\d+)+", repl, segment))
        else:
            numbers = [int(num) for num in re.findall(r"\d{1,6}", segment)]
            result.append("уточняется" if numbers and max(numbers) > limit else segment)

    return ", ".join(part for part in result if part) or "уточняется"

def _sanitize_devices(devices, query: str = ""):
    for device in devices:
        for spec in device.get("specs", []):
            spec["value"] = _clean_value(spec.get("key", ""), spec.get("value", ""))
    return devices


def _merge_verified(original: dict, checked: dict) -> dict:
    """Названия и цены оставляем из первого ответа, характеристики берём проверенные."""
    devices = []
    checked_devices = checked.get("devices") or []

    for index, device in enumerate(original.get("devices") or []):
        fixed = checked_devices[index] if index < len(checked_devices) else None
        if fixed and fixed.get("specs"):
            device["specs"] = fixed["specs"]
        devices.append(device)

    original["devices"] = devices
    original["verified"] = True
    return original


PRODUCT_TYPES = (
    ("планшет", "планшет"),
    ("телефон", "смартфон"),
    ("смартфон", "смартфон"),
    ("наушник", "наушники"),
    ("ноутбук", "ноутбук"),
    ("монитор", "монитор"),
    ("телевизор", "телевизор"),
    ("клавиатур", "клавиатура"),
    ("мышь", "мышь"),
    ("пылесос", "пылесос"),
    ("кофемашин", "кофемашина"),
    ("час", "смарт-часы"),
)


def _product_type(query: str) -> str:
    lowered = query.lower()
    for needle, name in PRODUCT_TYPES:
        if needle in lowered:
            return name
    return ""


@app.post("/smart")
def smart_search(payload: dict = Body(...)):
    """Ответ GigaChat: сравнение моделей таблицей и совет, что выбрать."""
    query = (payload.get("query") or "").strip()
    if len(query) < 2:
        return {"query": query, "error": "Слишком короткий запрос"}

    history = []
    for message in (payload.get("history") or [])[-6:]:
        role = message.get("role")
        text = (message.get("content") or "").strip()
        if role in ("user", "assistant") and text:
            history.append({"role": role, "content": text[:1500]})

    product_type = _product_type(query)
    hint = query[:400]
    if product_type:
        hint += f"\n\nКатегория строго: {product_type}. Все предложенные модели должны быть этой категории."

    requested = [str(item)[:60] for item in (payload.get("models") or []) if item]
    if requested:
        hint += (
            "\n\nПользователь сам назвал модели: "
            + ", ".join(requested)
            + ". Сравнивай ТОЛЬКО их, столько же штук. Третьи модели не добавляй."
        )

    system_prompt = SMART_SYSTEM.replace("{today}", time.strftime("%d %B %Y"))

    search_query = (payload.get("search_query") or "").strip() or _short_query(query)
    candidates = _live_candidates(search_query) if payload.get("live", True) else []

    # Бюджет извлекаем из исходного запроса.
    bounds = _price_range(query)
    if bounds and candidates:
        low, high = bounds
        in_range = [
            item for item in candidates
            if low <= item["price"] <= high * 1.15
        ]
        if in_range:
            candidates = in_range
        else:
            print(f"[smart] в бюджете {low}-{high} ничего не нашлось, оставляем весь список")

    candidates = _filter_candidates(candidates, product_type)

    if candidates:
        rows = "\n".join(
            f"- {item['title']} — {item['price']} ₽ ({item['shop']})" for item in candidates
        )
        live_block = (
            "\nРеальные товары, которые сейчас продаются (название — цена — магазин):\n"
            + rows
            + "\n"
        )
    else:
        live_block = ""

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    messages.append({
        "role": "user",
        "content": SMART_TEMPLATE.format(query=hint, live_block=live_block),
    })

    started = time.time()
    try:
        answer = _llm_chat(messages, temperature=0.25, max_tokens=3200)
    except Exception as error:
        print(f"[smart] GigaChat не ответил: {error}")
        return {"query": query, "error": "Модель сейчас недоступна", "details": str(error)[:300]}

    print(f"[smart-debug] ответ {len(answer)} символов, начинается: {answer[:80]!r}")
    try:
        raw = deepseek_client.extract_json(answer)
        print(f"[smart-debug] в сыром ответе моделей: {len(raw.get('devices') or [])}")
        data = _normalize_smart(raw)
    except Exception as error:
        print(f"[smart] JSON не разобрался: {error}")
        data = {
            "summary": "",
            "devices": [],
            "best": "",
            "where": "",
            "error": "Модель ответила в неожиданном формате",
        }

    data = _verify_devices(data)
    _sanitize_devices(data.get("devices", []), query)
    # Цены добавляются после получения предложений.
    if not data.get("devices") and candidates:
        # Повторяем запрос, если модель не выбрала товары.
        try:
            retry_hint = (
                hint
                + "\n\nВ списке могут быть товары вне бюджета — всё равно выбери 3 самых близких "
                "по цене и опиши их плюсы."
            )
            retry_messages = [{"role": "system", "content": system_prompt}]
            retry_messages.extend(history)
            retry_messages.append({
                "role": "user",
                "content": SMART_TEMPLATE.format(query=retry_hint, live_block=live_block),
            })
            retry_answer = _llm_chat(retry_messages, temperature=0.2, max_tokens=2400)
            retry_data = _normalize_smart(deepseek_client.extract_json(retry_answer))
            if retry_data.get("devices"):
                retry_data["query"] = query
                data = retry_data
                print("[smart] повторный запрос дал модели:", len(data["devices"]))
        except Exception as error:
            print(f"[smart] повтор не удался: {error}")

    if not data.get("devices") and candidates:
        data["devices"] = _fallback_devices(candidates)
        data["fallback"] = True
    data["devices"] = _filter_named(data.get("devices", []), requested)
    data["live"] = bool(candidates)
    data["query"] = query
    data["elapsed"] = round(time.time() - started, 1)
    return data

# Разбор запроса и проверка кандидатов


SMART_QUERY_SYSTEM = (
    "Ты разбираешь запрос покупателя. Верни JSON: "
    '{"search_query": "короткая фраза для интернет-магазина", "models": ["модели, которые покупатель назвал сам"]}. '
    "search_query — только тип товара и бренд, без прилагательных, бюджета и пожеланий. "
    "models — заполняй, только если человек явно сравнивает конкретные модели "
    "(«iphone 17 или vivo x300 pro»); иначе пустой список. "
    "Названия моделей пиши так, как их пишет человек, без кавычек."
)


TYPE_KEYWORDS = {
    "наушники": ("наушник", "earbuds", "tws", "airpods", "buds", "headphone", "гарнитур"),
    "смартфон": ("смартфон", "телефон", "phone", "5g", "сотов"),
    "планшет": ("планшет", "tablet", "pad ", "ipad"),
    "ноутбук": ("ноутбук", "laptop", "ноут"),
    "монитор": ("монитор", "monitor"),
    "телевизор": ("телевизор", "tv", "smart tv"),
    "часы": ("час", "watch", "смарт-час"),
    "пылесос": ("пылесос", "vacuum"),
    "кофемашина": ("кофемашин", "кофеварк", "coffee"),
}


def _filter_candidates(candidates, product_type: str, bounds=None):
    """Оставляет товары нужного типа и с правдоподобной ценой."""
    if not candidates:
        return candidates

    if product_type and product_type in TYPE_KEYWORDS:
        words = TYPE_KEYWORDS[product_type]
        filtered = [
            item for item in candidates
            if any(word in item["title"].lower() for word in words)
        ]
        if filtered:
            candidates = filtered

    prices = sorted(item["price"] for item in candidates if item["price"] > 0)
    if len(prices) >= 3:
        median = prices[len(prices) // 2]
        floor = median * 0.35
        candidates = [item for item in candidates if item["price"] >= floor]

    return candidates


LIVE_SHOPS = ["Wildberries", "Ozon", "Яндекс Маркет"]


def _price_range(query: str):
    """Достаёт из запроса границы бюджета: «от 60000 до 80000»."""
    numbers = [int(num.replace(" ", "")) for num in re.findall(r"\d[\d\s]{3,8}", query)]
    numbers = [num for num in numbers if 500 <= num <= 1_000_000]
    if len(numbers) >= 2:
        return min(numbers), max(numbers)
    if len(numbers) == 1 and ("до" in query.lower()):
        return 0, numbers[0]
    return None


def _live_candidates(query: str, limit: int = 14):
    """Реальные товары из магазинов: на них модель опирается, чтобы не выдумывать модели."""
    if not query:
        return []

    try:
        result = search_all_stores(query, limit_per_store=3, shops=LIVE_SHOPS, timeout=45)
    except Exception as error:
        print(f"[smart] живые данные не собрались: {error}")
        return []

    items = result.get("items") or []
    bounds = _price_range(query)
    if bounds:
        low, high = bounds
        items = [
            item for item in items
            if low <= float(item.get("price") or 0) <= high * 1.15
        ]

    seen = set()
    candidates = []
    for item in sorted(items, key=lambda row: float(row.get("price") or 0)):
        title = (item.get("title") or "").strip()
        key = re.sub(r"[^0-9a-zа-я]", "", title.lower())[:40]
        if not title or key in seen:
            continue
        seen.add(key)
        candidates.append({
            "title": title[:120],
            "shop": item.get("shop") or "",
            "price": int(float(item.get("price") or 0)),
        })
        if len(candidates) >= limit:
            break

    print(f"[smart] живых кандидатов: {len(candidates)}")
    return candidates


STOP_QUERY_WORDS = {
    "и", "с", "в", "на", "для", "до", "от", "по", "мне", "нужен", "нужна", "нужно",
    "хочу", "купить", "подбери", "найди", "пожалуйста", "чем", "что", "без", "или",
    "рублей", "руб", "цена", "недорого", "лучше", "хороший", "хорошая", "хорошей",
}


def _short_query(query: str) -> str:
    """Короткая фраза для магазинов: без бюджета и служебных слов."""
    text = re.sub(r"\b(до|от)\s*[\d\s]{3,9}", " ", query.lower())
    text = re.sub(r"[^\w\s-]", " ", text)
    words = [word for word in text.split() if word not in STOP_QUERY_WORDS and len(word) > 2]
    return " ".join(words[:3]) or query


@app.post("/smart/query")
def smart_query(payload: dict = Body(...)):
    query = (payload.get("query") or "").strip()
    if len(query) < 2:
        return {"query": query}

    try:
        raw = _llm_chat(
            [
                {"role": "system", "content": SMART_QUERY_SYSTEM},
                {"role": "user", "content": query[:300]},
            ],
            temperature=0.1,
            max_tokens=160,
        )
    except Exception as error:
        print(f"[smart] не удалось сократить запрос: {error}")
        return {"query": query, "error": "Модель недоступна"}

    models = []
    short = ""
    try:
        parsed = deepseek_client.extract_json(raw)
        short = str(parsed.get("search_query") or "").strip()
        models = [str(item).strip() for item in (parsed.get("models") or []) if str(item).strip()]
    except Exception as error:
        print(f"[smart] не разобрал разбор запроса: {error}")
        short = raw if isinstance(raw, str) else query

    short = re.sub(r"[^\w\s-]", " ", short).strip()
    short = " ".join(short.split()[:4])
    if not models and len(query.split()) > 3 and short:
        short = short.split()[0]

    return {"query": short or query, "models": models[:4], "original": query}

# Ссылки на поиск, если нет ссылки на карточку.
SEARCH_URLS = {
    "Wildberries": "https://www.wildberries.ru/catalog/0/search.aspx?search={}",
    "Ozon": "https://www.ozon.ru/search/?text={}",
    "Яндекс Маркет": "https://market.yandex.ru/search?text={}",
    "Lamoda": "https://www.lamoda.ru/catalogsearch/result/?q={}",
    "Лемана ПРО": "https://lemanapro.ru/search/?q={}",
    "Детский мир": "https://www.detmir.ru/search/?q={}",
    "Спортмастер": "https://www.sportmaster.ru/search/?text={}",
    "СберМаркет": "https://sbermarket.ru/search?keywords={}",
    "ВкусВилл": "https://vkusvill.ru/search/?q={}",
    "Читай-город": "https://www.chitai-gorod.ru/search?q={}",
    "Лабиринт": "https://www.labirint.ru/search/?q={}",
    "ВсеИнструменты": "https://www.vseinstrumenti.ru/search/?q={}",
    "Hoff": "https://hoff.ru/search/?q={}",
}


def _offer_view(item: dict, model: str) -> dict:
    """Приводит предложение парсера к виду, который ждёт фронтенд."""
    shop = item.get("shop") or ""
    url = item.get("product_url") or item.get("productUrl") or ""
    if not url:
        template = SEARCH_URLS.get(shop)
        if template:
            url = template.format(quote(model))
    return {
        "shop": shop,
        "title": item.get("title") or model,
        "price": float(item.get("price") or 0),
        "productUrl": url,
        "imageUrl": item.get("image_url") or item.get("imageUrl") or "",
        "rating": float(item.get("rating") or 0),
        "reviewsCount": int(item.get("reviews_count") or item.get("reviewsCount") or 0),
        "sellerName": item.get("seller_name") or item.get("sellerName") or "",
        "sellerRating": float(item.get("seller_rating") or item.get("sellerRating") or 0),
        "stockCount": item.get("stock_count") if item.get("stock_count") is not None else item.get("stockCount"),
        "warranty": item.get("warranty") or "",
        "returnPolicy": item.get("return_policy") or item.get("returnPolicy") or "",
    }


# Предложения магазинов и изображения


@app.post("/offers")
def offers_by_models(payload: dict = Body(...)):
    """Ищет в магазинах конкретные модели, которые посоветовала GigaChat."""
    models = [str(model)[:80] for model in (payload.get("models") or []) if model][:4]
    if not models:
        return {"models": [], "groups": [], "items": []}

    limit = int(payload.get("limit") or 8)
    try:
        joined = ((payload.get("query") or "") + " " + " ".join(models)).strip()
        offers_category = detect_category(joined)
        offers_shops = shops_for_text(joined)
        result = search_models(models, shops=offers_shops,
                               limit_per_store=max(1, min(limit, 8)), timeout=150,
                               query=payload.get("query") or "")
        result["category"] = offers_category
        result["shopsUsed"] = offers_shops
        for group in result.get("groups", []):
            group["items"] = [_offer_view(item, group["model"]) for item in group["items"]]
        return result
    except Exception as error:
        print(f"[offers] парсеры не отработали: {error}")
        return {"models": models, "groups": [], "items": [], "error": str(error)[:300]}

# Разрешённые хосты изображений.
IMAGE_HOSTS = (
    ".wbbasket.ru",
    ".ozone.ru",
    ".yandex.net",
    ".lamoda.ru",
    ".detmir.ru",
    ".hoff.ru",
    ".sportmaster.ru",
    ".vkusvill.ru",
    ".sbermarket.ru",
    ".lemanapro.ru",
    ".vseinstrumenti.ru",
    ".chitai-gorod.ru",
    ".labirint.ru",
)

_image_cache = {}


def _image_session():
    """Сессия без системного прокси: VPN ломает загрузку картинок."""
    import requests

    session = requests.Session()
    session.trust_env = False
    session.proxies = {"http": "", "https": ""}
    return session


@app.get("/image")
def image_proxy(url: str = Query(..., min_length=10)):
    """Отдаёт картинку товара: магазины не любят прямые запросы из браузера."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(status_code=400, detail="Только http и https")
    if not any(parsed.netloc.endswith(host) for host in IMAGE_HOSTS):
        raise HTTPException(status_code=400, detail="Хост не разрешён")

    cached = _image_cache.get(url)
    if cached:
        return Response(content=cached[0], media_type=cached[1], headers={"Cache-Control": "max-age=86400"})

    try:
        response = _image_session().get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Referer": f"{parsed.scheme}://{parsed.netloc}/",
                "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
            },
            timeout=(5, 15),
        )
    except Exception as error:
        print(f"[image] не удалось забрать {parsed.netloc}: {error}")
        raise HTTPException(status_code=502, detail="Картинка недоступна")

    if response.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Магазин вернул {response.status_code}")

    media_type = response.headers.get("Content-Type", "image/jpeg").split(";")[0]
    if not media_type.startswith("image/"):
        raise HTTPException(status_code=502, detail="Это не картинка")

    if len(_image_cache) > 400:
        _image_cache.clear()
    _image_cache[url] = (response.content, media_type)

    return Response(content=response.content, media_type=media_type, headers={"Cache-Control": "max-age=86400"})


# Подключение агента умного поиска.
from agent import router as agent_router

app.include_router(agent_router)

# Раздача frontend
# Публикуются только файлы frontend.
from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_FRONTEND = Path(__file__).resolve().parent.parent
if (_FRONTEND / "index.html").exists():
    app.mount("/css", StaticFiles(directory=str(_FRONTEND / "css")), name="frontend-css")
    app.mount("/js", StaticFiles(directory=str(_FRONTEND / "js")), name="frontend-js")

    @app.get("/")
    @app.get("/index.html")
    def frontend_root():
        return FileResponse(str(_FRONTEND / "index.html"))

    @app.get("/favicon.svg")
    def frontend_favicon():
        return FileResponse(str(_FRONTEND / "favicon.svg"))
