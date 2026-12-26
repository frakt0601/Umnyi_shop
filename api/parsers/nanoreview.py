"""Источник характеристик: nanoreview.info (смартфоны, планшеты, ноутбуки).

Используется агентом умного поиска: search_nanoreview(model) → точные данные
об экране, процессоре, камерах, батарее, ОС и весе (краткие specs) и полная
таблица характеристик по группам (full_specs).

Поиск устройства идёт через поиск самого сайта:
  GET  /ajax/search-device?q=<текст>&dtype=phone|tablet|laptop → подсказки
  POST /ajax/search-device {name, type, lang, brand}           → URL страницы
Плюс прямой заход по slug (англоязычные страницы телефонов) как быстрый вариант.
"""
import html as _html
import re

import requests

SITE = "https://nanoreview.info"
SEARCH_URL = SITE + "/ajax/search-device"
BASE_URL = SITE + "/en/phone/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "Chrome/122 Safari/537.36"
)

# Названия характеристик.
FIELD_LABELS = {
    # Английская версия сайта.
    "Display": "Экран",
    "Chip": "Процессор",
    "Camera": "Камера",
    "Battery": "Аккумулятор",
    "OS": "ОС",
    "Weight": "Вес",
    # Русская версия сайта.
    "Экран": "Экран",
    "Чип": "Процессор",
    "Камера": "Камера",
    "Аккумулятор": "Аккумулятор",
    "Операционная система": "ОС",
    "Вес": "Вес",
    "Размеры": "Размеры",
}

# Разделы таблицы характеристик.
GROUP_LABELS = {
    "Display": "Экран",
    "Design & Build": "Дизайн и корпус",
    "Performance": "Производительность",
    "Memory": "Память",
    "Software": "ПО и функции",
    "Battery": "Батарея",
    "Main camera": "Основная камера",
    "Front camera": "Фронтальная камера",
    "Connectivity": "Связь",
    "Sound": "Звук",
    "Other": "Прочее",
}

# Стоп-слова поиска.
_ORDINARY_WORDS = {
    "смартфон", "телефон", "планшет", "ноутбук", "умные", "часы",
    "phone", "smartphone", "tablet", "laptop", "защитное", "стекло",
}

# Категории без данных Nanoreview.
_UNSUPPORTED_WORDS = (
    "наушник", "часы", "watch", "телевизор", "кофемашин", "пылесос", "монитор",
    "колонк", "клавиатур", "мышь", "светильник", "микроволнов", "холодильник",
    "стиральн", "чайник", "кроссовк", "куртк", "рюкзак", "принтер",
)

_ROMAN = {"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"}
_cache = {}

_SECTION = re.compile(r'<h3 class="title-h2"[^>]*>([^<]+)</h3>')
_ROW = re.compile(r"<td class='cell-h'>([^<]+)</td>\s*<td[^>]*>(.*?)</td>", re.S)
_CAPACITY = re.compile(r"^\d+(gb|гб|tb|тб|mb|мб|mah|мач)$")


def slugs(name: str):
    """Адреса страниц-кандидатов: «vivo X300 Pro» → vivo-x300-pro."""
    words = re.findall(r"[0-9a-zа-яё]+", (name or "").lower())
    words = [word for word in words if word not in _ORDINARY_WORDS]
    if not words:
        return []
    base = "-".join(words)
    candidates = [base]
    if words[0] in ("iphone", "ipad", "ipod"):
        candidates.insert(0, "apple-" + base)
    return list(dict.fromkeys(candidates))


def _text(value: str) -> str:
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def _parse_page(html_text: str):
    """Краткие характеристики: <li class="mb"><strong>Display:</strong> …</li>."""
    pairs = re.findall(r'<li class="mb"><strong>([^<]+):</strong>\s*(.*?)</li>', html_text, re.S)
    specs = []
    for field, value in pairs:
        label = FIELD_LABELS.get(field.strip())
        if not label:
            continue
        text = _text(value)[:120]
        text = text.replace(" mAh", " мА·ч").replace(" pixels", " пикс.")
        if label == "Вес":
            text = text.replace(" g", " г")
        if any(spec["key"] == label for spec in specs):
            continue
        specs.append({"key": label, "value": text})
    return specs


