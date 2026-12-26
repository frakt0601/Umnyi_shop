"""Чистые названия карточек товаров.

«POCO / Смартфон C85 8 256 ГБ BLACK с наушниками APods Pro 2»
→ «Смартфон POCO C85, 8/256».

Модуль также даёт ключ группировки: предложения разных магазинов одной модели
попадают в одну карточку, даже если магазины по-разному назвали товар.
"""
import re

# тип товара: (шаблон в названии, как подписывать карточку)
TYPE_RULES = [
    (r"\bсмартфон(ы|а|ов)?\b|\bмобильн\w* телефон\w*\b", "Смартфон"),
    (r"\bнаушник(и|ов)?\b|\bгарнитур\w*\b", "Наушники"),
    (r"\bноутбук(и|ов)?\b", "Ноутбук"),
    (r"\bпланшет(ы|ов)?\b", "Планшет"),
    (r"\bтелевизор(ы|ов)?\b|\bsmart tv\b|\bтв\b", "Телевизор"),
    (r"\bмонитор(ы|ов)?\b", "Монитор"),
    (r"\bклавиатур(а|ы|у)\b", "Клавиатура"),
    (r"\bмышь\b|\bмышк(а|и|у)\b", "Мышь"),
    (r"смарт[\s-]*час\w*|\bумные часы\b|\bчасы\b", "Часы"),
    (r"\bколонк(а|и|у)\b", "Колонка"),
    (r"\bпылесос(ы|ов)?\b", "Пылесос"),
    (r"\bстиральн\w* машин\w*\b", "Стиральная машина"),
    (r"\bхолодильник(и|ов)?\b", "Холодильник"),
    (r"\bкофемашин(а|ы)\b|\bкофеварк(а|и)\b", "Кофемашина"),
    (r"\bмикроволнов\w*\b", "Микроволновка"),
    (r"\bчайник(и|ов)?\b", "Чайник"),
    (r"\bсветильник(и|ов)?\b|\bлампочк(а|и)\b|\bлампа\b", "Светильник"),
    (r"\bкроссовк(и|ов)?\b", "Кроссовки"),
    (r"\bкуртк(а|и)\b", "Куртка"),
    (r"\bфутболк(а|и)\b", "Футболка"),
    (r"\bрюкзак(и|ов)?\b", "Рюкзак"),
    (r"\bчехол\b|\bчехлы\b", "Чехол"),
    (r"\bзащитн\w* стекл\w*\b|\bстекло\b", "Защитное стекло"),
    (r"\bроутер(ы|ов)?\b", "Роутер"),
    (r"\bпринтер(ы|ов)?\b", "Принтер"),
    (r"\bвеб[\s-]*камер(а|ы)\b", "Веб-камера"),
    (r"\bгеймпад\w*\b|\bджойстик\w*\b", "Геймпад"),
]

# бренды: как писать
BRANDS = {
    "apple": "Apple", "samsung": "Samsung", "xiaomi": "Xiaomi", "poco": "POCO",
    "honor": "Honor", "huawei": "Huawei", "realme": "realme", "oneplus": "OnePlus",
    "oppo": "OPPO", "vivo": "vivo", "tecno": "TECNO", "infinix": "Infinix",
    "motorola": "Motorola", "nokia": "Nokia", "sony": "Sony", "jbl": "JBL",
    "sven": "Sven", "estares": "Estares", "digma": "Digma", "bbk": "BBK",
    "dexp": "DEXP", "acer": "Acer", "asus": "ASUS", "lenovo": "Lenovo", "hp": "HP",
    "dell": "Dell", "msi": "MSI", "haier": "Haier", "lg": "LG", "bosch": "Bosch",
    "philips": "Philips", "redmi": "Redmi", "pioneer": "Pioneer", "marshall": "Marshall",
    "logitech": "Logitech", "delta plus": "Delta Plus", "deltaplus": "Delta Plus",
    "dyson": "Dyson", "kitfort": "Kitfort", "polaris": "Polaris",
    "beats": "Beats", "tcl": "TCL", "hisense": "Hisense", "meizu": "Meizu",
    "blackview": "Blackview", "oukitel": "Oukitel", "doogee": "Doogee",
    "nike": "Nike", "adidas": "Adidas", "puma": "Puma",
    "hoco": "Hoco", "commo": "Commo",
}

# по слову в названии понимаем бренд, даже если его не написали
BRAND_HINTS = {
    "iphone": "Apple", "ipad": "Apple", "macbook": "Apple", "airpods": "Apple",
    "galaxy": "Samsung",
}

