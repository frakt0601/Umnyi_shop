"""Клиент GigaChat: получает токен и задаёт вопросы модели."""
import json
import os
import re
import time
import uuid

import requests

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"

_token = {"value": None, "expires_at": 0}


def _load_env() -> None:
    """Читает .env, если переменные ещё не заданы в окружении."""
    if not os.path.isfile(ENV_PATH):
        return
    with open(ENV_PATH, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def _auth_key() -> str:
    _load_env()
    key = os.environ.get("GIGACHAT_AUTH_KEY", "").strip()
    if not key:
        raise RuntimeError("Не задан GIGACHAT_AUTH_KEY в api/.env")
    return key


def _verify():
    _load_env()
    bundle = os.environ.get("GIGACHAT_CA_BUNDLE", "").strip()
    if bundle and not os.path.isabs(bundle):
        bundle = os.path.join(os.path.dirname(os.path.abspath(__file__)), bundle)
    return bundle if bundle and os.path.isfile(bundle) else True


def _session() -> requests.Session:
    """Своя сессия без системного прокси: VPN ломает соединение с GigaChat и магазинами."""
    session = requests.Session()
    session.trust_env = False
    session.proxies = {"http": "", "https": ""}
    return session


def get_token(force: bool = False) -> str:
    """Возвращает токен доступа, обновляет его за минуту до конца жизни."""
    if not force and _token["value"] and time.time() < _token["expires_at"] - 60:
        return _token["value"]

    _load_env()
    scope = os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
    headers = {
        "Authorization": "Basic " + _auth_key(),
        "RqUID": str(uuid.uuid4()),
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    response = _session().post(
        AUTH_URL,
        headers=headers,
        data={"scope": scope},
        verify=_verify(),
        timeout=30,
    )
    if response.status_code != 200:
        raise RuntimeError(f"GigaChat auth {response.status_code}: {response.text[:300]}")

    data = response.json()
    _token["value"] = data["access_token"]
    _token["expires_at"] = data.get("expires_at", 0) / 1000 or time.time() + 1500
    return _token["value"]


def chat(messages, temperature: float = 0.3, max_tokens: int = 2000, model: str = "",
         attempts: int = 3) -> str:
    """Отправляет сообщения модели и возвращает текст ответа. Повторяет при обрыве сети."""
    if not model:
        _load_env()
        model = os.environ.get("GIGACHAT_MODEL", "GigaChat-2-Max")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    last_error = None

    for attempt in range(attempts):
        try:
            token = get_token(force=attempt > 0)
            response = _session().post(
                CHAT_URL,
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
                json=payload,
                verify=_verify(),
                timeout=(10, 90),
            )
        except Exception as error:
            last_error = error
            time.sleep(1.5 * (attempt + 1))
            continue

        if response.status_code == 401:
            try:
                get_token(force=True)
            except Exception:
                pass
            continue
        if response.status_code == 429 or response.status_code >= 500:
            last_error = RuntimeError(f"GigaChat {response.status_code}: {response.text[:200]}")
            time.sleep(1.5 * (attempt + 1))
            continue
        if response.status_code != 200:
            raise RuntimeError(f"GigaChat chat {response.status_code}: {response.text[:300]}")

        data = response.json()
        return data["choices"][0]["message"]["content"]

    raise RuntimeError(f"GigaChat недоступен: {last_error}")


def _try_load(chunk: str):
    """Пробует разобрать кусок текста как JSON, починив типичные огрехи модели."""
    try:
        return json.loads(chunk)
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r",\s*([}\]])", r"\1", chunk)
    fixed = fixed.replace("\n", " ").replace("\t", " ")
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        return None


def _unwrap(data):
    """Если модель вернула массив, собираем из него один объект ответа."""
    if isinstance(data, list):
        objects = [item for item in data if isinstance(item, dict)]
        if not objects:
            raise ValueError("В ответе модели нет объектов")
        for item in objects:
            if "devices" in item or "товары" in item:
                return item
        return {"devices": objects}
    if isinstance(data, dict):
        return data
    raise ValueError("Неожиданный формат ответа модели")


def _salvage(text: str):
    """Собирает ответ по кускам: работает, если JSON оборвался на середине."""
    devices = []
    chunks = text.split('"name"')[1:]

    for chunk in chunks:
        name_match = re.search(r'\s*:\s*"([^"]+)"', chunk)
        if not name_match:
            continue
        name = name_match.group(1)

        price_match = re.search(r'"price"\s*:\s*"([^"]*)"', chunk)
        specs = [
            {"key": key, "value": value}
            for key, value in re.findall(r'"key"\s*:\s*"([^"]*)"\s*,\s*"value"\s*:\s*"([^"]*)"', chunk)
        ]
        if specs:
            devices.append({"name": name, "price": price_match.group(1) if price_match else "", "specs": specs})

    if not devices:
        raise ValueError("Не удалось восстановить ответ")

    summary_match = re.search(r'"summary"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    best_match = re.search(r'"best"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    where_match = re.search(r'"where"\s*:\s*"((?:[^"\\]|\\.)*)"', text)

    return {
        "summary": summary_match.group(1) if summary_match else "",
        "devices": devices,
        "best": best_match.group(1) if best_match else "",
        "where": where_match.group(1) if where_match else "",
        "salvaged": True,
    }


def extract_json(text: str) -> dict:
    """Достаёт JSON из ответа модели: объект, массив, в ```json или с мусором вокруг."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Пустой ответ модели")

    candidates = []
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fenced:
        candidates.append(fenced.group(1).strip())
    candidates.append(text)

    for chunk in candidates:
        data = _try_load(chunk)
        if data is not None:
            return _unwrap(data)

    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            data = _try_load(text[start : end + 1])
            if data is not None:
                return _unwrap(data)

    # последняя попытка: ответ мог оборваться по лимиту токенов
    return _salvage(text)


if __name__ == "__main__":
    print("токен:", get_token()[:12] + "...")
    print(chat([{"role": "user", "content": "Скажи одним предложением, чем отличается OLED от IPS."}]))