def _parse_full(html_text: str):
    """Полная таблица характеристик по разделам."""
    start = html_text.find('id="specs"')
    if start == -1:
        return []
    part = html_text[start:]
    pieces = _SECTION.split(part)  # [до, заголовок, тело, заголовок, тело…]

    groups = []
    for index in range(1, len(pieces) - 1, 2):
        title = _html.unescape(pieces[index]).strip()
        body = pieces[index + 1]
        items = []
        for key, value in _ROW.findall(body):
            key_clean = _text(key)[:80]
            text = _text(value)[:240]
            if key_clean and text:
                items.append({"key": key_clean, "value": text})
        if items:
            groups.append({"group": GROUP_LABELS.get(title, title), "items": items[:60]})
    return groups


# Поиск устройства.

def _search_words(model: str):
    """Слова модели для оценки и поиска: без хвоста «, 16/512» и категорий.

    Скобки сохраняем: в них часто код модели — «Vivobook 16 (X1605)»:
    без X1605 скоринг выбирал бы соседний X1607.
    """
    text = (model or "").split(",")[0]
    words = re.findall(r"[0-9a-zа-яё]+", text.lower())
    return [w for w in words if w not in _ORDINARY_WORDS and not _CAPACITY.match(w)]


def _search_queries(model: str):
    """Укороченные запросы: длинные имена из базы сайт не находит."""
    words = _search_words(model)
    if not words:
        return []
    queries = []
    plain = re.sub(r"\([^)]*\)", " ", model or "")  # Убираем уточнения в скобках.
    plain_words = re.findall(r"[0-9a-zа-яё]+", plain.split(",")[0].lower())
    plain_words = [w for w in plain_words if w not in _ORDINARY_WORDS and not _CAPACITY.match(w)]

    def add(value):
        if value and value not in queries:
            queries.append(value)

    add(" ".join(plain_words or words))
    for size in range(len(words) - 1, 1, -1):
        add(" ".join(words[:size]))
    for token in words:
        if any(ch.isdigit() for ch in token) and len(token) >= 4:
            add(token)
            prefix = re.match(r"([a-zа-я]+\d+)", token)
            if prefix and prefix.group(1) != token:
                add(prefix.group(1))
    return queries[:12]


def _norm(value: str) -> str:
    return re.sub(r"[^0-9a-zа-яё]", "", (value or "").lower())


def _candidate_score(model: str, label: str) -> float:
    """Насколько подпись кандидата покрывает слова модели (0..1)."""
    words = _search_words(model)
    if not words:
        return 0.0
    label_norm = _norm(label)
    covered = 0.0
    for word in words:
        token = _norm(word)
        if token and token in label_norm:
            covered += 1.0
        elif any(ch.isdigit() for ch in token) and len(token) >= 5 and token[:5] in label_norm:
            # Допускаем частичное совпадение кода модели.
            covered += 0.6
    return covered / len(words)


def _device_types(model: str):
    text = (model or "").lower()
    if any(hint in text for hint in _UNSUPPORTED_WORDS):
        return []
    if any(word in text for word in ("ноутбук", "laptop", "macbook", "нетбук")):
        return ["laptop"]
    if any(word in text for word in ("планшет", "tablet", "ipad", "tab")):
        return ["tablet"]
    return ["phone", "tablet", "laptop"]


def _ajax_headers():
    return {
        "User-Agent": USER_AGENT,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": SITE + "/ru/",
    }