# правильное написание частых слов модели
CASE_MAP = {
    "iphone": "iPhone", "ipad": "iPad", "macbook": "MacBook", "airpods": "AirPods",
    "galaxy": "Galaxy", "redmi": "Redmi", "note": "Note", "pro": "Pro", "max": "Max",
    "plus": "Plus", "ultra": "Ultra", "mini": "Mini", "air": "Air", "go": "Go",
    "spark": "Spark", "tune": "Tune", "free": "Free", "buds": "Buds", "detect": "Detect",
    "absolute": "Absolute", "suzuka": "Suzuka", "magicbook": "MagicBook", "smart": "Smart",
    "tv": "TV", "lte": "LTE", "nfc": "NFC", "fe": "FE", "se": "SE", "ce": "CE",
    "nc": "NC", "gt": "GT", "twk": "TWK", "wifi": "WiFi", "oled": "OLED",
    "amoled": "AMOLED", "lcd": "LCD", "led": "LED", "usb": "USB",
}

# слова-описания, которые в названии модели лишние
NOISE_WORDS = {
    "беспроводные", "беспроводной", "беспроводная", "проводные", "большие", "большой",
    "большая", "малые", "накладные", "внутриканальные", "противошумные", "шумоподавлением",
    "шумоподавление", "микрофоном", "микрофон", "музыкальные", "музыкальный", "смартфоном",
    "настенно", "потолочный", "светодиодный", "регулируемый", "цвета", "цвет", "света",
    "свет", "управление", "пультом", "для", "использования", "защитными", "касками",
    "новый", "новая", "новые", "оригинал", "оригинальный", "подарок", "подарком",
    "комплект", "комплектации", "версия", "глобальная", "ростест", "global", "dual",
    "esim", "sim", "желтые", "желтый", "желтая", "черный", "черная", "черные", "белый",
    "белая", "белые", "серый", "серая", "серые", "серебристый", "синий", "синяя",
    "синие", "зеленый", "зеленая", "красный", "красная", "розовый", "розовая", "золотой",
    "золотая", "фиолетовый", "фиолетовая", "бежевый", "графит", "титан", "титановый",
    "black", "white", "blue", "green", "red", "pink", "gray", "grey", "gold", "silver",
    "purple", "yellow", "orange", "beige", "titanium", "natural", "мужские", "женские",
    "гб", "gb", "тб", "tb", "оперативной", "встроенной", "памяти", "с", "со", "и", "в",
    "на", "по", "от", "до", "the", "with", "подарке", "подарка",
}

# слова, после которых модель заканчивается (начинается описание комплектации)
STOP_AFTER_MODEL = {
    "с", "со", "для", "и", "в", "на", "по", "плюс", "подарок", "подарком", "комплект",
    "версия", "глобальная", "ростест", "еас", "противоударный", "защитное", "стекло",
    "чехол", "наушниками", "адаптер", "адаптером", "зарядное",
}


