"""Клиент DeepSeek через оплаченный прокси (OpenAI-совместимый API)."""
import os
import time

import requests

from gigachat_client import _load_env, extract_json

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
DEFAULT_BASE = "https://xn----8sbanuaoj0agetu.xn--p1ai/v1"
DEFAULT_MODEL = "deepseek-flash"


def _setting(name: str, default: str = "") -> str:
    _load_env()
    return os.environ.get(name, "").strip() or default


def api_key() -> str:
    key = _setting("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("Не задан DEEPSEEK_API_KEY в api/.env")
    return key


def available() -> bool:
    return bool(_setting("DEEPSEEK_API_KEY"))


def _verify():
    bundle = _setting("DEEPSEEK_CA_BUNDLE")
    if bundle and not os.path.isabs(bundle):
        bundle = os.path.join(os.path.dirname(os.path.abspath(__file__)), bundle)
    return bundle if bundle and os.path.isfile(bundle) else True


def _session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    session.proxies = {"http": "", "https": ""}
    return session


def _post(payload: dict, attempts: int) -> dict:
    """Отправляет запрос и возвращает message из первого выбора."""
    base = _setting("DEEPSEEK_BASE_URL", DEFAULT_BASE).rstrip("/")
    last_error = None

    for attempt in range(attempts):
        try:
            response = _session().post(
                base + "/chat/completions",
                headers={
                    "Authorization": "Bearer " + api_key(),
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json=payload,
                verify=_verify(),
                timeout=(10, 180),
            )
        except Exception as error:
            last_error = error
            time.sleep(1.5 * (attempt + 1))
            continue

        if response.status_code == 429 or response.status_code >= 500:
            last_error = RuntimeError(f"DeepSeek {response.status_code}: {response.text[:200]}")
            time.sleep(1.5 * (attempt + 1))
            continue
        if response.status_code != 200:
            raise RuntimeError(f"DeepSeek chat {response.status_code}: {response.text[:300]}")

        return response.json()["choices"][0]["message"]

    raise RuntimeError(f"DeepSeek недоступен: {last_error}")


def chat_message(messages, tools=None, temperature: float = 0.3, max_tokens: int = 2000,
                 model: str = "", attempts: int = 3, tool_choice: str = "auto") -> dict:
    """Полный ответ ассистента: content, reasoning_content, tool_calls."""
    if not model:
        model = _setting("DEEPSEEK_MODEL", DEFAULT_MODEL)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        # Для reasoning-модели задаём повышенный минимум токенов.
        "max_tokens": max(max_tokens, 1200),
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = tool_choice
    return _post(payload, attempts)


def chat(messages, temperature: float = 0.3, max_tokens: int = 2000, model: str = "",
         attempts: int = 3) -> str:
    """Спрашивает модель и возвращает текст ответа."""
    message = chat_message(messages, temperature=temperature, max_tokens=max_tokens,
                           model=model, attempts=attempts)
    return message.get("content") or ""
