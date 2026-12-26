import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Dict, List

from parsers.wb import parse_wildberries
from parsers.ozon import parse_ozon
from parsers.yandex import parse_yandex_market
from parsers.lamoda import parse_lamoda
from parsers.detmir import parse_detmir
from parsers.hoff import parse_hoff
from parsers.leroy_merlen import parse_lemanapro
from parsers.sportmaster import parse_sportmaster
from parsers.sbermarket import parse_sbermarket
from parsers.vkusvill import parse_vkusvill
from parsers.chitai_gorod import parse_chitai_gorod
from parsers.labirint import parse_labirint
from parsers.vseinstrumenty import parse_vseinstrumenty

# Реестр магазинов.
SHOPS: List[tuple[str, Callable]] = [
    ("Wildberries", parse_wildberries),
    ("Ozon", parse_ozon),
    ("Яндекс Маркет", parse_yandex_market),
    ("Lamoda", parse_lamoda),
    ("Детский мир", parse_detmir),
    ("Hoff", parse_hoff),
    ("Лемана ПРО", parse_lemanapro),
    ("Спортмастер", parse_sportmaster),
    ("СберМаркет", parse_sbermarket),
    ("ВкусВилл", parse_vkusvill),
    ("Читай-город", parse_chitai_gorod),
    ("Лабиринт", parse_labirint),
    ("ВсеИнструменты", parse_vseinstrumenty),
]

SHOP_BY_NAME = {name: func for name, func in SHOPS}

# Ограничение параллельных вкладок Chrome.
MAX_PARALLEL = 3


def _run_shop(name: str, func: Callable, query: str, limit: int, retries: int = 1) -> Dict:
    started = time.time()
    last_error = None

    for attempt in range(retries + 1):
        try:
            items = func(query=query, limit=limit) or []
            if items:
                return {
                    "shop": name,
                    "items": items,
                    "count": len(items),
                    "seconds": round(time.time() - started, 1),
                    "error": None,
                }
        except Exception as error:
            last_error = str(error)[:300]

        if attempt < retries:
            time.sleep(1.5)

    return {
        "shop": name,
        "items": [],
        "count": 0,
        "seconds": round(time.time() - started, 1),
        "error": last_error,
    }


# Магазины по категориям

# Временно только проверенные магазины; остальные не запускаем, чтобы не ждать таймауты.
WORKING_SHOPS = {"Wildberries", "Ozon", "Яндекс Маркет", "Лемана ПРО"}

CORE_SHOPS = ["Wildberries", "Ozon", "Яндекс Маркет"]

CATEGORY_SHOPS = {
    "electronics": ["Wildberries", "Ozon", "Яндекс Маркет", "Лемана ПРО"],
    "audio": ["Wildberries", "Ozon", "Яндекс Маркет"],
    "appliances": ["Wildberries", "Ozon", "Яндекс Маркет", "Лемана ПРО", "Hoff"],
    "clothing": ["Wildberries", "Ozon", "Яндекс Маркет", "Lamoda", "Спортмастер"],
    "food": ["Ozon", "Wildberries", "Яндекс Маркет", "СберМаркет", "ВкусВилл"],
    "kids": ["Детский мир", "Wildberries", "Ozon", "Яндекс Маркет"],
    "books": ["Читай-город", "Лабиринт", "Wildberries", "Ozon", "Яндекс Маркет"],
    "home": ["Лемана ПРО", "Hoff", "Wildberries", "Ozon", "Яндекс Маркет"],
    "sport": ["Спортмастер", "Wildberries", "Ozon", "Яндекс Маркет"],
    "tools": ["ВсеИнструменты", "Лемана ПРО", "Wildberries", "Ozon", "Яндекс Маркет"],
    "other": CORE_SHOPS,
}

