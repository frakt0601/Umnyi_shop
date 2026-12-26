"""Агент умного поиска: модель сама вызывает инструменты — базу, парсеры, характеристики."""
import json
import re
import time
from datetime import datetime

from fastapi import APIRouter, Body
from sqlalchemy import and_, or_

import deepseek_client
from product_names import card_name, card_key
from database import ItemDB, ProductSpecDB, SessionLocal

router = APIRouter()

# Промпт и персонализация


AGENT_SYSTEM = (
    "Ты — агент умного поиска магазина «Умный Шопинг». Сегодня {today}. "
    "Твоя задача — сравнить товары для покупателя и сказать, что лучше.\n\n"
    "У тебя есть инструменты:\n"
    "1. search_database(query, limit) — ищет товары в нашей базе (быстро, можно пропустить).\n"
    "2. search_nanoreview(model) — ищет ТОЧНЫЕ характеристики модели на nanoreview.info "
    "(экран, процессор, камеры, батарея, ОС, вес). Вызывай ПЕРВЫМ для каждой модели.\n"
    "3. get_specs(name) — читает сохранённые характеристики модели из базы.\n"
    "4. save_specs(name, specs, full_specs) — сохраняет характеристики модели в базу. "
    "specs — краткие {\"key\": \"Экран\", \"value\": \"6.1 OLED\"}; full_specs — полная таблица из ответа search_nanoreview "
    "(список групп {group, items:[{key,value}]}). Передавай оба поля.\n"
    "5. sort_offers(offers, by) — сортирует предложения: by = price | rating | reviews.\n\n"
    "Если запрос слишком общий — есть только категория, без бюджета, требований и названных моделей "
    "(например «какой ноутбук лучше выбрать» или «посоветуй наушники») — НЕ подбирай модели наугад: "
    "задай короткий уточняющий вопрос в поле clarify и верни пустой devices: "
    '{"summary": "", "clarify": "Уточните, пожалуйста, бюджет и для чего нужен ноутбук: учёба и офис, игры или монтаж видео? Напишите свой вариант.", '
    '"devices": [], "best": "", "where": ""}. '
    "В clarify — 1–2 предложения с 2–3 конкретными вариантами (бюджет, сценарий использования). "
    "Если в запросе есть бюджет (например «до 110к») или хотя бы одно требование — отвечай как обычно, с devices.\n\n"
    "Если товар не модель (еда, напитки, корм, бытовая мелочь) и точных технических характеристик у него нет — "
    "не отказывайся: предложи 3 реальные позиции/бренда, которые продаются в магазинах, с краткими характеристиками "
    "(вес, состав, объём, материал). Не пиши «в базе нет позиций — сравнивать не из чего».\n\n"
    "Главное правило о названиях: если search_database по запросу что-то нашёл — названия моделей бери ТОЛЬКО из его результатов (поле name) "
    "и не добавляй бренды и модели по памяти. Нашлась одна подходящая модель — предложи одну; не добивай список до 2–4 выдуманными. "
    "Если search_database ничего не вернул — предложи 1–3 реальные позиции из своих знаний.\n\n"
    "Порядок работы:\n"
    "— search_database по запросу — если ничего не нашлось, это нормально: предложения магазинов "
    "подтянутся отдельно, после твоего ответа;\n"
    "— НЕ ищи товары в магазинах и не жди парсеров — отвечай сразу, таблицу показываем до поиска цен;\n"
    "— для каждой модели сначала search_nanoreview(name); если нашёл — сохрани все характеристики "
    "(и краткие specs, и full_specs) через save_specs и используй specs в таблице; "
    "если не нашёл — попробуй ближайшее название той же линейки (например iPhone 18 → iPhone 18 Pro), затем get_specs, затем свои знания, но не выдумывай числа;\n"
    "— если покупатель назвал конкретные модели — сравнивай только их, третьи не добавляй.\n\n"
    "Когда всё собрал, ответь ТОЛЬКО JSON без пояснений:\n"
    '{"summary": "одно предложение — что сравниваем", '
    '"devices": [{"name": "точное название модели", "pros": ["плюс 1", "плюс 2"], '
    '"specs": [{"key": "Экран", "value": "6.7 OLED 120 Гц"}]}], '
    '"best": "какая модель лучше и почему", "where": "где искать"}\n'
    "Правила для ответа: 1–4 модели — сколько реально нашлось; у всех одинаковый набор характеристик (5–8 строк); "
    "pros — 1–2 коротких преимущества относительно других моделей; "
    "цены в characteristics не пиши — их подставит система из предложений магазинов; "
    "пиши по-русски.\n\n"
    "Правила формулировок (обязательно): пиши только о товарах и выборе. "
    "Не упоминай инструменты, сайты, источники, базу, парсеры, поиск или ИИ-модель: "
    "никаких «nanoreview», «nano review», «на сайте», «в базе», «источник». "
    "Не пиши о недостающих данных и не проси уточнить характеристики: "
    "никаких «данных нет», «nanoreview не даёт», «версия Bluetooth неизвестна», "
    "«точная автономность не указана», «уточните точную автономность», "
    "«если нужен максимально точный набор характеристик — уточните». "
    "Используй доступные характеристики и просто не включай неизвестные строки. "
    "Поле clarify — только когда не хватает бюджета или сценария для подбора, "
    "а не для уточнения характеристик."
)



