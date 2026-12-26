r"""Тест сбора данных парсерами: 20 запросов из разных категорий.

Запуск: api\.venv\Scripts\python.exe -u api\test_all_products.py
Пишет отчёт в docs/report/parser_products_test.json и .md
"""
import json
import os
import sys
import time
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from database import ItemDB, SessionLocal  # noqa: E402
from parsers.manager import search_all_stores  # noqa: E402

REPORT_JSON = os.path.join(BASE_DIR, "..", "docs", "report", "parser_products_test.json")
REPORT_MD = os.path.join(BASE_DIR, "..", "docs", "report", "parser_products_test.md")
os.makedirs(os.path.dirname(REPORT_JSON), exist_ok=True)

QUERIES = [
    ("наушники", "электроника"),
    ("смартфон", "электроника"),
    ("ноутбук", "электроника"),
    ("телевизор", "электроника"),
    ("планшет", "электроника"),
    ("умные часы", "электроника"),
    ("колонка", "электроника"),
    ("монитор", "электроника"),
    ("клавиатура", "электроника"),
    ("мышь", "электроника"),
    ("пылесос", "бытовая техника"),
    ("кофемашина", "бытовая техника"),
    ("микроволновка", "бытовая техника"),
    ("холодильник", "бытовая техника"),
    ("стиральная машина", "бытовая техника"),
    ("чайник", "бытовая техника"),
    ("светильник", "дом"),
    ("кроссовки", "одежда"),
    ("куртка", "одежда"),
    ("рюкзак", "аксессуары"),
]


def db_count():
    db = SessionLocal()
    try:
        return db.query(ItemDB).count()
    finally:
        db.close()


def main():
    started_at = time.time()
    db = SessionLocal()
    try:
        start_max_id = db.query(ItemDB.id).order_by(ItemDB.id.desc()).first()
        start_max_id = start_max_id[0] if start_max_id else 0
        start_count = db.query(ItemDB).count()
    finally:
        db.close()

    print(f"СТАРТ: в базе {start_count} товаров, max id {start_max_id}")
    results = []

    for index, (query, category) in enumerate(QUERIES, 1):
        before = db_count()
        t0 = time.time()
        error = ""
        data = None
        try:
            data = search_all_stores(query, limit_per_store=2, timeout=180)
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
        elapsed = round(time.time() - t0, 1)
        after = db_count()

        shops = {}
        errors = {}
        if data:
            for shop in data.get("shops", []):
                name = shop.get("shop", "")
                if shop.get("count"):
                    shops[name] = shop["count"]
                if shop.get("error"):
                    errors[name] = str(shop["error"]).split("\n")[0][:100]

        row = {
            "index": index,
            "query": query,
            "category": category,
            "found": len((data or {}).get("items") or []),
            "saved_delta": after - before,
            "elapsed": elapsed,
            "shops": shops,
            "errors": errors,
            "error": error,
        }
        results.append(row)
        print(f"[{index:02d}/20] «{query}» ({category}): найдено {row['found']}, "
              f"добавлено в БД {row['saved_delta']}, {elapsed} с; "
              f"магазины: {', '.join(f'{k} {v}' for k, v in shops.items()) or '—'}", flush=True)
        sys.stdout.flush()

        # Промежуточный результат.
        with open(REPORT_JSON, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=1)

    # Проверка качества новых записей
    db = SessionLocal()
    try:
        added = db.query(ItemDB).filter(ItemDB.id > start_max_id).all()
        total_after = db.query(ItemDB).count()
        added_stats = {
            "added": len(added),
            "total_after": total_after,
            "by_shop": dict(Counter(row.shop_name for row in added)),
            "with_url": sum(1 for row in added if row.product_url),
            "with_image": sum(1 for row in added if row.image_url),
            "positive_price": sum(1 for row in added if (row.price or 0) > 0),
            "named": sum(1 for row in added if row.name and len(row.name.strip()) > 3),
        }
        sample = [
            {"shop": row.shop_name, "name": (row.name or "")[:90], "price": row.price,
             "has_url": bool(row.product_url), "has_image": bool(row.image_url)}
            for row in added[:40]
        ]
    finally:
        db.close()

    summary = {
        "run_seconds": round(time.time() - started_at, 1),
        "start_count": start_count,
        "start_max_id": start_max_id,
        "results": results,
        "added_stats": added_stats,
        "sample": sample,
    }
    os.makedirs(os.path.dirname(REPORT_JSON), exist_ok=True)
    with open(REPORT_JSON, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)

    # Краткий отчёт
    lines = ["# Тест парсеров: 20 товарных запросов", "",
             f"Всего: {start_count} → {total_after} товаров в базе (добавлено {added_stats['added']}), "
             f"время {summary['run_seconds']} с.", "",
             "| № | Запрос | Категория | Найдено | В БД | Время | Магазины |",
             "|---|---|---|---|---|---|---|"]
    for row in results:
        shops = ", ".join(f"{k} {v}" for k, v in row["shops"].items()) or "—"
        lines.append(f"| {row['index']} | {row['query']} | {row['category']} | {row['found']} | "
                     f"{row['saved_delta']} | {row['elapsed']} с | {shops} |")
    lines += ["", "## Качество новых записей", "",
              f"- добавлено: {added_stats['added']}",
              f"- по магазинам: {added_stats['by_shop']}",
              f"- с ссылкой: {added_stats['with_url']} / {added_stats['added']}",
              f"- с картинкой: {added_stats['with_image']} / {added_stats['added']}",
              f"- цена > 0: {added_stats['positive_price']} / {added_stats['added']}",
              f"- с названием: {added_stats['named']} / {added_stats['added']}"]
    with open(REPORT_MD, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")

    print("\nГОТОВО:", json.dumps(added_stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