# Сначала проверяем бытовую технику, затем продукты.
_CATEGORY_RULES = (
    ("audio", ("наушник", "колонк", "саундбар", "гарнитур", "микрофон", "airpods", "сабвуфер")),
    ("appliances", ("пылесос", "кофемашин", "микроволнов", "холодильник", "стиральн",
                    "посудомоеч", "чайник", "мультивар", "блендер", "тостер", "утюг",
                    "светильник", "люстра", "ламп", "духовк", "плита", "кондиционер",
                    "обогреватель", "вентилятор", "мясорубк")),
    ("clothing", ("кроссов", "куртк", "ботин", "сапог", "джинс", "футбол", "худи", "свитер",
                  "платье", "рубашк", "пальто", "пуховик", "обувь", "шорт", "брюк", "шапк",
                  "перчат", "носк", "рюкзак", "сумк", "ремень", "пижам")),
    ("electronics", ("смартфон", "телефон", "ноутбук", "планшет", "телевизор", "монитор",
                     "клавиатур", "мышь", "мышк", "принтер", "роутер", "ноут", "macbook",
                     "умные часы", "смарт-час", "смарт час", "watch", "игров")),
    ("books", ("книга", "роман", "учебник", "тетрад", "ручк", "канцеляр")),
    ("sport", ("спорт", "трениров", "фитнес", "гантел", "велосипед", "лыж", "скакалк")),
    ("food", ("кофе", "чай", "шоколад", "печень", "конфет", "молоко", "сыр", "колбас",
              "хлеб", "овощ", "фрукт", "мясо", "рыба", "крупа", "макарон", "сок", "напиток",
              "снек", "чипс", "орех", "йогурт", "творог", "масло", "сахар", "соль", "соус",
              "круассан", "корм", "батон", "зерн", "чебупиц", "пицц", "пельмен", "вареник", "полуфабрикат", "заморож")),
)


def detect_category(text: str) -> str:
    """Категория по тексту запроса/названию модели (ключевые слова, без LLM)."""
    lowered = (text or "").lower()
    for category, words in _CATEGORY_RULES:
        if any(word in lowered for word in words):
            return category
    return "other"


def shops_for_text(text: str, only_working: bool = True):
    """Список площадок под категорию текста. Сломанные профильные отключены."""
    category = detect_category(text)
    candidates = CATEGORY_SHOPS.get(category, CORE_SHOPS)
    if only_working:
        candidates = [name for name in candidates if name in WORKING_SHOPS]
    if not candidates:
        candidates = list(CORE_SHOPS)
    return candidates


# Цвета
# Русские и английские варианты цветов.
_COLOR_PATTERNS = (
    ("розовый", r"розов|pink"),
    ("голубой", r"голуб|light blue|blue"),
    ("синий", r"(?<![а-яё])син(?:ий|яя|ее|ие|ые|его|ему|им|их|ую|юю|ей|ем|ом)(?![а-яё])|navy"),
    ("красный", r"красн|\bred\b"),
    ("чёрный", r"чёрн|черн|black"),
    ("белый", r"(?<![а-яё])бел(?:ый|ая|ое|ые|его|ому|ым|ых|ую|ой|ом|еньк\w*)(?![а-яё])|white"),
    ("зелёный", r"зел[её]н|green"),
    ("жёлтый", r"ж[её]лт|yellow"),
    ("серый", r"(?<![а-яё])сер(?:ый|ая|ое|ые|его|ому|ым|ых|ую|ой|ом)(?![а-яё])|grey|gray"),
    ("бежевый", r"беж\w*|beige"),
    ("коричневый", r"коричн|brown"),
    ("фиолетовый", r"фиолет|purple|violet|lilac"),
    ("оранжевый", r"оранж|orange"),
    ("бирюзовый", r"бирюз|turquoise|teal"),
    ("бордовый", r"бордов|burgundy|maroon"),
    ("малиновый", r"малин"),
    ("золотой", r"золот|gold"),
    ("серебряный", r"серебр|silver"),
    ("прозрачный", r"прозрач|transparent"),
    ("разноцветный", r"разноцвет|multicolou?r"),
    ("хаки", r"хаки|khaki"),
    ("лайм", r"лайм|lime"),
)


def detect_colors(text: str):
    """Цвета, упомянутые в тексте: ['розовый'] для «розовые кроксы»."""
    lowered = (text or "").lower()
    found = []
    for name, pattern in _COLOR_PATTERNS:
        if re.search(pattern, lowered):
            found.append(name)
    return found