CATEGORY_TITLES = {
    "electronics": "Электроника",
    "audio": "Аудио и наушники",
    "appliances": "Бытовая техника",
    "clothing": "Одежда и обувь",
}


def _preferences_prompt(preferences, recent=None):
    """Строка в промпт + то, что реально учтено (для ответа клиенту)."""
    if not isinstance(preferences, dict):
        return "", None
    categories = [str(value)[:40] for value in (preferences.get("categories") or []) if value][:6]
    priorities = [str(value)[:40] for value in (preferences.get("priorities") or []) if value][:6]
    titles = [str(value)[:40] for value in (preferences.get("categoryTitles") or []) if value][:6]
    if not titles:
        titles = [CATEGORY_TITLES.get(value, value) for value in categories]
    recent = [str(value)[:120] for value in (recent or []) if value][:5]
    budget = None
    try:
        raw_budget = preferences.get("budget")
        if raw_budget is not None and str(raw_budget).strip() != "":
            parsed = int(float(str(raw_budget).replace(" ", "").replace(",", ".")))
            if parsed > 0:
                budget = parsed
    except (TypeError, ValueError):
        budget = None

    lines = []
    if titles:
        lines.append("- любимые категории: " + ", ".join(titles) +
                     ". При прочих равных отдавай предпочтение моделям из них;")
    if priorities:
        lines.append("- важнее при выборе: " + ", ".join(priorities) +
                     ". Учитывай эти приоритеты в сравнении, в плюсах и в вердикте best;")
    if recent:
        lines.append("- ранее спрашивал: " + "; ".join(recent) +
                     ". Используй как историю интересов, но текущий запрос важнее.")
    if budget:
        lines.append("- бюджет из профиля: до " + format(budget, ",d").replace(",", " ") + " ₽" +
                     ". Учитывай его, только если в текущем запросе не назван другой бюджет; " +
                     "явно указанный в запросе бюджет важнее.")
    if not lines:
        return "", None

    text = (
        "ПРЕДПОЧТЕНИЯ ПОЛЬЗОВАТЕЛЯ (из личного кабинета):\n" + "\n".join(lines) + "\n"
        "Если текущий запрос требует другого — выполняй запрос: предпочтения не отменяют бюджет "
        "и названные модели. Не выдумывай характеристики доставки, гарантии или возврата, если данных нет. "
        "Предпочтения используй только для выбора между подходящими моделями и для вердикта: "
        "не расширяй и не сужай список кандидатов из-за них и не делай лишних поисков."
    )
    return text, {"categories": titles, "priorities": priorities, "budget": budget}


