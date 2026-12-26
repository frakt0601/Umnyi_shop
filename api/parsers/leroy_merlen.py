import sys
import os
import re
import urllib.parse

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright.sync_api import sync_playwright
from database import SessionLocal, ItemDB


def save_to_postgres(items: list):
    """Сохраняет новые товары или обновляет цену существующих (без дубликатов)"""
    db = SessionLocal()
    added_count = 0
    updated_count = 0
    try:
        for item in items:
            existing_item = db.query(ItemDB).filter(
                ItemDB.name == item["title"],
                ItemDB.shop_name == "Лемана ПРО"
            ).first()

            if existing_item:
                existing_item.price = item["price"]
                updated_count += 1
            else:
                db_item = ItemDB(
                    name=item["title"],
                    shop_name="Лемана ПРО",
                    price=item["price"]
                )
                db.add(db_item)
                added_count += 1

        db.commit()
        print(f"[Лемана ПРО] БД обновлена. Добавлено: {added_count}, обновлено: {updated_count}.")
    except Exception as e:
        db.rollback()
        print("[Лемана ПРО] Ошибка при записи в PostgreSQL:", e)
    finally:
        db.close()


def parse_lemanapro(query: str, limit: int = 10) -> list:
    """Парсит товары с Лемана ПРО через прямой переход на страницу поиска"""
    results = []
    encoded_query = urllib.parse.quote(query)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=False,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        try:
            search_url = "https://" + "lemanapro" + "." + "\u0072\u0075" + f"/search/?q={encoded_query}"
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)

            page.wait_for_timeout(5000)
            page.mouse.wheel(0, 1200)
            page.wait_for_timeout(2000)

            product_links = page.query_selector_all("a[href*='/product/']")
            print(f"[Лемана ПРО] Найдено ссылок на товары: {len(product_links)}")

            seen_titles = set()
            for link in product_links:
                if len(results) >= limit:
                    break

                card = link.evaluate_handle(
                    """el => el.closest('div[class*="product-card"]') 
                       || el.closest('article') 
                       || el.parentElement.parentElement.parentElement"""
                )
                if not card:
                    continue

                card_text = card.inner_text()
                
                price_matches = re.findall(r"(\d[\d\s\xa0]*)\s*₽", card_text)
                if not price_matches:
                    continue

                raw_price = re.sub(r"[^\d]", "", price_matches[-1])
                price = float(raw_price) if raw_price else 0.0

                lines = [
                    line.strip() for line in card_text.split("\n")
                    if len(line.strip()) > 12
                    and "₽" not in line
                    and "%" not in line
                    and not line.strip().startswith("Арт.")
                    and "отзыв" not in line.lower()
                    and "корзин" not in line.lower()
                ]
                title = max(lines, key=len) if lines else ""

                if price > 0 and title and title not in seen_titles:
                    seen_titles.add(title)
                    results.append({
                        "title": title,
                        "shop": "Лемана ПРО",
                        "price": price
                    })

        except Exception as e:
            print(f"[Лемана ПРО] Ошибка при загрузке страницы: {e}")
        finally:
            # Закрываем созданный контекст.
            try:
                context.close()
            except Exception:
                pass

    if results:
        save_to_postgres(results)
    else:
        print("[Лемана ПРО] Не удалось извлечь товары.")

    return results


if __name__ == "__main__":
    test_query = "шуруповерт"
    print(f"Ищем в Лемана ПРО по прямой ссылке: {test_query}...")
    items = parse_lemanapro(test_query, limit=5)

    for item in items:
        print(f"- {item['title']} | Цена: {item['price']} ₽")
