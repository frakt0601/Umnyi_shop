import os
import re
import sys
import time
import subprocess
import urllib.request
from typing import List, Dict

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

TEMP_DIR = os.path.join(PROJECT_ROOT, ".tmp")
os.makedirs(TEMP_DIR, exist_ok=True)
os.environ["TEMP"] = TEMP_DIR
os.environ["TMP"] = TEMP_DIR
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.environ.get(
    "PLAYWRIGHT_BROWSERS_PATH", os.path.join(os.environ.get("LOCALAPPDATA", TEMP_DIR), "ms-playwright")
)

from playwright.sync_api import Page
from database import SessionLocal, ItemDB

class BaseStoreParser:
    SHOP_NAME = "Unknown"
    BASE_URL = ""
    DEFAULT_RETURN = "14 дней"

    def __init__(self, debug_port: int = 9222):
        self.debug_port = debug_port
        self.endpoint = f"http://127.0.0.1:{self.debug_port}"
        self.profile_path = os.environ.get(
            "PARSER_PROFILE_DIR",
            os.path.join(os.environ.get("LOCALAPPDATA", PROJECT_ROOT), "SmartShoppingChrome"),
        )

    def _is_port_open(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.endpoint}/json/version", timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def ensure_chrome(self, timeout: int | None = None) -> None:
        wait_timeout = timeout or int(os.environ.get("PARSER_CHROME_TIMEOUT", "15"))
        if self._is_port_open():
            return

        candidates = [
            os.environ.get("PARSER_BROWSER_PATH", ""),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        chrome_bin = next((p for p in candidates if p and os.path.isfile(p)), None)
        if not chrome_bin:
            raise FileNotFoundError("Не найден ни Chrome, ни Edge.")

        os.makedirs(self.profile_path, exist_ok=True)
        subprocess.Popen(
            [
                chrome_bin,
                f"--remote-debugging-port={self.debug_port}",
                f"--user-data-dir={self.profile_path}",
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
                "--window-size=1366,768",
                "--no-proxy-server",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        for _ in range(wait_timeout * 2):
            if self._is_port_open():
                return
            time.sleep(0.5)
        raise TimeoutError(f"Не удалось дождаться запуска Chrome за {wait_timeout} с.")

    def restart_chrome(self) -> None:
        if os.name == "nt":
            cmd = f'for /f "tokens=5" %a in (\'netstat -aon ^| findstr :{self.debug_port}\') do taskkill /F /PID %a'
            subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)
        self.ensure_chrome()

    @staticmethod
    def enable_turbo_mode(page: Page) -> None:
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in {"image", "media", "font"}
            else route.continue_(),
        )

    @staticmethod
    def clean_price(raw_text: str, take_last: bool = False) -> float:
        matches = re.findall(r"(\d[\d\s\xa0]*)\s*₽", raw_text)
        if not matches:
            return 0.0
        target = matches[-1] if take_last else matches[0]
        digits = re.sub(r"[^\d]", "", target)
        return float(digits) if digits else 0.0

    @staticmethod
    def extract_rating_and_reviews(text: str) -> tuple[float, int]:
        rating = 0.0
        reviews = 0

        cleaned_lines = [
            line for line in text.split("\n")
            if "₽" not in line and "мес" not in line.lower() and "/ 5" not in line and "/5" not in line and "сплит" not in line.lower()
        ]
        flat_text = " ".join(" ".join(cleaned_lines).split())

        ym_k_match = re.search(r"\b([1-5][.,]\d)\s*\(\s*(\d+(?:[.,]\d+)?)\s*[кk]\s*\)", flat_text, re.IGNORECASE)
        if ym_k_match:
            rating = float(ym_k_match.group(1).replace(",", "."))
            reviews = int(float(ym_k_match.group(2).replace(",", ".")) * 1000)
            return rating, reviews

        ym_match = re.search(r"\b([1-5][.,]\d)\s*\(\s*(\d[\d\s\xa0]*)\s*\)", flat_text)
        if ym_match:
            rating = float(ym_match.group(1).replace(",", "."))
            digits = re.sub(r"[^\d]", "", ym_match.group(2))
            reviews = int(digits) if digits else 0
            return rating, reviews

        combo_match = re.search(
            r"\b([1-5][.,]\d)\s*(?:[•·]\s*)?(\d[\d\s\xa0]*)\s*(?:отзыв|оцен)",
            flat_text,
            re.IGNORECASE,
        )
        if combo_match:
            rating = float(combo_match.group(1).replace(",", "."))
            digits = re.sub(r"[^\d]", "", combo_match.group(2))
            reviews = int(digits) if digits else 0
            return rating, reviews

        rev_match = re.search(r"\b(\d[\d\s\xa0]*)\s*(?:отзыв|оцен)", flat_text, re.IGNORECASE)
        if rev_match:
            digits = re.sub(r"[^\d]", "", rev_match.group(1))
            reviews = int(digits) if digits else 0

        if reviews > 0:
            rate_match = re.search(r"(?:^|\s)([1-5][.,]\d)(?:\s|★|$)", flat_text)
            if rate_match:
                rating = float(rate_match.group(1).replace(",", "."))

        return rating, reviews

    @staticmethod
    def parse_stock_count(text: str) -> int | None:
        """Вытаскивает числовое количество остатков из строк вида 'Осталось 5 шт', '75 ед осталось', 'Нет в наличии'."""
        if re.search(r"нет в наличии|раскупили|закончился", text, re.IGNORECASE):
            return 0
        m = re.search(r"(?:остал(?:ось|ась|ись)\s*(\d[\d\s\xa0]*)\s*(?:шт|ед)|(\d[\d\s\xa0]*)\s*(?:шт|ед)\.?\s*остал)", text, re.IGNORECASE)
        if m:
            raw = m.group(1) or m.group(2)
            digits = re.sub(r"[^\d]", "", raw)
            return int(digits) if digits else None
        return None

    def extract_extra_fields(self, text: str) -> Dict:
        """Извлекает остаток (число), гарантию, возврат и продавца из текста карточки."""
        stock_count = self.parse_stock_count(text)

        warranty = "По условиям продавца"
        war_match = re.search(r"гарантия\s*[:\-]?\s*(\d+\s*(?:год|года|лет|мес\w*))", text, re.IGNORECASE)
        if war_match:
            warranty = war_match.group(1)

        return_policy = self.DEFAULT_RETURN
        ret_match = re.search(r"возврат\s*[:\-]?\s*(\d+\s*дн\w*|без возврата)", text, re.IGNORECASE)
        if ret_match:
            return_policy = ret_match.group(1)

        seller_name = ""
        for line in text.split("\n"):
            clean = line.strip()
            if clean.startswith(("ООО ", "ИП ", "АО ")) or "Магазин " in clean:
                seller_name = clean
                break

        return {
            "seller_name": seller_name,
            "seller_rating": 0.0,
            "stock_count": stock_count,
            "warranty": warranty,
            "return_policy": return_policy,
        }

    def normalize_url(self, href: str) -> str:
        if not href:
            return ""
        if href.startswith("//"):
            return "https:" + href
        if href.startswith("/") and self.BASE_URL:
            return self.BASE_URL.rstrip("/") + href
        return href

    def save_to_db(self, items: List[Dict]) -> None:
        if not items:
            return

        db = SessionLocal()
        added, updated = 0, 0
        try:
            for item in items:
                existing = (
                    db.query(ItemDB)
                    .filter(ItemDB.name == item["title"], ItemDB.shop_name == self.SHOP_NAME)
                    .first()
                )
                if existing:
                    existing.price = item["price"]
                    existing.product_url = item.get("product_url", existing.product_url)
                    existing.image_url = item.get("image_url", existing.image_url)
                    existing.rating = item.get("rating", existing.rating)
                    existing.reviews_count = item.get("reviews_count", existing.reviews_count)
                    existing.seller_name = item.get("seller_name", existing.seller_name)
                    existing.seller_rating = item.get("seller_rating", existing.seller_rating)
                    existing.stock_count = item.get("stock_count", existing.stock_count)
                    existing.warranty = item.get("warranty", existing.warranty)
                    existing.return_policy = item.get("return_policy", existing.return_policy)
                    updated += 1
                else:
                    db.add(
                        ItemDB(
                            name=item["title"],
                            shop_name=self.SHOP_NAME,
                            price=item["price"],
                            product_url=item.get("product_url", ""),
                            image_url=item.get("image_url", ""),
                            rating=item.get("rating", 0.0),
                            reviews_count=item.get("reviews_count", 0),
                            seller_name=item.get("seller_name", ""),
                            seller_rating=item.get("seller_rating", 0.0),
                            stock_count=item.get("stock_count"),
                            warranty=item.get("warranty", ""),
                            return_policy=item.get("return_policy", self.DEFAULT_RETURN),
                        )
                    )
                    added += 1
            db.commit()
            print(f"[{self.SHOP_NAME}] БД обновлена: +{added} новых, ~{updated} обновлено.")
        except Exception as e:
            db.rollback()
            print(f"[{self.SHOP_NAME}] Ошибка записи в БД: {e}")
        finally:
            db.close()

    def extract_cards(self, page: Page, card_selector: str, limit: int, take_last_price: bool = False) -> List[Dict]:
        results = []
        seen = set()
        cards = page.query_selector_all(card_selector)

        for card in cards:
            if len(results) >= limit:
                break

            text = card.inner_text()
            price = self.clean_price(text, take_last=take_last_price)
            if price <= 0:
                continue

            link_el = card.query_selector("a[href]")
            raw_href = link_el.get_attribute("href") if link_el else ""
            product_url = self.normalize_url(raw_href.split("?")[0])

            img_el = card.query_selector("img")
            raw_img = ""
            if img_el:
                raw_img = img_el.get_attribute("src") or img_el.get_attribute("data-src") or ""
            image_url = self.normalize_url(raw_img)

            rating, reviews_count = self.extract_rating_and_reviews(text)
            extra = self.extract_extra_fields(text)

            lines = [
                line.strip()
                for line in text.split("\n")
                if len(line.strip()) > 12
                and "₽" not in line
                and "%" not in line
                and "отзыв" not in line.lower()
                and "корзин" not in line.lower()
                and "купить" not in line.lower()
            ]
            title = max(lines, key=len) if lines else ""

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

        return results