_SOURCE_MENTION_RE = re.compile(r"nanoreview|nano\s*review|нано\s*ревью", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\s*\n+\s*")
_NO_DATA_MARKERS = (
    "нет данных", "данных нет", "нет точных", "неизвест", "недоступ", "отсутств",
    "не указан", "не указывает", "не сообщает", "не раскрыва", "не привед",
)


# Проверка ответа


def _is_meta_disclaimer(sentence: str) -> bool:
    """Служебные оговорки про источники/недостаток точных характеристик."""
    low = sentence.casefold().replace("ё", "е")
    if _SOURCE_MENTION_RE.search(low):
        return True
    topics = ("характеристик", "bluetooth", "автономност")
    if not any(topic in low for topic in topics):
        return False
    if "уточн" in low or "максимально точн" in low or "точный набор" in low:
        return True
    if "данн" in low and "нет" in low:
        return True
    return any(marker in low for marker in _NO_DATA_MARKERS)


def _clean_agent_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return " ".join(
        sentence.strip()
        for sentence in _SENTENCE_SPLIT_RE.split(text)
        if sentence.strip() and not _is_meta_disclaimer(sentence)
    ).strip()


def _is_empty_spec_value(value) -> bool:
    low = str(value or "").casefold().replace("ё", "е").strip(" .,;:")
    if not low or low in {"—", "-", "нет", "н/д", "nanoreview", "наноревью"}:
        return True
    return any(marker in low for marker in (
        "уточняется", "уточнить", "нет данных", "данных нет", "неизвест",
        "не указан", "nanoreview", "наноревью",
    ))


def _scrub_full_specs(groups) -> list:
    if not isinstance(groups, list):
        return []
    result = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        if _SOURCE_MENTION_RE.search(str(group.get("group") or "")):
            continue
        items = []
        for item in group.get("items") or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "").strip()
            value = str(item.get("value") or "").strip()
            if not key or not value:
                continue
            if _SOURCE_MENTION_RE.search(key) or _SOURCE_MENTION_RE.search(value):
                continue
            low = value.casefold().replace("ё", "е").strip(" .,;:—-–")
            if low in {"уточняется", "уточнить", "нет данных", "данных нет", "неизвестно",
                       "не указано", "не указан", "не указана", "н/д", "нет"}:
                continue
            items.append({"key": key, "value": value})
        if items:
            cleaned_group = dict(group)
            cleaned_group["items"] = items
            result.append(cleaned_group)
    return result


def _clean_agent_response(data: dict) -> dict:
    """Убирает из пользовательского текста мета-оговорки и пустые строки характеристик."""
    if not isinstance(data, dict):
        return data
    original_summary = str(data.get("summary") or "").strip()
    for field in ("summary", "best", "where", "clarify"):
        data[field] = _clean_agent_text(data.get(field))
    if original_summary and not data.get("summary"):
        data["summary"] = "Сравниваем подходящие модели по доступным характеристикам."

    for device in data.get("devices") or []:
        if not isinstance(device, dict):
            continue
        pros = []
        for item in device.get("pros") or []:
            cleaned = _clean_agent_text(item)
            if cleaned and not _is_empty_spec_value(cleaned):
                pros.append(cleaned)
        device["pros"] = pros[:3]
        specs = []
        for spec in device.get("specs") or []:
            if not isinstance(spec, dict):
                continue
            key = _clean_agent_text(spec.get("key"))
            value = _clean_agent_text(spec.get("value"))
            if not key or not value or _is_empty_spec_value(value):
                continue
            specs.append({"key": key, "value": value})
        device["specs"] = specs
        if "fullSpecs" in device:
            device["fullSpecs"] = _scrub_full_specs(device.get("fullSpecs"))
    return data


