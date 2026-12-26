"""LLM-классификация товаров: заполняет items.category по названию.

Категории те же, что в интерфейсе (js/data.js):
electronics — Электроника, audio — Аудио и наушники,
appliances — Бытовая техника, clothing — Одежда и обувь.
"""
import json
import threading

import deepseek_client
from database import ItemDB, SessionLocal

CATEGORIES = {
    "electronics": "Электроника",
    "audio": "Аудио и наушники",
    "appliances": "Бытовая техника",
    "clothing": "Одежда и обувь",
}

SYSTEM = (
    "Ты классифицируешь товары интернет-магазина по их названию.\n"
    "Доступные категории (id):\n"
    "electronics — смартфоны, планшеты, ноутбуки, телевизоры, мониторы, клавиатуры, мыши, "
    "умные часы, роутеры, принтеры, зарядные устройства и другая электроника;\n"
    "audio — наушники, колонки, саундбары, гарнитуры, микрофоны;\n"
    "appliances — бытовая техника и товары для дома: пылесосы, кофемашины, микроволновки, "
    "холодильники, стиральные машины, чайники, светильники, посуда, мебель, сантехника;\n"
    "clothing — одежда, обувь, рюкзаки, сумки.\n"
    "Чехлы, защитные стёкла и плёнки для устройств — это electronics, а не clothing.\n"
    "Если сомневаешься — выбери ближайшую по смыслу. Всегда возвращай ровно один id.\n"
    'Ответь только JSON: {"items": [{"id": 1, "category": "electronics"}]}.'
)


def _classify(names):
    """{название: id категории} для пачки названий. None при сбое модели."""
    result = {}
    for start in range(0, len(names), 25):
        chunk = names[start:start + 25]
        payload = [{"id": index + 1, "name": name[:180]} for index, name in enumerate(chunk)]
        try:
            answer = deepseek_client.chat(
                [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                temperature=0.0,
                max_tokens=3000,
            )
            data = deepseek_client.extract_json(answer)
        except Exception as error:
            print(f"[category] модель не ответила: {error}")
            continue

        entries = data if isinstance(data, list) else (data.get("items") or data.get("categories") or [])
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            number = entry.get("id")
            raw_category = (entry.get("category") or entry.get("категория") or "").strip().lower()
            # Приводим ответ модели к ID категории.
            label = raw_category if raw_category in CATEGORIES else None
            if not label:
                for cid, title in CATEGORIES.items():
                    if title.lower() == raw_category:
                        label = cid
                        break
            if not label:
                continue
            try:
                index = int(number) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(chunk):
                result[chunk[index]] = label
    return result


def assign_missing(limit: int = 500):
    """Заполняет category для записей, где её нет. Возвращает число обновлённых строк."""
    db = SessionLocal()
    try:
        rows = (
            db.query(ItemDB)
            .filter((ItemDB.category.is_(None)) | (ItemDB.category == ""))
            .all()
        )
        by_name = {}
        for row in rows:
            name = (row.name or "").strip()
            if name:
                by_name.setdefault(name, []).append(row)

        names = list(by_name)[:limit]
        if not names:
            return 0

        mapping = _classify(names)
        updated = 0
        for name, group in by_name.items():
            category = mapping.get(name)
            if not category:
                continue
            for row in group:
                row.category = category
                updated += 1
        db.commit()
        print(f"[category] размечено {updated} из {len(rows)}")
        return updated
    finally:
        db.close()


SUBCATEGORY_SYSTEM = (
    "Ты определяешь подкатегорию товара по его названию внутри указанной категории.\n"
    "Допустимые подкатегории:\n"
    "electronics: Смартфоны, Планшеты, Ноутбуки, Телевизоры, Мониторы, Умные часы, Клавиатуры, "
    "Мыши, Роутеры, Принтеры, Зарядные устройства, Кабели, Аксессуары, Прочее\n"
    "audio: Наушники, Колонки, Гарнитуры, Микрофоны, Прочее\n"
    "appliances: Пылесосы, Кофемашины, Микроволновки, Холодильники, Стиральные машины, Чайники, "
    "Светильники, Посуда, Мебель, Сантехника, Инструменты, Прочее\n"
    "clothing: Кроссовки, Куртки, Футболки, Джинсы, Рюкзаки, Сумки, Прочее\n"
    "Выбери ровно один вариант из списка для категории товара. "
    'Ответь только JSON: {"items": [{"id": 1, "subcategory": "Наушники"}]}.'
)


def _classify_subcategories(entries):
    """entries: [{"name": ..., "category": ...}] → {название: подкатегория}."""
    result = {}
    for start in range(0, len(entries), 25):
        chunk = entries[start:start + 25]
        payload = [
            {"id": index + 1, "name": entry["name"][:180], "category": entry.get("category") or ""}
            for index, entry in enumerate(chunk)
        ]
        try:
            answer = deepseek_client.chat(
                [
                    {"role": "system", "content": SUBCATEGORY_SYSTEM},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                temperature=0.0,
                max_tokens=3000,
            )
            data = deepseek_client.extract_json(answer)
        except Exception as error:
            print(f"[subcategory] модель не ответила: {error}")
            continue

        items = data if isinstance(data, list) else (data.get("items") or data.get("subcategories") or [])
        for entry in items:
            if not isinstance(entry, dict):
                continue
            sub = (entry.get("subcategory") or entry.get("подкатегория") or "").strip()
            if not sub:
                continue
            try:
                index = int(entry.get("id")) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(chunk):
                result[chunk[index]["name"]] = sub[:60]
    return result


def assign_subcategories(limit: int = 500):
    """Заполняет items.subcategory для записей без подкатегории."""
    db = SessionLocal()
    try:
        rows = (
            db.query(ItemDB)
            .filter((ItemDB.subcategory.is_(None)) | (ItemDB.subcategory == ""))
            .all()
        )
        by_name = {}
        for row in rows:
            name = (row.name or "").strip()
            if name:
                by_name.setdefault(name, []).append(row)

        names = list(by_name)[:limit]
        if not names:
            return 0

        entries = [
            {"name": name, "category": by_name[name][0].category or ""}
            for name in names
        ]
        mapping = _classify_subcategories(entries)
        updated = 0
        for name, group in by_name.items():
            sub = mapping.get(name)
            if not sub:
                continue
            for row in group:
                row.subcategory = sub
                updated += 1
        db.commit()
        print(f"[subcategory] размечено {updated} из {len(rows)}")
        return updated
    finally:
        db.close()


_warming = False


def warm_async():
    """Фоновая классификация новых товаров (не блокирует запрос каталога)."""
    global _warming
    if _warming:
        return
    _warming = True

    def job():
        global _warming
        try:
            while True:
                updated = assign_missing()
                updated_sub = assign_subcategories()
                if updated == 0 and updated_sub == 0:
                    break
        except Exception as error:
            print(f"[category] фон: {error}")
        finally:
            _warming = False

    threading.Thread(target=job, daemon=True, name="category-warm").start()
