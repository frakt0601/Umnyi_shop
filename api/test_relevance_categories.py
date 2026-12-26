"""Сравнение: поиск по базе с сортировкой по цене (старое) vs по релевантности (новое).

Для каждого запроса: top-8 выдачи search_database в обоих режимах, затем
сквозной прогон агента (релевантность) → /offers.
"""
import json
import os
import sys
import time
import urllib.request

API = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, API)
ROOT = os.path.dirname(API)
REPORT = os.path.join(ROOT, "docs", "report")
os.makedirs(REPORT, exist_ok=True)

BASE = "http://127.0.0.1:8000"
QUERIES = [
    "смартфон до 30000",
    "жевачка ментос арбузная большая",
    "чипсы lays",
    "ноутбук до 50000",
]


def post(path, body, timeout=420):
    request = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.time()
    try:
        return json.load(urllib.request.urlopen(request, timeout=timeout)), round(time.time() - started, 1)
    except Exception as error:
        return {"error": str(error)[:250]}, round(time.time() - started, 1)


def main():
    import agent  # in-process: для прямого сравнения сортировок

    started_at = time.strftime("%d.%m.%Y %H:%M")
    results = []
    for query in QUERIES:
        print("\n==== " + query, flush=True)
        short, sec = post("/smart/query", {"query": query}, 120)
        sq = short.get("query") or query
        print("  разбор:", repr(sq), "| %.1f с" % sec, flush=True)

        price_groups = agent.tool_search_database(sq, 8, "price")
        rel_groups = agent.tool_search_database(sq, 8, "relevance")
        price_top = [(g["name"], g["min_price"]) for g in price_groups]
        rel_top = [(g["name"], g["min_price"], g.get("reviews")) for g in rel_groups]
        print("  цена:", [n for n, _ in price_top[:4]], flush=True)
        print("  релев:", [n for n, _, _ in rel_top[:4]], flush=True)

        answer, sec = post("/agent/smart", {
            "query": query, "history": [],
            "search_query": short.get("query") or query,
            "models": short.get("models") or [],
        }, 360)
        devices = answer.get("devices") or []
        names = [d.get("name") for d in devices if d.get("name")][:4]
        print("  ОТВЕТ %.1f с | err %s | devices %d" % (sec, answer.get("error"), len(names)), flush=True)
        for n in names:
            print("     -", n, flush=True)
        print("     summary:", (answer.get("summary") or "")[:200], flush=True)

        offers = None
        if names:
            offers, osec = post("/offers", {"models": names, "limit": 8, "query": query}, 420)
            print("  OFFERS %.1f с | found %s" % (
                osec, {g["model"]: g.get("found") for g in (offers.get("groups") or [])}), flush=True)

        results.append({
            "query": query,
            "smart_query": sq,
            "price_top": price_top,
            "relevance_top": rel_top,
            "summary": answer.get("summary"),
            "devices": names,
            "error": answer.get("error"),
            "offers": {
                "found": {g["model"]: g.get("found") for g in (offers.get("groups") or [])},
                "sample": [
                    {"shop": i.get("shop"), "title": (i.get("title") or "")[:110], "price": i.get("price")}
                    for g in (offers.get("groups") or []) for i in (g.get("items") or [])[:3]
                ],
            } if offers else None,
        })

    with open(os.path.join(REPORT, "relevance_test.json"), "w", encoding="utf-8") as f:
        json.dump({"started": started_at, "results": results}, f, ensure_ascii=False, indent=1)

    lines = ["# Сравнение поиска по базе: цена ↑ vs релевантность", "", "Дата: %s" % started_at, ""]
    for i, r in enumerate(results, 1):
        lines.append("## %d. %s" % (i, r["query"]))
        lines.append("")
        lines.append("Поисковая фраза: `%s`" % r["smart_query"])
        lines.append("")
        lines.append("| # | по цене ↑ (старое) | релевантность (новое) |")
        lines.append("|---|---|---|")
        for k in range(max(len(r["price_top"]), len(r["relevance_top"]))):
            a = r["price_top"][k][0] if k < len(r["price_top"]) else ""
            if k < len(r["relevance_top"]):
                b = "%s — от %s ₽, отз. %s" % tuple(r["relevance_top"][k])
            else:
                b = ""
            lines.append("| %d | %s | %s |" % (k + 1, a, b))
        lines.append("")
        lines.append("Ответ агента (релевантность): %s" % (r.get("summary") or ""))
        lines.append("")
        lines.append("Модели: " + "; ".join(r["devices"]))
        lines.append("")
        if r.get("offers"):
            lines.append("Предложения: " + str(r["offers"]["found"]))
            for s in r["offers"]["sample"][:6]:
                lines.append("- [%s] %s — %s ₽" % (s["shop"], s["title"], s["price"]))
            lines.append("")
    with open(os.path.join(REPORT, "relevance_test.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\nDONE", flush=True)


if __name__ == "__main__":
    main()