# Инструменты агента


def tool_nanoreview(model: str):
    """Характеристики модели с nanoreview.info. Логика — в parsers/nanoreview.py."""
    from parsers.nanoreview import parse as nano_parse

    return nano_parse(model)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_nanoreview",
            "description": "Ищет точные характеристики модели на nanoreview.info: экран, процессор, камеры, батарея, ОС, вес. Вызывай первым для каждой модели.",
            "parameters": {
                "type": "object",
                "properties": {"model": {"type": "string", "description": "название модели, например iPhone 18 Pro"}},
                "required": ["model"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_database",
            "description": "Ищет товары в нашей базе по названию. Возвращает модели с ценой от и магазинами.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "слова из названия товара"},
                    "limit": {"type": "integer", "description": "сколько моделей вернуть, по умолчанию 8"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_specs",
            "description": "Читает сохранённые в базе характеристики модели.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "название модели"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_specs",
            "description": "Сохраняет характеристики модели в базу product_specs (обновляет существующие).",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "название модели"},
                    "specs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "key": {"type": "string"},
                                "value": {"type": "string"},
                            },
                            "required": ["key", "value"],
                        },
                    },
                    "full_specs": {
                        "type": "array",
                        "description": "Полная таблица характеристик из search_nanoreview: [{group, items:[{key,value}]}]",
                        "items": {"type": "object"},
                    },
                },
                "required": ["name", "specs"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sort_offers",
            "description": "Сортирует предложения: by = price (дешевле), rating (выше рейтинг), reviews (больше отзывов).",
            "parameters": {
                "type": "object",
                "properties": {
                    "offers": {"type": "array", "items": {"type": "object"}},
                    "by": {"type": "string", "enum": ["price", "rating", "reviews"]},
                },
                "required": ["offers", "by"],
            },
        },
    },
]


def _key(name: str) -> str:
    """Ключ модели для product_specs: нижний регистр, без лишних знаков."""
    return re.sub(r"[^0-9a-zа-яё]+", " ", (name or "").lower()).strip()[:200]


def _words(text: str):
    return [word for word in re.findall(r"[0-9a-zа-яё]+", (text or "").lower()) if len(word) >= 3 or word.isdigit()]


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False)[:6000]


def tool_search_database(query: str, limit: int = 8, sort: str = "relevance"):
    """Ищет товары в базе и группирует предложения по названию.

    sort="relevance" — сначала совпадение слов запроса, затем популярность
    (отзывы), рейтинг и только потом цена; sort="price" — старый режим
    (самые дешёвые), оставлен для сравнения в тестах.
    """
    words = _words(query)[:5]
    if not words:
        return []
    db = SessionLocal()
    try:
        condition = and_(*[ItemDB.name.ilike(f"%{word}%") for word in words])
        rows = db.query(ItemDB).filter(condition).limit(400).all()
    finally:
        db.close()

    # Точное совпадение отсекает аксессуары с похожими названиями.
    phrase = " ".join(words)
    strict = [row for row in rows if phrase in _key(row.name or "")]
    if strict:
        rows = strict

    import canonical_names

    titles = [row.name for row in rows if row.name]
    canonical = canonical_names.names_map(titles, allow_llm=False)
    canonical_names.warm_async(titles)
    groups = {}
    for row in rows:
        name = (row.name or "").strip()
        if not name:
            continue
        # Используем те же ключи, что и в каталоге, сохраняя разные конфигурации.
        clean = canonical.get(name) or card_name(name) or name
        key = card_key(clean) or _key(clean)
        group = groups.setdefault(key, {
            "name": clean[:120],
            "min_price": None,
            "shops": [],
            "rating": row.rating or 0,
            "reviews": 0,
            "offers": 0,
        })
        price = float(row.price or 0)
        if price > 0 and (group["min_price"] is None or price < group["min_price"]):
            group["min_price"] = price
        if row.shop_name and row.shop_name not in group["shops"]:
            group["shops"].append(row.shop_name)
        group["offers"] += 1
        group["rating"] = max(group["rating"] or 0, row.rating or 0)
        group["reviews"] = max(group.get("reviews") or 0, int(row.reviews_count or 0))

    if sort == "price":
        result = sorted(groups.values(), key=lambda item: item["min_price"] or 0)
    else:
        def relevance(item):
            name_key = _key(item.get("name") or "")
            matched = sum(1 for word in words if word in name_key)
            return (
                -matched,
                -(item.get("reviews") or 0),
                -(item.get("rating") or 0),
                item.get("min_price") or 0,
            )

        result = sorted(groups.values(), key=relevance)
    return result[: max(1, min(int(limit or 8), 15))]


