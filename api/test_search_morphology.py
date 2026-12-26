"""Регрессия поиска: русские окончания и уменьшительные формы товаров."""
from main import _normalize, _title_matches, _word_matches


def check(ok, label):
    if not ok:
        raise AssertionError(label)
    print("OK", label)


# Слова, которые должны находиться
for query, title_word in [
    ("сковородка", "сковорода"),
    ("сковородка", "сковородки"),
    ("антипригарная", "антипригарным"),
    ("антипригарная", "антипригарной"),
    ("наушники", "наушников"),
    ("наушники", "наушниками"),
    ("наушники", "стереонаушники"),
    ("смартфон", "смартфоны"),
    ("смартфон", "смартфоном"),
    ("кофемашина", "кофемашины"),
]:
    check(_word_matches(query, title_word), f"{query} ~ {title_word}")

# Слова, которые не должны находиться
for query, title_word in [
    ("сковородка", "с"),
    ("смартфон", "смарт"),
    ("кофемашина", "кофе"),
    ("кофемашина", "машина"),
    ("кеды", "vans"),
    ("наушники", "чехол"),
]:
    check(not _word_matches(query, title_word), f"{query} !~ {title_word}")

check(_title_matches("Сковорода Scovo со съёмной ручкой, 24 см антипригарная", ["сковородка", "антипригарная"]), "full target title")
check(not _title_matches("Смарт-часы AmazFit Bip 5", ["смартфон"]), "no smartphone false positive")
check(not _title_matches("Стиральная машина HISENSE", ["кофемашина"]), "no coffee-machine false positive")
check(_normalize("  Сковородка  Антипригарная! ") == "сковородка антипригарная", "normalize")
print("All search morphology checks passed.")