# Вкусы и ароматы
_FLAVOR_PATTERNS = (
    ("арбуз", r"арбуз"),
    ("мята", r"мят"),
    ("клубника", r"клубник|земляник"),
    ("вишня", r"вишн"),
    ("тутти-фрутти", r"тутти|тропическ|тропик|фрукт"),
    ("черника", r"черник"),
    ("малина", r"малин"),
    ("лимон", r"лимон"),
    ("лайм", r"лайм"),
    ("апельсин", r"апельсин"),
    ("персик", r"персик"),
    ("виноград", r"виноград"),
    ("яблоко", r"яблок"),
    ("банан", r"банан"),
    ("кокос", r"кокос"),
    ("шоколад", r"шоколад"),
    ("корица", r"кориц"),
    ("ваниль", r"ванил"),
    ("карамель", r"карамел"),
    ("кофе", r"(?<![а-яё])кофе(?![а-яё])|кофейн"),
    ("зелёный чай", r"зел[её]ный чай"),
    ("цитрус", r"цитрус"),
    ("ягода", r"ягод"),
    ("манго", r"манго"),
    ("дыня", r"дын"),
    ("ананас", r"ананас"),
    ("гранат", r"гранат"),
    ("капучино", r"капучино"),
    ("имбирь", r"имбир"),
    ("мёд", r"(?<![а-яё])м[её]д(?![а-яё])|медов"),
)


def detect_flavors(text: str):
    """Вкусы/ароматы, упомянутые в тексте: ['арбуз'] для «ментов арбузная»."""
    lowered = (text or "").lower()
    found = []
    for name, pattern in _FLAVOR_PATTERNS:
        if re.search(pattern, lowered):
            found.append(name)
    return found


def search_all_stores(
    query: str,
    limit_per_store: int = 5,
    shops: List[str] | None = None,
    timeout: float = 150.0,
    on_shop_done: Callable[[Dict], None] | None = None,
) -> Dict:
    """Обходит магазины параллельно и возвращает всё найденное одним списком."""
    clean_query = (query or "").strip()
    if not clean_query:
        return {"query": "", "total_found": 0, "best_price": None, "items": [], "shops": []}

    if not shops:
        shops = shops_for_text(clean_query)
    selected = [(name, func) for name, func in SHOPS if name in shops]
    print(f"\n=== Поиск «{clean_query}» по {len(selected)} площадкам: {', '.join(name for name, _ in selected)} ===")

    started = time.time()
    results: List[Dict] = []
    all_items: List[Dict] = []

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
        futures = {
            pool.submit(_run_shop, name, func, clean_query, limit_per_store): name
            for name, func in selected
        }
        for future in as_completed(futures, timeout=timeout):
            try:
                result = future.result()
            except Exception as error:
                name = futures[future]
                result = {"shop": name, "items": [], "count": 0, "seconds": 0, "error": str(error)[:300]}
            results.append(result)
            all_items.extend(result["items"])
            if result["error"]:
                print(f"[{result['shop']}] ошибка: {result['error'][:120]}")
            else:
                print(f"[{result['shop']}] {result['count']} товаров за {result['seconds']} с")
            if on_shop_done:
                on_shop_done(result)

    all_items.sort(key=lambda item: float(item.get("price") or 0))
    elapsed = round(time.time() - started, 1)
    print(f"=== Итого {len(all_items)} товаров за {elapsed} с ===")

    return {
        "query": clean_query,
        "category": detect_category(clean_query),
        "shops_used": [name for name, _ in selected],
        "total_found": len(all_items),
        "best_price": all_items[0] if all_items else None,
        "items": all_items,
        "shops": sorted(results, key=lambda item: -item["count"]),
        "elapsed": elapsed,
    }


if __name__ == "__main__":
    data = search_all_stores("наушники", limit_per_store=2)
    print(f"\nВсего: {data['total_found']}")
    for offer in data["items"][:5]:
        print(f"  {offer['shop']:<15} {offer['price']:>8.0f} ₽  {offer['title'][:40]}")

# Сопоставление моделей

_ROMAN = {"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"}

# Различаем версии одной линейки.
UNITS = (
    "гб", "gb", "тб", "tb", "ггц", "ghz", "мгц", "mhz", "гц", "hz", "мм", "mm",
    "см", "cm", "вт", "w", "мач", "mah", "мп", "mp", "г", "g", "кг", "kg", "дюйм", "inch",
)