def tool_get_specs(name: str):
    key = _key(name)
    db = SessionLocal()
    try:
        row = db.query(ProductSpecDB).filter(ProductSpecDB.product_key == key).first()
        if not row:
            # Ищем по ключу без бренда и регистра.
            tokens = set(key.split())
            best = None
            best_rank = (0.0, 0)
            for candidate in db.query(ProductSpecDB).limit(500).all():
                words = set((candidate.product_key or "").split())
                if not words:
                    continue
                common = len(words & tokens)
                score = common / len(words)
                rank = (score, len(words))  # при равенстве — более конкретное имя
                if common >= 2 and score >= 0.8 and rank > best_rank:
                    best, best_rank = candidate, rank
            if best is not None:
                row = best
        if not row:
            return {"found": False}
        try:
            specs = json.loads(row.specs or "[]")
        except Exception:
            specs = []
        return {
            "found": True,
            "name": row.title,
            "specs": specs,
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
            "source": row.source,
        }
    finally:
        db.close()


def _clean_specs(specs):
    """Приводит характеристики к списку {key, value}."""
    if isinstance(specs, dict):
        specs = [{"key": k, "value": v} for k, v in specs.items()]
    cleaned = []
    for spec in specs or []:
        if isinstance(spec, dict) and spec.get("key"):
            cleaned.append({"key": str(spec["key"])[:60], "value": str(spec.get("value", ""))[:160]})
    return cleaned[:12]


def _clean_full_specs(full_specs):
    if not isinstance(full_specs, list):
        return []
    groups = []
    for group in full_specs:
        if not isinstance(group, dict):
            continue
        items = []
        for item in group.get("items") or []:
            if isinstance(item, dict) and item.get("key"):
                items.append({"key": str(item["key"])[:80], "value": str(item.get("value", ""))[:240]})
        if items:
            groups.append({"group": str(group.get("group") or "")[:80], "items": items[:60]})
    return groups


def tool_save_specs(name: str, specs, full_specs=None):
    key = _key(name)
    cleaned = _clean_specs(specs)
    if not key or not cleaned:
        return {"saved": False, "reason": "пустые данные"}
    full_clean = _clean_full_specs(full_specs)

    # Полные характеристики загружаем из Nanoreview: модель может передать их обрезанными.
    try:
        from parsers.nanoreview import parse as _nano_parse

        parsed = _nano_parse(name)
        if parsed.get("found"):
            if parsed.get("full_specs"):
                full_clean = parsed["full_specs"]
            if parsed.get("specs"):
                cleaned = _clean_specs(parsed["specs"])
    except Exception as error:
        print("[save_specs] nanoreview:", error)

    db = SessionLocal()
    try:
        row = db.query(ProductSpecDB).filter(ProductSpecDB.product_key == key).first()
        if row:
            row.specs = json.dumps(cleaned, ensure_ascii=False)
            row.title = str(name)[:200]
            if full_clean:
                row.full_specs = json.dumps(full_clean, ensure_ascii=False)
            row.updated_at = datetime.utcnow()
            row.source = "deepseek"
            action = "updated"
        else:
            db.add(ProductSpecDB(
                product_key=key,
                title=str(name)[:200],
                specs=json.dumps(cleaned, ensure_ascii=False),
                full_specs=json.dumps(full_clean, ensure_ascii=False),
                source="deepseek",
                updated_at=datetime.utcnow(),
            ))
            action = "created"
        db.commit()
        return {"saved": True, "action": action, "product_key": key, "count": len(cleaned)}
    finally:
        db.close()


