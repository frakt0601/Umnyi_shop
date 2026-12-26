"""Регрессия: агент не говорит про nanoreview и не пишет оговорки о недостающих характеристиках."""
from agent import _clean_agent_text, _clean_agent_response


def check(ok, label):
    if not ok:
        raise AssertionError(label)
    print("OK", label)


quote = ("Если нужен максимально точный набор характеристик (версия Bluetooth, точная автономность), "
         "уточните — nanoreview по этой модели данных не даёт.")
cleaned = _clean_agent_text(quote)
check(not cleaned, "exact complaint quote is removed")

for bad in [
    "Если нужны точные характеристики, уточните у продавца.",
    "Версия Bluetooth неизвестна, точная автономность не указана.",
    "Точных данных о версии Bluetooth и автономности нет.",
    "Характеристики уточняются у продавца.",
    "Nano review по этой модели не содержит информации.",
    "Если нужен максимально точный набор характеристик — уточните.",
]:
    out = _clean_agent_text(bad)
    check(not out, "removed: " + bad[:45])

good = "Смартфон X — хороший выбор для съёмки. Bluetooth 5.3, автономность до 30 часов."
check(_clean_agent_text(good) == good, "useful facts preserved")

mixed = "Смартфон X лучше по камере. " + quote + " Цена — от 30 000 ₽."
out = _clean_agent_text(mixed)
check(out == "Смартфон X лучше по камере. Цена — от 30 000 ₽.", "useful sentences around complaint survive: " + out)

data = {
    "summary": quote,
    "best": good,
    "where": "Искать в магазинах электроники.",
    "clarify": "Версия Bluetooth неизвестна, уточните у продавца.",
    "devices": [{
        "name": "Смартфон X",
        "pros": ["Хорошая камера", "Автономность неизвестна"],
        "specs": [
            {"key": "Версия Bluetooth", "value": "5.3"},
            {"key": "Автономность", "value": "уточняется"},
            {"key": "Экран", "value": "6.7 OLED"},
        ],
        "fullSpecs": [
            {"group": "Основное", "items": [
                {"key": "NanoReview Score", "value": "89"},
                {"key": "Экран", "value": "6.7 OLED"},
            ]},
            {"group": "Питание", "items": [
                {"key": "Автономность", "value": "уточняется"},
            ]},
        ],
    }],
    "personalization": None,
}
res = _clean_agent_response(data)
check(res["summary"] == "Сравниваем подходящие модели по доступным характеристикам.", "summary fallback is neutral")
check(res["best"] == good, "best preserved")
check("nanoreview" not in str(res) and "nanoreview" not in res["summary"].lower(), "no source mention")
check(res["clarify"] == "", "disclaimer clarify cleared")
check(res["devices"][0]["pros"] == ["Хорошая камера"], "bad pros removed")
check(res["devices"][0]["specs"] == [
    {"key": "Версия Bluetooth", "value": "5.3"},
    {"key": "Экран", "value": "6.7 OLED"},
], "empty spec row removed, factual rows kept")
check(res["devices"][0]["fullSpecs"] == [
    {"group": "Основное", "items": [{"key": "Экран", "value": "6.7 OLED"}]},
], "full specs source row and placeholder-only group removed")
print("All agent text cleanup checks passed.")