VARIANT_WORDS = ("max", "plus", "ultra", "lite", "mini", "pro", "se", "fe", "air", "fold", "flip")
_UNITS = UNITS


def _model_tokens(model: str) -> List[str]:
    """Значимые слова модели: длинные слова, числа (включая «5», «18») и римские цифры."""
    tokens = []
    # Текст в скобках считается уточнением.
    without_notes = re.sub(r"\([^)]*\)", " ", model)
    # Учитываем суффикс «+», но не разделитель между товарами.
    without_notes = re.sub(r"(\w)\+", r"\1 plus ", without_notes)
    # Слэш разделяет конфигурацию, но не код модели.
    without_notes = without_notes.replace("/", " ")
    for word in without_notes.split():
        clean = re.sub(r"[^0-9a-zа-яё]", "", word.lower())
        if not clean:
            continue
        if len(clean) >= 3 or clean.isdigit() or clean in _ROMAN:
            tokens.append(clean)
    return tokens


ACCESSORY_WORDS = (
    "чехол", "амбушюр", "накладк", "кейс", "подставк", "крепление", "переходник",
    "кабель", "шнур", "адаптер", "сумк", "ремешок", "стекло", "запчаст", "пленк",
    "держатель", "заглушк", "наклейк", "салфетк", "щетк", "запасн", "ремонт",
)


def _looks_like_model(model: str, title: str) -> bool:
    """Название должно совпасть с моделью по большинству слов, а номер модели — точно.

    «Redmi Watch 5» не матчится с «Redmi Watch 6»: цифры модели обязательны и
    сравниваются как отдельные слова. «iPhone 18 Pro» не матчится с «… Pro Max».
    """
    lowered = re.sub(r"(\w)\+", r"\1 plus ", title.lower())
    if any(word in lowered for word in ACCESSORY_WORDS):
        return False

    tokens = _model_tokens(model)
    if not tokens:
        return True

    words = re.findall(r"[0-9a-zа-яё]+", lowered)
    word_set = set(words)
    haystack = "".join(words)

    # Числа конфигурации учитываются как ёмкости.
    capacities = set()
    for first, second in re.findall(r"(\d+)\s*[/x×]\s*(\d+)", model):
        capacities.add(first)
        capacities.add(second)

    def has(token):
        if token.isdigit():
            if token in word_set:
                return True
            if token in capacities:
                for word in word_set:
                    if word.startswith(token) and word[len(token):] in _UNITS:
                        return True
            return False
        if token in _ROMAN:
            return token in word_set
        token_colors = detect_colors(token)
        if token_colors:
            return bool(set(token_colors) & set(detect_colors(title)))
        return token in haystack

    matched = [token for token in tokens if has(token)]

    # Различаем серию модели и размер экрана.
    for first, second in zip(tokens, tokens[1:]):
        if first.isalpha() and len(first) >= 3 and second.isdigit() and len(second) <= 3 and (first + second) not in haystack:
            return False

    # Требуем совпадение номера модели.
    digits = [token for token in tokens if token.isdigit() or (token in _ROMAN and len(token) > 1)]
    if any(not has(token) for token in digits):
        return False

    # Учитываем варианты модели.
    title_variants = {word for word in VARIANT_WORDS if word in word_set}
    model_variants = {word for word in VARIANT_WORDS if word in tokens}
    if model_variants - set(matched):
        return False
    if title_variants - model_variants:
        return False

    # Все слова модели обязательны.
    return len(matched) == len(tokens)