def tool_sort_offers(offers, by: str = "price"):
    if not isinstance(offers, list):
        return {"error": "offers должен быть списком"}
    rows = [row for row in offers if isinstance(row, dict)]
    if by == "rating":
        rows.sort(key=lambda row: float(row.get("rating") or 0), reverse=True)
    elif by == "reviews":
        rows.sort(key=lambda row: int(row.get("reviews") or row.get("reviewsCount") or 0), reverse=True)
    else:
        rows.sort(key=lambda row: float(row.get("price") or 0))
    return rows[:12]


def _run_tool(name: str, args: dict) -> str:
    try:
        if name == "search_database":
            return _json(tool_search_database(args.get("query", ""), args.get("limit", 8)))
        if name == "search_nanoreview":
            return _json(tool_nanoreview(args.get("model", "")))
        if name == "get_specs":
            return _json(tool_get_specs(args.get("name", "")))
        if name == "save_specs":
            return _json(tool_save_specs(args.get("name", ""), args.get("specs"), args.get("full_specs")))
        if name == "sort_offers":
            return _json(tool_sort_offers(args.get("offers"), args.get("by", "price")))
        return _json({"error": "неизвестный инструмент: " + name})
    except Exception as error:
        return _json({"error": str(error)[:200]})


# Эндпоинты агента