def _plain(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    text = re.sub(r"[^0-9a-zа-я+/.]+", " ", text)
    return " ".join(text.split())


def _split_prefix(title: str):
    """«POCO / Смартфон C85 …» → («poco», «Смартфон C85 …»)."""
    if "/" in title:
        head, tail = title.split("/", 1)
        words = head.strip().split()
        if head.strip().lower() == "нет бренда":
            return "", tail.strip()
        if 0 < len(words) <= 2 and re.fullmatch(r"[A-Za-zА-Яа-яЁё.\- ]+", head.strip()):
            return head.strip().lower(), tail.strip()
    return "", title.strip()


def _find_type(text: str):
    """Тип товара — самое раннее совпадение в названии."""
    low = (text or "").lower().replace("ё", "е")
    best, best_pos = "", len(low) + 1
    for pattern, label in TYPE_RULES:
        match = re.search(pattern, low)
        if match and match.start() < best_pos:
            best, best_pos = label, match.start()
    return best


def _extract_config(text: str, brand: str) -> str:
    """8 256 ГБ → 8/256; 3+64 → 3/64; 256 ГБ → 256 ГБ."""
    low = (text or "").lower().replace("ё", "е")
    low = re.sub(r"(?<!\w)(гб|gb)(?!\w)", " гб ", low)
    low = re.sub(r"(?<!\w)(тб|tb)(?!\w)", " тб ", low)

    # 8/256, 3+64, 12/512 — с единицами или без
    match = re.search(r"\b(\d{1,2})\s*[/+]\s*(\d{2,4})\b", low)
    if match:
        return f"{match.group(1)}/{match.group(2)}"

    # «12 ГБ + 256 ГБ» и «8 ГБ+512 ГБ»
    match = re.search(r"\b(\d{1,2})\s*гб\s*\+\s*(\d{2,4})\s*гб\b", low)
    if match:
        return f"{match.group(1)}/{match.group(2)}"

    # «8 256 ГБ» — но у Apple первое число может быть номером модели (iPhone 14 128 ГБ)
    if brand != "Apple":
        match = re.search(r"\b(\d{1,2})\s+(\d{2,4})\s*(?:гб|тб)\b", low)
        if match and int(match.group(1)) <= 24:
            return f"{match.group(1)}/{match.group(2)}"

    match = re.search(r"\b(\d{2,4})\s*(гб|тб)\b", low)
    if match:
        return match.group(1) + (" ТБ" if match.group(2) == "тб" else " ГБ")
    return ""


def _find_brand(text: str, prefix: str) -> str:
    if prefix and prefix in BRANDS:
        return BRANDS[prefix]

    low = " " + (text or "").lower().replace("ё", "е") + " "
    found, found_pos = "", len(low) + 1
    for name, label in BRANDS.items():
        if len(name) < 3:
            continue
        match = re.search(r"(?<![a-zа-я0-9])" + re.escape(name) + r"(?![a-zа-я0-9])", low)
        if match and match.start() < found_pos:
            found, found_pos = label, match.start()
    if found:
        return found

    for hint, brand in BRAND_HINTS.items():
        if hint in low:
            return brand
    if prefix:
        return prefix[:1].upper() + prefix[1:]
    return ""


def _pretty(token: str) -> str:
    if token in CASE_MAP:
        return CASE_MAP[token]
    if any(ch.isdigit() for ch in token):
        return token.upper()
    return token[:1].upper() + token[1:] if token else token


def _model_tokens(text: str, brand: str, config: str) -> list:
    """Достаёт «C85» из «Смартфон C85 8 256 ГБ BLACK с наушниками…»."""
    text = (text or "").lower().replace("ё", "е")
    if config:
        text = text.replace(config.lower().replace("/", " "), " ")
        text = text.replace(config.lower(), " ")
    text = re.sub(r"\b\d{1,2}\s*[/+]\s*\d{2,4}\b", " ", text)
    text = re.sub(r"\b\d{1,2}\s*гб\s*\+\s*\d{2,4}\s*гб\b", " ", text)
    # «Galaxy Blue» у TECNO — цвет, а не серия
    text = re.sub(r"\bgalaxy\s+(blue|black|white|grey|gray|silver|green|purple|red|pink)\b", " ", text)
    tokens = re.findall(r"[0-9a-zа-я][0-9a-zа-я\-\.]*", text)

    brand_words = set((brand or "").lower().split())
    model = []
    for token in tokens:
        token = token.strip(".")
        if not token or token in brand_words:
            continue
        if token in STOP_AFTER_MODEL:
            break
        if not model and token in NOISE_WORDS:
            continue
        if token in NOISE_WORDS:
            break
        if re.fullmatch(r"\d{1,2}[/+]\d{2,4}", token):
            break
        # «8500 мА·ч» — характеристика, а не модель
        if token.isdigit() and len(token) >= 4:
            break
        if len(token) > 12 and re.fullmatch(r"[а-я\-]+", token):
            break
        model.append(token)
        if len(model) >= 4:
            break
    return model


def card_name(title: str) -> str:
    """Человеческое название карточки: «Смартфон POCO C85, 8/256»."""
    title = re.sub(r"\(\s*20\d\d\s*\)", " ", (title or "").strip())
    title = " ".join(title.split())
    if not title:
        return ""

    prefix, desc = _split_prefix(title)
    product_type = _find_type(desc) or _find_type(title)
    brand = _find_brand(desc if product_type else title, prefix)
    config = _extract_config(title, brand)

    # для модели берём описание без типа и бренда
    text_for_model = desc
    if product_type:
        for pattern, label in TYPE_RULES:
            if label == product_type:
                text_for_model = re.sub(pattern, " ", text_for_model, flags=re.I)
                break
    if brand:
        text_for_model = re.sub(r"(?i)(?<![a-zа-я0-9])" + re.escape(brand) + r"(?![a-zа-я0-9])", " ", text_for_model)

    tokens = _model_tokens(text_for_model, "", config)
    while tokens and tokens[-1] in NOISE_WORDS:
        tokens.pop()
    model = " ".join(_pretty(token) for token in tokens)

    parts = [part for part in (product_type, brand, model) if part]
    name = " ".join(parts).strip()
    if not name:
        name = title[:80]

    if config:
        name += ", " + config
    return name[:120]


def card_key(title: str) -> str:
    """Ключ группировки: тип + бренд + модель + конфигурация, без цвета и шума."""
    name = card_name(title).lower().replace("ё", "е")
    # тип товара в ключ не входит: «POCO C85 8/256» и «Смартфон POCO C85 8/256» — одно и то же
    for _, label in TYPE_RULES:
        prefix = label.lower()
        if name.startswith(prefix + " ") or name.startswith(prefix + ","):
            name = name[len(prefix):].lstrip(" ,")
            break
    key = re.sub(r"[^0-9a-zа-я]+", " ", name).strip()
    # «770 NC» и «770NC» — один ключ
    key = re.sub(r"(?<=\d) (?=[a-zа-я])", "", key)
    return re.sub(r"(?<=[a-zа-я]) (?=\d)", "", key)
