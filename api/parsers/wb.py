import os
import re
import json
import time
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict
from playwright.sync_api import sync_playwright, Response
from parsers.base_parser import BaseStoreParser

_BASKET_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wb_baskets.json")
_basket_cache = {}
_basket_lock = threading.Lock()

def _load_basket_cache():
    if _basket_cache:
        return
    try:
        with open(_BASKET_FILE, "r", encoding="utf-8") as handle:
            _basket_cache.update(json.load(handle))
    except Exception:
        pass

def _save_basket_cache(vol, basket):
    _load_basket_cache()
    _basket_cache[str(vol)] = basket
    try:
        with open(_BASKET_FILE, "w", encoding="utf-8") as handle:
            json.dump(_basket_cache, handle)
    except Exception:
        pass

def _resolve_basket(vol: int, nm_id: int) -> str:
    _load_basket_cache()
    with _basket_lock:
        known = _basket_cache.get(str(vol))
    if known:
        return known

    path = f"/vol{vol}/part{nm_id // 1000}/{nm_id}/images/c516x688/1.webp"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def probe(number):
        host = f"basket-{number:02d}"
        try:
            request = urllib.request.Request(
                f"https://{host}.wbbasket.ru{path}",
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Range": "bytes=0-0"},
            )
            with opener.open(request, timeout=4) as response:
                if response.status in (200, 206):
                    return number
        except Exception:
            return None
        return None

    for start in range(26, 81, 6):
        with ThreadPoolExecutor(max_workers=6) as pool:
            for found in pool.map(probe, range(start, min(start + 6, 81))):
                if found:
                    basket = f"{found:02d}"
                    with _basket_lock:
                        _save_basket_cache(vol, basket)
                    print(f"[Wildberries] vol {vol} → basket-{basket}")
                    return basket
    return "25"

