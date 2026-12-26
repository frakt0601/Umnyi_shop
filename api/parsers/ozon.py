import re
import json
import time
import urllib.parse
from typing import List, Dict
from playwright.sync_api import sync_playwright, Response
from parsers.base_parser import BaseStoreParser

class OzonParser(BaseStoreParser):
    SHOP_NAME = "Ozon"
    BASE_URL = "https://www.ozon." + "\u0072\u0075"
    DEFAULT_RETURN = "7–30 дней (Ozon)"

    def __init__(self, debug_port: int = 9222):
        super().__init__(debug_port=debug_port)
        self._api_items: List[Dict] = []

    @staticmethod
    def _clean_seo_title(title: str) -> str:
        title = re.sub(
            r"(?:,\s*(?:в подарок|оригинал|гарантия|доставка|акция|новинка|хит|ростест|eac|global|для\s+).*)$",
            "",
            title,
            flags=re.IGNORECASE,
        )
        return re.sub(r"\s+", " ", title).strip(" ,/-")

    def _intercept_api(self, response: Response) -> None:
        if "entrypoint-api.bx/page/json/v2" not in response.url or response.status != 200:
            return

        try:
            data = response.json()
            for key, raw_widget in data.get("widgetStates", {}).items():
                if "searchResultsV2" not in key or not isinstance(raw_widget, str):
                    continue

                widget_json = json.loads(raw_widget)
                for item in widget_json.get("items", []):
                    title, price, rating, reviews_count = "", 0.0, 0.0, 0
                    stock_count: int | None = None
                    seller_name = ""

                    raw_link = item.get("action", {}).get("link", "")
                    product_url = self.normalize_url(raw_link.split("?")[0])

                    images = item.get("tileImage", {}).get("items", [])
                    image_url = images[0].get("image", {}).get("link", "") if images else ""

                    for state in item.get("mainState", []):
                        s_type = state.get("type")
                        s_id = state.get("id", "")
                        if s_type == "textAtom":
                            txt = state.get("textAtom", {}).get("text", "").strip()
                            if s_id == "name":
                                title = txt
                            elif "остал" in txt.lower():
                                stock_count = self.parse_stock_count(txt)
                            elif s_id in ("seller", "merchant", "brand") and not seller_name:
                                seller_name = txt
                        elif s_type == "priceV2":
                            prices = state.get("priceV2", {}).get("price", [])
                            if prices:
                                price = self.clean_price(prices[0].get("text", "") + " ₽")
                        elif s_type == "labelList":
                            for lbl in state.get("labelList", {}).get("items", []):
                                lbl_text = lbl.get("title", "").strip()
                                if "остал" in lbl_text.lower():
                                    stock_count = self.parse_stock_count(lbl_text)
                                if "₽" in lbl_text or "мес" in lbl_text.lower():
                                    continue
                                if re.fullmatch(r"[1-5][.,]\d", lbl_text):
                                    rating = float(lbl_text.replace(",", "."))
                                elif re.search(r"\b\d[\d\s\xa0]*\s*(?:отзыв|оцен)", lbl_text, re.IGNORECASE):
                                    digits = re.sub(r"[^\d]", "", lbl_text)
                                    if digits:
                                        reviews_count = int(digits)

                    if reviews_count == 0:
                        rating = 0.0

                    clean_title = self._clean_seo_title(title)
                    if clean_title and price > 0:
                        self._api_items.append({
                            "title": clean_title,
                            "shop": self.SHOP_NAME,
                            "price": price,
                            "product_url": product_url,
                            "image_url": image_url,
                            "rating": rating,
                            "reviews_count": reviews_count,
                            "seller_name": seller_name or "Продавец Ozon",
                            "seller_rating": 0.0,
                            "stock_count": stock_count,
                            "warranty": "По условиям продавца",
                            "return_policy": self.DEFAULT_RETURN,
                        })
        except Exception:
            pass

    def _extract_dom_fallback(self, page, limit: int) -> List[Dict]:
        if "/search" not in page.url and "text=" not in page.url:
            return []

        results = []
        seen = set()
        links = page.query_selector_all("a[href*='/product/']")
        for link in links:
            if len(results) >= limit:
                break
            try:
                card = link.evaluate_handle(
                    """el => {
                        let cur = el.parentElement;
                        while (cur && cur.parentElement) {
                            if (cur.getAttribute('data-index') !== null) return cur;
                            if (cur.innerText && cur.innerText.includes('₽')) return cur;
                            cur = cur.parentElement;
                        }
                        return el.parentElement;
                    }"""
                )
                if not card:
                    continue
                text = card.inner_text()
                price = self.clean_price(text)
                if price <= 0:
                    continue

                raw_href = link.get_attribute("href") or ""
                product_url = self.normalize_url(raw_href.split("?")[0])

                img_el = card.query_selector("img")
                raw_img = (img_el.get_attribute("src") or img_el.get_attribute("data-src") or "") if img_el else ""
                image_url = self.normalize_url(raw_img)

                rating, reviews_count = self.extract_rating_and_reviews(text)
                extra = self.extract_extra_fields(text)
                if not extra["seller_name"]:
                    extra["seller_name"] = "Продавец Ozon"

                lines = [
                    line.strip()
                    for line in text.split("\n")
                    if len(line.strip()) > 12
                    and "₽" not in line
                    and "%" not in line
                    and "отзыв" not in line.lower()
                    and "оцен" not in line.lower()
                    and "корзин" not in line.lower()
                    and "купить" not in line.lower()
                    and "осталось" not in line.lower()
                ]
                title = self._clean_seo_title(max(lines, key=len)) if lines else ""
                if title and title not in seen:
                    seen.add(title)
                    results.append({
                        "title": title,
                        "shop": self.SHOP_NAME,
                        "price": price,
                        "product_url": product_url,
                        "image_url": image_url,
                        "rating": rating,
                        "reviews_count": reviews_count,
                        **extra,
                    })
            except Exception:
                continue
        return results

    def parse(self, query: str, limit: int = 10, retries: int = 1) -> List[Dict]:
        self.ensure_chrome()
        encoded_query = urllib.parse.quote(query)
        target_url = f"{self.BASE_URL}/search/?text={encoded_query}"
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

                    search_input = page.locator("input[name='text'], input[placeholder*='Ozon']").first
                    search_input.wait_for(state="visible", timeout=6000)
                    search_input.click()
                    page.wait_for_timeout(300)
                    search_input.fill(query)
                    page.wait_for_timeout(400)
                    page.keyboard.press("Enter")

                    try:
                        page.wait_for_url(lambda u: "/search" in u or "text=" in u, timeout=4000)
                    except Exception:
                        page.goto(target_url, wait_until="domcontentloaded", timeout=25000, referer=self.BASE_URL + "/")

                    for step in range(30):
                        if len(self._api_items) >= limit:
                            break
                        if step in (10, 20):
                            for btn_text in ("Обновить страницу", "Обновить"):
                                btn = page.locator(f"button:has-text('{btn_text}')").first
                                if btn.is_visible():
                                    btn.click()
                                    break
                        if step == 12:
                            page.mouse.wheel(0, 800)
                        page.wait_for_timeout(150)

                    if self._api_items:
                        seen = set()
                        for item in self._api_items:
                            if item["title"] not in seen and len(final_results) < limit:
                                seen.add(item["title"])
                                final_results.append(item)

                    if len(final_results) < limit:
                        dom_items = self._extract_dom_fallback(page, limit - len(final_results))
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
                time.sleep(1.0)

        if final_results:
            self.save_to_db(final_results)
        return final_results

def parse_ozon(query: str, limit: int = 10) -> List[Dict]:
    return OzonParser().parse(query=query, limit=limit)