def _drop_outliers(items: List[Dict]) -> List[Dict]:
    """Убирает дешёвые выбросы: амбушюры и чехлы стоят в разы меньше самих наушников."""
    prices = sorted(float(item.get("price") or 0) for item in items if item.get("price"))
    if len(prices) < 3:
        return items
    median = prices[len(prices) // 2]
    floor = median * 0.4
    return [item for item in items if float(item.get("price") or 0) >= floor]


# Приоритет стабильных магазинов.
FAST_SHOPS = ["Wildberries", "Ozon", "Яндекс Маркет", "Lamoda", "Лемана ПРО"]


def search_models(
    models: List[str],
    shops: List[str] | None = None,
    limit_per_store: int = 3,
    timeout: float = 180.0,
    query: str = "",
) -> Dict:
    """Ищет каждую модель по магазинам: (модель, магазин) — отдельная задача.

    query — исходный запрос покупателя: из него берём цвет («розовые кроксы»),
    дописываем его в поисковую фразу и оставляем только товары этого цвета.
    """
    clean = [m.strip() for m in models if m and m.strip()][:4]
    if not clean:
        return {"models": [], "groups": [], "items": []}

    colors = detect_colors(query) or detect_colors(" ".join(clean))
    color_suffix = (" " + " ".join(colors)) if colors else ""
    if colors:
        print(f"[цвет] ищем только: {', '.join(colors)}")
    flavors = detect_flavors(query) or detect_flavors(" ".join(clean))
    flavor_suffix = (" " + " ".join(flavors)) if flavors else ""
    if flavors:
        print(f"[вкус] ищем только: {', '.join(flavors)}")

    selected = [(name, func) for name, func in SHOPS if name in (shops or FAST_SHOPS)]
    if not selected:
        selected = [(name, func) for name, func in SHOPS if name in FAST_SHOPS]

    print(f"\n=== Поиск моделей: {', '.join(clean)} ===")
    started = time.time()
    buckets: Dict[str, List[Dict]] = {model: [] for model in clean}
    stats: List[Dict] = []

    def task(model: str, name: str, func: Callable) -> Dict:
        if colors or flavors:
            # Ищем с учётом цвета или вкуса.
            base = re.sub(r"\([^)]*\)", " ", model)
            base = re.sub(r"\s+", " ", base).strip()
            if colors and not detect_colors(base):
                base += color_suffix
            if flavors and not detect_flavors(base):
                base += flavor_suffix
            search_text = base
        else:
            search_text = model
        result = _run_shop(name, func, search_text, limit_per_store)
        result["model"] = model
        return result

    pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL)
    futures = [
        pool.submit(task, model, name, func)
        for model in clean
        for name, func in selected
    ]
    try:
        for future in as_completed(futures, timeout=timeout):
            try:
                result = future.result()
            except Exception as error:
                result = {"model": "", "shop": "?", "items": [], "count": 0, "seconds": 0, "error": str(error)[:200]}
            buckets.setdefault(result["model"], []).extend(result["items"])
            stats.append(result)
            print(f"[{result['model']} / {result['shop']}] {result['count']} за {result['seconds']} с")
    except TimeoutError:
        print(f"[offers] не успели за {timeout} с — отдаём то, что уже собрано")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    groups = []
    all_items: List[Dict] = []
    for model in clean:
        raw = buckets.get(model, [])
        strict = [item for item in raw if _looks_like_model(model, item.get("title", ""))]
        if colors or flavors:
            wanted_colors = set(colors)
            wanted_flavors = set(flavors)

            def qualified(item):
                title = item.get("title", "")
                ok_color = (not wanted_colors) or bool(wanted_colors & set(detect_colors(title)))
                ok_flavor = (not wanted_flavors) or bool(wanted_flavors & set(detect_flavors(title)))
                return ok_color and ok_flavor

            strict = [item for item in strict if qualified(item)]
            if not strict:
                model_flavors = set(detect_flavors(model))
                if wanted_flavors and model_flavors and not (model_flavors & wanted_flavors):
                    # Не подменяем указанный вкус другим.
                    strict = []
                else:
                    # Если точной модели нет, ищем товар того же бренда с нужным цветом или вкусом.
                    brand = next((w for w in _model_tokens(model) if w.isalpha() and len(w) >= 3), "")
                    strict = [item for item in raw if qualified(item)
                              and (not brand or brand in (item.get("title") or "").lower())]
        relevant = _drop_outliers(strict) if len(strict) >= 3 else strict
        items = sorted(relevant, key=lambda item: float(item.get("price") or 0))
        all_items.extend(items)
        groups.append({"model": model, "items": items[:40], "found": len(items)})

    elapsed = round(time.time() - started, 1)
    print(f"=== Модели: {len(all_items)} предложений за {elapsed} с ===")

    return {
        "models": clean,
        "groups": groups,
        "items": all_items,
        "shops": stats,
        "elapsed": elapsed,
    }