def _search_candidates(session, query: str, dtype: str, timeout: int):
    response = session.get(
        SEARCH_URL,
        params={"q": query, "dtype": dtype},
        headers=_ajax_headers(),
        timeout=timeout,
    )
    if response.status_code != 200:
        return []
    data = response.json().get("data") or []
    return [item for item in data if isinstance(item, dict) and item.get("label")]


def _resolve_candidate(session, candidate: dict, dtype: str, timeout: int):
    """POST-запрос: по подсказке сайт возвращает URL страницы устройства."""
    body = {
        "name": candidate.get("label"),
        "type": dtype,
        "lang": "ru",
        "brand": candidate.get("name") or "",
    }
    response = session.post(SEARCH_URL, json=body, headers=_ajax_headers(), timeout=timeout)
    if response.status_code != 200:
        return None
    try:
        url = (response.json().get("data") or {}).get("url")
    except Exception:
        return None
    if not url:
        return None
    return url if url.startswith("http") else SITE + url


def _parse_via_search(session, model: str, timeout: int):
    """Находит модель через поиск nanoreview (смартфон/планшет/ноутбук)."""
    for dtype in _device_types(model):
        for query in _search_queries(model):
            try:
                candidates = _search_candidates(session, query, dtype, timeout)
            except Exception as error:
                print(f"[NanoReview] поиск «{query}» ({dtype}): {error}")
                continue
            if not candidates:
                continue
            scored = sorted(
                ((_candidate_score(model, item.get("label", "")), item) for item in candidates),
                key=lambda pair: pair[0],
                reverse=True,
            )
            score, best = scored[0]
            if score < 0.85:
                continue
            url = _resolve_candidate(session, best, dtype, timeout)
            if not url:
                continue
            try:
                response = session.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            except Exception as error:
                print(f"[NanoReview] {url}: {error}")
                continue
            if response.status_code != 200:
                continue
            specs = _parse_page(response.text)
            if not specs:
                continue
            return {
                "found": True,
                "name": model,
                "matched": best.get("label", ""),
                "type": dtype,
                "url": url,
                "score": round(score, 2),
                "specs": specs,
                "full_specs": _parse_full(response.text),
            }
    return None


def parse(model: str, timeout: int = 20) -> dict:
    """Возвращает {'found', 'name', 'url', 'specs', 'full_specs'} для модели."""
    key = (model or "").strip().lower()
    if not key:
        return {"found": False}
    if key in _cache:
        return _cache[key]

    session = requests.Session()
    session.trust_env = False
    result = {"found": False}

    # Поиск по прямому slug.
    for slug in slugs(model):
        url = BASE_URL + slug
        try:
            response = session.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        except Exception as error:
            print(f"[NanoReview] {slug}: {error}")
            continue
        if response.status_code != 200 or "nanoreview" not in response.text[:3000].lower():
            continue
        specs = _parse_page(response.text)
        if specs:
            result = {
                "found": True,
                "name": model,
                "matched": model,
                "type": "phone",
                "url": url,
                "specs": specs,
                "full_specs": _parse_full(response.text),
            }
            break

    # Поиск по каталогу сайта.
    if not result.get("found"):
        try:
            found = _parse_via_search(session, model, timeout)
        except Exception as error:
            print(f"[NanoReview] поиск не удался: {error}")
            found = None
        if found:
            result = found

    _cache[key] = result
    return result


if __name__ == "__main__":
    import sys

    for model_name in (sys.argv[1:] or ["OnePlus Pad 4", "ASUS Vivobook 16 (X1605)", "vivo X300 Pro"]):
        data = parse(model_name)
        print("===", model_name, "| найдено:", data.get("found"), "|", data.get("matched", ""), data.get("url", ""))
        for spec in data.get("specs", []):
            print("   %s: %s" % (spec["key"], spec["value"]))
        groups = data.get("full_specs", [])
        print("   групп полных характеристик:", len(groups),
              "| строк:", sum(len(group["items"]) for group in groups))
