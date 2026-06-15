import csv
import asyncio
import aiohttp
import aiomysql
import re
import io
from db import DB_CONFIG 
import os
from dotenv import load_dotenv
load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
# Базовый ID твоей таблицы
SPREADSHEET_ID = "1AWKk6rZ4vOfA3yUv9Qh5IDuNIh33cSunjVKotrOU1B4"

# --- ФУНКЦИЯ ДЛЯ СКАЧИВАНИЯ И СИНХРОНИЗАЦИИ ОДНОЙ ВКЛАДКИ ---
async def sync_tab(session, gid, category_name, connection):
    csv_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/export?format=csv&gid={gid}"
    
    async with session.get(csv_url) as response:
        if response.status != 200:
            print(f"❌ Ошибка скачивания вкладки '{category_name}'! Код: {response.status}")
            return
        content = await response.text(encoding='utf-8')
    
    reader = csv.reader(io.StringIO(content))
    rows = list(reader)
    
    current_brand = ""
    current_price = 0
    
    async with connection.cursor() as cursor:
        for row in rows:
            if not row or len(row) < 2:
                continue

            # Безопасное извлечение колонок с запасом под широкие таблицы
            val0 = row[0].strip() if len(row) > 0 else ""
            val1 = row[1].strip() if len(row) > 1 else ""
            val2 = row[2].strip() if len(row) > 2 else ""
            val3 = row[3].strip() if len(row) > 3 else ""
            val4 = row[4].strip() if len(row) > 4 else ""

            brand_col = ""
            price_col = ""
            flavor_col = ""
            strength_col = ""
            status_col = ""

            # 🔀 АДАПТИРУЕМ ИНДЕКСЫ КОЛОНОК ПОД РАЗНЫЕ ТАБЛИЦЫ (на основе твоих скриншотов)
            if category_name == "Pod-системы":
                # 1. Проверяем темную строку-разделитель бренда/модели
                if (val0 or val1 or val2) and not val3 and not val4:
                    brand_text = val0 if val0 else (val1 if val1 else val2)
                    if "фото" not in brand_text.lower() and "цена" not in brand_text.lower() and "цвета" not in brand_text.lower():
                        current_brand = " ".join(brand_text.split())
                    continue
                
                # 2. Валидация строк с цветами подсистем (Колонка E / val4)
                if not val4 or "цвета" in val4.lower() or "фото" in val0.lower():
                    continue
                
                flavor_col = val4   # Колонка E (индекс 4) -> Название цвета
                status_col = val3   # Колонка D (индекс 3) -> Статус наличия
                price_col = val2    # Колонка C (индекс 2) -> Цена (использует вертикальный Forward Fill)

            elif category_name == "Одноразки":
                if len(row) < 5 or not row[4].strip():
                    continue
                if "вкус" in row[4].lower() or "фото" in row[0].lower():
                    continue
                
                flavor_col = row[4].strip()
                status_col = row[3].strip()
                brand_col = row[1].strip()
                price_col = row[2].strip()
                
            else:
                # Для Жидкостей и Снюса (Колонки A, B, C, D, E, F)
                if len(row) < 6 or not row[5].strip():
                    continue
                if "вкус" in row[5].lower() or "фото" in row[0].lower():
                    continue
                    
                flavor_col = row[5].strip()    # Колонка F
                strength_col = row[4].strip()  # Колонка E
                status_col = row[3].strip()    # Колонка D
                brand_col = row[1].strip()     # Колонка B
                price_col = row[2].strip()     # Колонка C

            # 🧼 ОЧИСТКА И НАСТРОЙКА БРЕНДА (Убираем кучи скрытых пробелов и табов)
            if brand_col:
                cleaned_brand = " ".join(brand_col.split())
                # Специально для Снюса: убираем дубликат "200mg"/"150mg" из названия самого бренда
                if category_name == "Снюс":
                    cleaned_brand = re.sub(r'\s*\d+\s*mg', '', cleaned_brand, flags=re.IGNORECASE)
                current_brand = cleaned_brand.strip()
                
            # Логика Forward Fill для цены
            if price_col:
                try:
                    digits = "".join(re.findall(r'\d+', price_col))
                    if digits:
                        current_price = int(digits)
                except ValueError:
                    pass

            # Настройка вывода названия и крепости товара
            if strength_col:
                if category_name == "Снюс":
                    product_name = f"{flavor_col} {strength_col}" # Без скобок
                else:
                    product_name = f"{flavor_col} ({strength_col})"
            else:
                product_name = flavor_col

            # Финальная точечная очистка названия товара от дубликатов пробелов
            product_name = " ".join(product_name.split())

            # Проверка статуса наличия
            stock_count = 10 if status_col == "Есть в наличии" else 0

            if not current_brand:
                continue

            # Запись данных в MySQL
            sql = """
                INSERT INTO products (category, brand, name, price, stock)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE price = VALUES(price), stock = VALUES(stock);
            """
            await cursor.execute(sql, (category_name, current_brand, product_name, current_price, stock_count))
        
        await connection.commit()
    print(f"✅ Категория '{category_name}' успешно обновлена!")


# --- ГЛАВНАЯ ФУНКЦИЯ УПРАВЛЕНИЯ ---
# --- ГЛАВНАЯ ФУНКЦИЯ УПРАВЛЕНИЯ ---
async def sync_google_sheets():
    print("⏳ Подключение к базе данных и запуск синхронизации...")
    connection = await aiomysql.connect(**DB_CONFIG)
    
    # 🔥 АВТО-ОЧИСТКА: Стираем старое перед заливкой нового, чтобы данные не дублировались
    async with connection.cursor() as cursor:
        await cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
        await cursor.execute("DELETE FROM products;")
        await cursor.execute("ALTER TABLE products AUTO_INCREMENT = 1;")
        await cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
        await connection.commit()
    print("🧹 Старая база очищена. Начинаем импорт свежих данных...")
    
    tabs_to_sync = {
        "Жидкости": "795184536",
        "Снюс": "811202956",
        "Одноразки": "1902492707",
        "Pod-системы": "487501895"
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            for category_name, gid in tabs_to_sync.items():
                await sync_tab(session, gid, category_name, connection)
                
    except Exception as e:
        print(f"❌ Произошла ошибка: {e}")
    finally:
        connection.close()
        print("🔌 Подключение к БД закрыто.")
        
if __name__ == "__main__":
    asyncio.run(sync_google_sheets())