@router.post("/agent/smart")
def agent_smart(payload: dict = Body(...)):
    """Агентный умный поиск: модель сама решает, что искать и что сохранить."""
    query = (payload.get("query") or "").strip()
    if len(query) < 2:
        return {"query": query, "error": "Слишком короткий запрос"}

    started = time.time()
    hint = query
    requested = [str(item)[:60] for item in (payload.get("models") or []) if item]
    if requested:
        hint += "\n\nПользователь назвал модели: " + ", ".join(requested) + ". Сравнивай только их."
    if payload.get("search_query"):
        hint += "\nКороткая поисковая фраза для магазинов: " + str(payload["search_query"])[:120]

    # Учитываем указанные в запросе цвет и вкус.
    try:
        from parsers.manager import detect_colors, detect_flavors
        traits = detect_flavors(query) + detect_colors(query)
        if traits:
            trait_groups = tool_search_database(" ".join(traits), 12)
            if trait_groups:
                hint += ("\n\nВ базе есть товары с указанным вкусом/цветом (" + ", ".join(traits) + "): " +
                         "; ".join("%s — от %s ₽" % (g.get("name"), g.get("min_price")) for g in trait_groups[:10]) +
                         ". Используй эти названия; вкус/цвет не подменяй другими.")
                print("[agent] подсказка по вкусу/цвету: %d групп" % len(trait_groups))
    except Exception as _trait_error:
        print("[agent] подсказка по вкусу/цвету не собралась:", _trait_error)

    pref_text, personalization = _preferences_prompt(payload.get("preferences"), payload.get("recent_queries"))
    if pref_text:
        hint += "\n\n" + pref_text

    messages = [{"role": "system", "content": AGENT_SYSTEM.replace("{today}", time.strftime("%d %B %Y"))}]
    for message in (payload.get("history") or [])[-4:]:
        role = message.get("role")
        text = (message.get("content") or "").strip()
        if role in ("user", "assistant") and text:
            messages.append({"role": role, "content": text[:1200]})
    messages.append({"role": "user", "content": hint})

    trace = []
    final = ""
    error = None

    try:
        for step in range(12):
            message = deepseek_client.chat_message(messages, tools=TOOLS,
                                                   temperature=0.25, max_tokens=2600)
            content = message.get("content") or ""
            calls = message.get("tool_calls") or []

            if not calls:
                final = content
                break

            messages.append({"role": "assistant", "content": content, "tool_calls": calls})
            for call in calls:
                function = call.get("function") or {}
                name = function.get("name") or ""
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except Exception:
                    arguments = {}
                result = _run_tool(name, arguments)
                trace.append({
                    "step": step + 1,
                    "tool": name,
                    "args": {key: (str(value)[:80]) for key, value in arguments.items()},
                    "result_preview": result[:200],
                })
                print(f"[agent] шаг {step + 1}: {name}({str(arguments)[:120]})")
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
        else:
            error = "Агент не успел закончить за 12 шагов"
            final = content
            # Повторяем запрос без инструментов.
            try:
                last = deepseek_client.chat_message(messages, temperature=0.2, max_tokens=2600)
                if last.get("content"):
                    final = last["content"]
                    error = None
            except Exception as exception:
                print(f"[agent] финальный ответ не получен: {exception}")
    except Exception as exception:
        error = "Модель сейчас недоступна: " + str(exception)[:200]
        print(f"[agent] сбой: {exception}")

    import main as core

    data = {"summary": "", "devices": [], "best": "", "where": ""}
    if final:
        try:
            data = core._normalize_smart(deepseek_client.extract_json(final))
        except Exception as exception:
            print(f"[agent] JSON не разобрался: {exception}")
            error = error or "Модель ответила в неожиданном формате"

    data = core._verify_devices(data)
    core._sanitize_devices(data.get("devices", []), query)
    data["devices"] = core._filter_named(data.get("devices", []), requested)
    # Загружаем полные характеристики из БД.
    try:
        db = SessionLocal()
        rows = db.query(ProductSpecDB).all()
        db.close()
        for device in data.get("devices", []):
            name = device.get("name") or ""
            key = _key(name)
            best = next((row for row in rows if row.product_key == key), None)
            if best is None:
                tokens = set(key.split())
                best_rank = (0.0, 0)
                for candidate in rows:
                    words = set((candidate.product_key or "").split())
                    if not words:
                        continue
                    common = len(words & tokens)
                    score = common / len(words)
                    rank = (score, len(words))  # при равенстве — более конкретное имя
                    if common >= 2 and score >= 0.8 and rank > best_rank:
                        best, best_rank = candidate, rank
            full = []
            if best is not None:
                try:
                    full = json.loads(best.full_specs or "[]")
                except Exception:
                    full = []
            device["fullSpecs"] = full
    except Exception as error:
        print("[agent] fullSpecs:", error)

    data = _clean_agent_response(data)
    data["personalization"] = personalization
    data["query"] = query
    data["elapsed"] = round(time.time() - started, 1)
    data["agent"] = {
        "steps": len(trace),
        "tools": trace,
        "saved_specs": sum(1 for item in trace if item["tool"] == "save_specs"),
    }
    if error and not data.get("devices"):
        data["error"] = error
    return data


@router.get("/agent/specs")
def agent_specs(q: str = "", limit: int = 20):
    """Сохранённые характеристики — для проверки работы агента."""
    db = SessionLocal()
    try:
        request = db.query(ProductSpecDB)
        if q:
            request = request.filter(ProductSpecDB.title.ilike(f"%{q}%"))
        rows = request.order_by(ProductSpecDB.updated_at.desc()).limit(min(limit, 100)).all()
        return {
            "total": db.query(ProductSpecDB).count(),
            "items": [
                {
                    "name": row.title,
                    "key": row.product_key,
                    "specs": json.loads(row.specs or "[]"),
                    "source": row.source,
                    "updated_at": row.updated_at.isoformat() if row.updated_at else "",
                }
                for row in rows
            ],
        }
    finally:
        db.close()