class WildberriesParser(BaseStoreParser):
    SHOP_NAME = "Wildberries"
    BASE_URL = "https://www.wildberries." + "\u0072\u0075"
    DEFAULT_RETURN = "14–21 день (по правилам WB)"

    def __init__(self, debug_port: int = 9222):
        super().__init__(debug_port=debug_port)
        self._api_items: List[Dict] = []

    @staticmethod
    def _get_basket(vol: int) -> str:
        if vol <= 143: return "01"
        elif vol <= 287: return "02"
        elif vol <= 431: return "03"
        elif vol <= 719: return "04"
        elif vol <= 1007: return "05"
        elif vol <= 1061: return "06"
        elif vol <= 1115: return "07"
        elif vol <= 1169: return "08"
        elif vol <= 1313: return "09"
        elif vol <= 1601: return "10"
        elif vol <= 1655: return "11"
        elif vol <= 1919: return "12"
        elif vol <= 2045: return "13"
        elif vol <= 2189: return "14"
        elif vol <= 2405: return "15"
        elif vol <= 2621: return "16"
        elif vol <= 2837: return "17"
        elif vol <= 3053: return "18"
        elif vol <= 3269: return "19"
        elif vol <= 3485: return "20"
        elif vol <= 3701: return "21"
        elif vol <= 3917: return "22"
        elif vol <= 4133: return "23"
        elif vol <= 4349: return "24"
        else: return "25"

    def _basket_for(self, vol: int, nm_id: int) -> str:
        if vol > 4349:
            return _resolve_basket(vol, nm_id)
        return self._get_basket(vol)

    def _build_wb_image_url(self, nm_id: int) -> str:
        vol = nm_id // 100000
        part = nm_id // 1000
        return f"https://basket-{self._basket_for(vol, nm_id)}.wbbasket.ru/vol{vol}/part{part}/{nm_id}/images/c516x688/1.webp"

    def _fetch_card_details(self, item: Dict) -> Dict:
        nm_id = item.pop("_nm_id", 0)
        if not nm_id:
            return item

        need_rating = item["rating"] == 0 or item["reviews_count"] == 0
        need_seller = not item.get("seller_name")
        if not need_rating and not need_seller:
            return item

        vol, part = nm_id // 100000, nm_id // 1000
        url = f"https://basket-{self._basket_for(vol, nm_id)}.wbbasket.ru/vol{vol}/part{part}/{nm_id}/info/ru/card.json"
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if need_rating:
                        rev = int(data.get("feedbacks") or data.get("nm_feedbacks") or 0)
                        rat = float(data.get("nm_review_rating") or 0.0) if rev > 0 else 0.0
                        item["reviews_count"] = rev
                        item["rating"] = rat
                    if need_seller:
                        selling = data.get("selling") or {}
                        item["seller_name"] = str(selling.get("brand_name") or selling.get("supplier_name") or "").strip()

                    for opt in data.get("options", []):
                        opt_name = str(opt.get("name", "")).lower()
                        if "гарант" in opt_name:
                            item["warranty"] = str(opt.get("value", "")).strip()
                            break
        except Exception:
            pass
        return item

    def _intercept_wb_api(self, response: Response) -> None:
        if response.status != 200:
            return
        if any(k in response.url for k in ("exactmatch", "search.wb", "u-search", "recom.wb")):
            try:
                data = response.json()
                products = data.get("data", {}).get("products", []) or data.get("products", [])
                for prod in products:
                    nm_id = prod.get("id")
                    brand = prod.get("brand", "").strip()
                    name = prod.get("name", "").strip()
                    title = f"{brand} / {name}".strip(" /") if brand else name

                    price = 0.0
                    sizes = prod.get("sizes", [])
                    if sizes and isinstance(sizes[0], dict):
                        price = sizes[0].get("price", {}).get("product", 0) / 100.0
                    if price <= 0:
                        price = prod.get("salePriceU", 0) / 100.0

                    rev = int(prod.get("feedbacks", 0) or prod.get("nmFeedbacks", 0) or 0)
                    rat = float(prod.get("nmReviewRating") or prod.get("reviewRating") or 0.0) if rev > 0 else 0.0

                    seller_name = str(prod.get("supplier") or "").strip()
                    seller_rating = float(prod.get("supplierRating") or 0.0)

                    # Считаем суммарный остаток по складам из sizes[].stocks[].qty или totalQuantity
                    qty_sum = 0
                    for sz in sizes:
                        if isinstance(sz, dict):
                            for st in sz.get("stocks", []):
                                if isinstance(st, dict):
                                    qty_sum += int(st.get("qty") or 0)
                    total_qty = qty_sum if qty_sum > 0 else int(prod.get("totalQuantity") or 0)
                    stock_count = total_qty if total_qty > 0 else None

                    if title and price > 0:
                        self._api_items.append({
                            "_nm_id": nm_id,
                            "title": title,
                            "shop": self.SHOP_NAME,
                            "price": price,
                            "product_url": f"{self.BASE_URL}/catalog/{nm_id}/detail.aspx",
                            "image_url": self._build_wb_image_url(nm_id) if nm_id else "",
                            "rating": rat,
                            "reviews_count": rev,
                            "seller_name": seller_name,
                            "seller_rating": seller_rating,
                            "stock_count": stock_count,
                            "warranty": "По условиям продавца",
                            "return_policy": self.DEFAULT_RETURN,
                        })
            except Exception:
                pass

    def parse(self, query: str, limit: int = 10, retries: int = 2) -> List[Dict]:
        self.ensure_chrome()
        encoded_query = urllib.parse.quote(query)
        search_url = f"{self.BASE_URL}/catalog/0/search.aspx?search={encoded_query}"

        for attempt in range(1, retries + 1):
            self._api_items.clear()
            got_data = threading.Event()

            def on_resp(response: Response):
                self._intercept_wb_api(response)
                if len(self._api_items) >= limit:
                    got_data.set()

            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(self.endpoint)
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = context.new_page()
                page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                page.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.resource_type in {"image", "media"}
                    else route.continue_(),
                )
                page.on("response", on_resp)

                try:
                    page.goto(search_url, wait_until="domcontentloaded", timeout=25000)
                    for step in range(45):
                        if got_data.is_set():
                            break
                        if step in (12, 25):
                            page.mouse.wheel(0, 900)
                        page.wait_for_timeout(150)

                    if not self._api_items:
                        for card in page.query_selector_all("article.product-card")[:limit]:
                            text = card.inner_text()
                            price = self.clean_price(text)
                            link_el = card.query_selector("a.product-card__link, a[href*='/catalog/']")
                            title = (link_el.get_attribute("aria-label") if link_el else "").strip()
                            href = (link_el.get_attribute("href") if link_el else "").split("?")[0]
                            nm_match = re.search(r"/catalog/(\d+)/", href)
                            nm_id = int(nm_match.group(1)) if nm_match else 0
                            extra = self.extract_extra_fields(text)
                            if title and price > 0:
                                self._api_items.append({
                                    "_nm_id": nm_id,
                                    "title": title,
                                    "shop": self.SHOP_NAME,
                                    "price": price,
                                    "product_url": self.normalize_url(href),
                                    "image_url": self._build_wb_image_url(nm_id) if nm_id else "",
                                    "rating": 0.0,
                                    "reviews_count": 0,
                                    **extra,
                                })
                except Exception as e:
                    print(f"[{self.SHOP_NAME}] Сбой {attempt}: {e}")
                finally:
                    try:
                        page.remove_listener("response", on_resp)
                        page.close()
                    except Exception:
                        pass

            if self._api_items:
                break
            if attempt < retries:
                time.sleep(1.0)

        unique_items: List[Dict] = []
        seen = set()
        for item in self._api_items:
            if item["title"] not in seen and len(unique_items) < limit:
                seen.add(item["title"])
                unique_items.append(item)

        with ThreadPoolExecutor(max_workers=len(unique_items) or 1) as pool:
            results = list(pool.map(self._fetch_card_details, unique_items))

        if results:
            self.save_to_db(results)
        return results

def parse_wildberries(query: str, limit: int = 10) -> List[Dict]:
    return WildberriesParser().parse(query=query, limit=limit)

if __name__ == "__main__":
    for item in parse_wildberries("наушники", limit=5):
        print(f"- {item['title']} | {item['price']} ₽ | Остаток: {item['stock_count']} шт | Продавец: {item['seller_name']} ({item['seller_rating']})")
