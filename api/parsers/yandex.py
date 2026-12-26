import re
import json
import time
import urllib.parse
from typing import List, Dict
from playwright.sync_api import sync_playwright, Response
from parsers.base_parser import BaseStoreParser

class YandexMarketParser(BaseStoreParser):
    SHOP_NAME = "Яндекс Маркет"
    BASE_URL = "https://market.yandex." + "\u0072\u0075"
    DEFAULT_RETURN = "7–15 дней (Яндекс Маркет)"

    def __init__(self, debug_port: int = 9222):
        super().__init__(debug_port=debug_port)
        self._api_items: List[Dict] = []

    def _extract_recursive(self, obj) -> None:
        if isinstance(obj, dict):
            title = obj.get("rawTitle") or (
                obj.get("titles", {}).get("raw") if isinstance(obj.get("titles"), dict) else None
            )
            prices = obj.get("prices", {})

            if title and isinstance(prices, dict):
                raw_val = (
                    prices.get("value")
                    or prices.get("min")
                    or (prices.get("discount", {}).get("current") if isinstance(prices.get("discount"), dict) else None)
                )
                if raw_val:
                    price = self.clean_price(str(raw_val) + " ₽")
                    if price > 0:
                        raw_url = obj.get("urls", {}).get("direct") or obj.get("slug") or ""
                        if raw_url and not raw_url.startswith("http") and not raw_url.startswith("/"):
                            product_id = obj.get("id") or obj.get("productId")
                            raw_url = f"/product--{raw_url}/{product_id}" if product_id else ""
                        product_url = self.normalize_url(raw_url.split("?")[0])

                        pictures = obj.get("pictures", [])
                        raw_img = ""
                        if pictures and isinstance(pictures, list) and isinstance(pictures[0], dict):
                            raw_img = pictures[0].get("url") or pictures[0].get("original", {}).get("url", "")
                        image_url = self.normalize_url(raw_img)

                        rating_obj = obj.get("rating")
                        if isinstance(rating_obj, dict):
                            raw_rating = float(rating_obj.get("value") or rating_obj.get("rating") or 0.0)
                            reviews_count = int(
                                rating_obj.get("count")
                                or rating_obj.get("reviews")
                                or rating_obj.get("opinions")
                                or 0
                            )
                        else:
                            raw_rating = float(rating_obj or 0.0)
                            reviews_count = int(
                                obj.get("reviews")
                                or obj.get("reviewsCount")
                                or obj.get("opinions")
                                or obj.get("opinionsCount")
                                or 0
                            )
                        rating = raw_rating if reviews_count > 0 else 0.0

                        shop_info = obj.get("shop") or obj.get("supplier") or {}
                        seller_name = ""
                        seller_rating = 0.0
                        if isinstance(shop_info, dict):
                            seller_name = str(shop_info.get("name") or shop_info.get("title") or "").strip()
                            seller_rating = float(shop_info.get("rating") or 0.0)

                        raw_stock = obj.get("stock") or obj.get("availableCount") or obj.get("count")
                        stock_count = int(raw_stock) if isinstance(raw_stock, int) and raw_stock >= 0 else None

                        self._api_items.append({
                            "title": str(title).strip(),
                            "shop": self.SHOP_NAME,
                            "price": price,
                            "product_url": product_url,
                            "image_url": image_url,
                            "rating": rating,
                            "reviews_count": reviews_count,
                            "seller_name": seller_name,
                            "seller_rating": seller_rating,
                            "stock_count": stock_count,
                            "warranty": "По условиям продавца",
                            "return_policy": self.DEFAULT_RETURN,
                        })

            for value in obj.values():
                self._extract_recursive(value)
        elif isinstance(obj, list):
            for item in obj:
                self._extract_recursive(item)

    def _intercept_api(self, response: Response) -> None:
        if response.status != 200:
            return
        if not any(k in response.url for k in ("api/resolve", "api/v1", "graphql", "search")):
            return
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type:
            return
        try:
            self._extract_recursive(response.json())
        except Exception:
            pass

    def _extract_embedded_json(self, page) -> None:
        try:
            scripts = page.query_selector_all("script[type='application/json'], script[data-zone-data]")
            for script in scripts:
                raw = script.inner_text()
                if "rawTitle" in raw or "prices" in raw:
                    self._extract_recursive(json.loads(raw))
        except Exception:
            pass

    def _is_captcha(self, page) -> bool:
        try:
            if "showcaptcha" in page.url:
                return True
            title = page.title() or ""
            if "Ой!" in title or "робот" in title.lower():
                return True
        except Exception:
            pass
        return False

    def _wait_for_captcha_solve(self, page, max_wait_sec: int = 60) -> bool:
        if not self._is_captcha(page):
            return True

        print(f"[{self.SHOP_NAME}] Обнаружена SmartCaptcha — пройдите проверку в окне Chrome (ждём до {max_wait_sec} с)...")
        for _ in range(max_wait_sec * 2):
            page.wait_for_timeout(500)
            if not self._is_captcha(page):
                print(f"[{self.SHOP_NAME}] Капча пройдена, ждём загрузку выдачи...")
                page.wait_for_timeout(2000)
                return True
        return False

    def _enrich_ym_dom_cards(self, page, limit: int) -> List[Dict]:
        items = self.extract_cards(
            page,
            "article[data-autotest-id='product-snippet'], div[data-zone-name='productSnippet'], article",
            limit,
        )
        cards = page.query_selector_all("article[data-autotest-id='product-snippet'], div[data-zone-name='productSnippet'], article")
        for idx, card in enumerate(cards):
            if idx >= len(items):
                break
            if not items[idx].get("seller_name"):
                lines = [l.strip() for l in card.inner_text().split("\n") if l.strip()]
                for i, line in enumerate(lines):
                    if "в корзину" in line.lower() and i > 0:
                        candidate = lines[i - 1]
                        if "курьер" not in candidate.lower() and "пвз" not in candidate.lower() and "₽" not in candidate:
                            items[idx]["seller_name"] = candidate
                        break
        return items

    def parse(self, query: str, limit: int = 10, retries: int = 1) -> List[Dict]:
        self.ensure_chrome()
        encoded_query = urllib.parse.quote(query)
        target_url = f"{self.BASE_URL}/search?text={encoded_query}"
        final_results: List[Dict] = []

        stealth_js = """
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        window.chrome = window.chrome || { runtime: {} };
        Object.defineProperty(navigator, 'languages', {get: () => ['ru-RU', 'ru', 'en-US', 'en']});
        """

        for attempt in range(1, retries + 1):
            self._api_items.clear()
            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(self.endpoint)
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = context.new_page()
                page.add_init_script(stealth_js)
                page.on("response", self._intercept_api)

                try:
                    page.goto(self.BASE_URL + "/", wait_until="domcontentloaded", timeout=20000)
                    if not self._wait_for_captcha_solve(page):
                        break

                    search_input = page.locator("input#header-search, input[name='text'], input[placeholder*='Найти']").first
                    try:
                        search_input.wait_for(state="visible", timeout=5000)
                        search_input.click()
                        page.wait_for_timeout(250)
                        search_input.fill(query)
                        page.wait_for_timeout(300)
                        page.keyboard.press("Enter")
                        page.wait_for_url(lambda u: "/search" in u or "text=" in u or "showcaptcha" in u, timeout=4000)
                    except Exception:
                        page.goto(target_url, wait_until="domcontentloaded", timeout=25000, referer=self.BASE_URL + "/")

                    if not self._wait_for_captcha_solve(page):
                        break

                    for step in range(40):
                        if self._is_captcha(page):
                            if not self._wait_for_captcha_solve(page):
                                break
                        if len(self._api_items) >= limit:
                            break
                        if step in (12, 25):
                            page.mouse.wheel(0, 900)
                        page.wait_for_timeout(150)

                    if not self._api_items:
                        self._extract_embedded_json(page)

                    if self._api_items:
                        seen = set()
                        for item in self._api_items:
                            if item["title"] not in seen and len(final_results) < limit:
                                seen.add(item["title"])
                                final_results.append(item)

                    if len(final_results) < limit:
                        dom_items = self._enrich_ym_dom_cards(page, limit - len(final_results))
                        existing = {x["title"] for x in final_results}
                        for item in dom_items:
                            if item["title"] not in existing:
                                existing.add(item["title"])
                                final_results.append(item)
                except Exception as e:
                    print(f"[{self.SHOP_NAME}] Сбой {attempt}: {e}")
                finally:
                    try:
                        page.remove_listener("response", self._intercept_api)
                        page.close()
                    except Exception:
                        pass

            if final_results:
                break
            if attempt < retries:
                time.sleep(1.2)

        if final_results:
            self.save_to_db(final_results)
        return final_results

def parse_yandex_market(query: str, limit: int = 10) -> List[Dict]:
    return YandexMarketParser().parse(query=query, limit=limit)

if __name__ == "__main__":
    for item in parse_yandex_market("наушники", limit=5):
        print(f"- {item['title']} | {item['price']} ₽ | Остаток: {item['stock_count']} шт | Продавец: {item['seller_name']}")
