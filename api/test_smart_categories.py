"""Сквозной тест умного поиска по разным категориям товаров.

Путь как в чате: /smart/query → /agent/smart → /offers.
Результат: docs/report/smart_categories_test.json и .md
"""
import json
import os
import time
import urllib.request

BASE = "http://127.0.0.1:8000"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "report")
os.makedirs(REPORT, exist_ok=True)

QUERIES = [
    "кроссовки для бега до 7000",
    "зимняя куртка мужская до 10000",
    "джинсы мужские до 3000",
    "кофе в зернах до 1000",
    "темный шоколад до 500",
    "настольная лампа до 2000",
    "рюкзак школьный до 3000",
    "подарок на день рождения до 3000",
]


def post(path, body, timeout=420):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.time()
    try:
        data = json.load(urllib.request.urlopen(request, timeout=timeout))
        return data, round(time.time() - started, 1)
    except Exception as error:
        return {"error": str(error)[:250]}, round(time.time() - started, 1)


def run(query):
    print("\n==== " + query, flush=True)
    result = {"query": query}

    short, seconds = post("/smart/query", {"query": query}, 120)
    result["smart_query"] = {
        "query": short.get("query"), "models": short.get("models") or [],
        "seconds": seconds, "error": short.get("error"),
    }
    print("  разбор:", short.get("query"), "| models:", short.get("models"), "| %.1f с" % seconds, flush=True)

    answer, seconds = post("/agent/smart", {
        "query": query, "history": [],
        "search_query": short.get("query") or query,
        "models": short.get("models") or [],
    }, 360)
    devices = answer.get("devices") or []
    result["agent"] = {
        "seconds": seconds, "error": answer.get("error"),
        "clarify": answer.get("clarify") or "",
        "summary": (answer.get("summary") or "")[:500],
        "best": (answer.get("best") or "")[:600],
        "devices": [{
            "name": d.get("name"), "specs": len(d.get("specs") or []),
            "fullSpecs": len(d.get("fullSpecs") or []),
            "pros": (d.get("pros") or [])[:2],
        } for d in devices],
    }
    print("  ответ: %.1f с | ошибка: %s | clarify: %s" % (seconds, answer.get("error"), bool(answer.get("clarify"))), flush=True)
    for d in result["agent"]["devices"]:
        print("     - %s | specs %d | full %d" % (d["name"], d["specs"], d["fullSpecs"]), flush=True)

    names = [d.get("name") for d in devices if d.get("name")][:3]
    if names:
        offers, seconds = post("/offers", {"models": names, "limit": 3}, 420)
        groups = offers.get("groups") or []
        result["offers"] = {
            "seconds": seconds, "category": offers.get("category"),
            "shopsUsed": offers.get("shopsUsed"), "error": offers.get("error"),
            "found": {g["model"]: g.get("found", 0) for g in groups},
            "sample": [
                {"model": g["model"], "title": (it.get("title") or "")[:110],
                 "shop": it.get("shop"), "price": it.get("price"),
                 "url": (it.get("productUrl") or "")[:110]}
                for g in groups for it in (g.get("items") or [])[:3]
            ],
        }
        print("  offers: %.1f с | категория %s | магазины %s" % (
            seconds, offers.get("category"), offers.get("shopsUsed")), flush=True)
        print("     found:", result["offers"]["found"], flush=True)
    else:
        result["offers"] = None
    return result


def main():
    started = time.strftime("%d.%m.%Y %H:%M")
    results = []
    for query in QUERIES:
        try:
            results.append(run(query))
        except Exception as error:
            print("  FATAL", error, flush=True)
            results.append({"query": query, "fatal": str(error)[:300]})

    with open(os.path.join(REPORT, "smart_categories_test.json"), "w", encoding="utf-8") as f:
        json.dump({"started": started, "results": results}, f, ensure_ascii=False, indent=1)

    lines = ["# Умный поиск: вопросы по разным категориям", "",
             "Дата: %s. Путь как в чате: `/smart/query` → `/agent/smart` → `/offers`." % started, ""]
    for i, r in enumerate(results, 1):
        a = r.get("agent") or {}
        s = r.get("smart_query") or {}
        o = r.get("offers")
        lines.append("## %d. %s" % (i, r["query"]))
        lines.append("")
        lines.append("- разбор: `%s` (%.1f с), models: %s" % (s.get("query"), s.get("seconds", 0), s.get("models")))
        lines.append("- ответ: %.1f с, error: %s, clarify: %s" % (a.get("seconds", 0), a.get("error"), a.get("clarify") or "—"))
        lines.append("- summary: %s" % (a.get("summary") or "—"))
        if a.get("devices"):
            lines.append("- модели: " +
                         "; ".join("%s (specs %d, full %d)" % (d["name"], d["specs"], d["fullSpecs"]) for d in a["devices"]))
        if o:
            lines.append("- offers: %.1f с, категория %s, магазины: %s" % (
                o.get("seconds", 0), o.get("category"), ", ".join(o.get("shopsUsed") or [])))
            lines.append("- found: %s" % o.get("found"))
            for sample in (o.get("sample") or [])[:5]:
                lines.append("  - [%s] %s — %s ₽ — %s" % (sample["shop"], sample["title"], sample["price"], sample["url"]))
        elif a.get("clarify"):
            lines.append("- offers: не запускались (уточняющий вопрос)")
        lines.append("")
    with open(os.path.join(REPORT, "smart_categories_test.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print("\nDONE", flush=True)


if __name__ == "__main__":
    main()
