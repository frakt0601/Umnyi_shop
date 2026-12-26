"""Сквозные тесты чата «Умный Шопинг»: вопрос → таблица → предложения и ссылки.

Путь как в chat.js: /smart/query → /agent/smart → /offers.
Пишет docs/report/smart_chat_tests.json и .md
"""
import json
import os
import sys
import time
import urllib.request

API = "http://127.0.0.1:8000"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORT_JSON = os.path.join(BASE_DIR, "..", "docs", "report", "smart_chat_tests.json")
REPORT_MD = os.path.join(BASE_DIR, "..", "docs", "report", "smart_chat_tests.md")
os.makedirs(os.path.dirname(REPORT_JSON), exist_ok=True)

QUERIES = [
    "какой телефон лучше iphone 18 или vivo x300 pro",
    "наушники для музыки до 15000 рублей",
    "лучший ноутбук для учёбы до 40000 рублей",
    "какой пылесос лучше для квартиры",
    "телевизор 43 дюйма до 30000 рублей",
    "какие умные часы купить до 10000 рублей",
    "кофемашина для дома до 30000 рублей",
    "кроссовки для бега",
]


def post(path, payload, timeout=300):
    request = urllib.request.Request(
        API + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def check_link(url):
    """Стучится по ссылке и возвращает статус (403 = сайт не пускает бота, не битая)."""
    import requests

    if not url:
        return "нет ссылки"
    try:
        session = requests.Session()
        session.trust_env = False
        response = session.get(url, timeout=15, allow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36",
        })
        return response.status_code
    except Exception as error:
        return f"ERR {type(error).__name__}"


def main():
    import requests  # noqa: F401

    results = []
    for index, query in enumerate(QUERIES, 1):
        row = {"index": index, "query": query}
        t0 = time.time()

        try:
            short = post("/smart/query", {"query": query}, timeout=180)
        except Exception as error:
            row["error"] = f"smart/query: {error}"
            results.append(row)
            print(f"[{index}] {query} → ОШИБКА разбора: {row['error']}", flush=True)
            continue
        row["short_query"] = short.get("query", "")
        row["named_models"] = short.get("models", [])
        t1 = time.time()

        try:
            answer = post("/agent/smart", {
                "query": query,
                "history": [],
                "search_query": short.get("query", ""),
                "models": short.get("models", []),
            }, timeout=420)
        except Exception as error:
            row["error"] = f"agent/smart: {error}"
            results.append(row)
            print(f"[{index}] {query} → ОШИБКА ответа: {row['error']}", flush=True)
            continue
        t2 = time.time()

        devices = answer.get("devices") or []
        names = [device.get("name") for device in devices if device.get("name")][:3]
        row["answer"] = {
            "summary": answer.get("summary", ""),
            "best": answer.get("best", ""),
            "where": answer.get("where", ""),
            "error": answer.get("error"),
            "elapsed": answer.get("elapsed"),
            "tools": [step.get("tool") for step in (answer.get("agent") or {}).get("tools", [])],
            "saved_specs": (answer.get("agent") or {}).get("saved_specs"),
            "devices": [
                {"name": d.get("name"), "pros": d.get("pros"), "specs": d.get("specs")}
                for d in devices
            ],
        }
        row["time_query"] = round(t1 - t0, 1)
        row["time_answer"] = round(t2 - t1, 1)

        if names:
            try:
                offers = post("/offers", {"models": names, "limit": 3}, timeout=600)
            except Exception as error:
                offers = {"groups": []}
                row["offers_error"] = str(error)[:200]
            t3 = time.time()
            row["time_offers"] = round(t3 - t2, 1)
            groups = []
            for group in offers.get("groups", []):
                items = group.get("items", []) or []
                checked = None
                if items:
                    first_url = items[0].get("productUrl") or ""
                    checked = check_link(first_url)
                groups.append({
                    "model": group.get("model"),
                    "found": group.get("found"),
                    "shops": sorted({item.get("shop") for item in items if item.get("shop")}),
                    "items": [
                        {"shop": it.get("shop"), "price": it.get("price"),
                         "title": (it.get("title") or "")[:100],
                         "url": it.get("productUrl") or ""}
                        for it in items[:6]
                    ],
                    "first_link_status": checked,
                })
            row["offers"] = groups
        else:
            row["offers"] = []
            row["time_offers"] = 0
            row["offers_error"] = "модель не вернула названия"

        results.append(row)
        names_str = ", ".join(names)
        shops = sorted({s for g in row.get("offers", []) for s in g.get("shops", [])})
        print(f"[{index}/{len(QUERIES)}] {query[:55]} | ответ {row['time_answer']} с | "
              f"модели: {names_str} | ссылки: {sum(len(g.get('items', [])) for g in row.get('offers', []))} "
              f"из {', '.join(shops) or '—'}", flush=True)

        with open(REPORT_JSON, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=1)

    # Markdown
    lines = ["# Сквозные тесты чата «Умный Шопинг»", "",
             "Путь: `/smart/query` → `/agent/smart` → `/offers`.", ""]
    for row in results:
        lines.append(f"## {row['index']}. {row['query']}")
        if row.get("error"):
            lines.append(f"\n**Ошибка:** {row['error']}\n")
            continue
        answer = row.get("answer", {})
        metrics = ", ".join(
            f"{d.get('name')}" for d in answer.get("devices", [])
        )
        lines.append("")
        lines.append(f"- разбор: `{row.get('short_query')}` | модели: {row.get('named_models')}")
        lines.append(f"- время: разбор {row.get('time_query')} с, ответ {row.get('time_answer')} с, цены {row.get('time_offers')} с")
        lines.append(f"- модели в таблице: {metrics}")
        lines.append(f"- вердикт: {answer.get('best', '')[:300]}")
        lines.append(f"- метки: verified={answer.get('verified')}, fallback={answer.get('fallback')}")
        lines.append("")
        lines.append("| Модель | Цена/магазины | Ссылка |")
        lines.append("|---|---|---|")
        for group in row.get("offers", []):
            items = group.get("items", [])
            price = min((i.get("price") or 0) for i in items) if items else "—"
            first = items[0].get("url", "") if items else ""
            lines.append(f"| {group.get('model')} | {group.get('shops')} от {price} ₽ | {first[:90]} |")
        lines.append("")
    os.makedirs(os.path.dirname(REPORT_MD), exist_ok=True)
    with open(REPORT_MD, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("готово:", REPORT_MD)


if __name__ == "__main__":
    main()
