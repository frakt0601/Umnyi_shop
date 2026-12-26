"""Проверка разбора JSON из ответов модели."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gigachat_client import extract_json

samples = [
    '[{"summary": "тест", "devices": [{"name": "A", "price": "1000", "specs": [{"key": "k", "value": "v"}]}], "best": "A", "where": "WB"}]',
    '```json\n{"summary": "объект", "devices": [], "best": "", "where": ""}\n```',
    'Вот ответ: {"devices": [{"name": "B"}], "summary": "с мусором"} конец',
    '[{"name": "C", "price": "5"}]',
    '{"summary": "запятая", "devices": [], }',
]

for index, sample in enumerate(samples, 1):
    try:
        result = extract_json(sample)
        print(index, "ок:", str(result)[:110])
    except Exception as error:
        print(index, "ОШИБКА:", error)
