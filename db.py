import asyncio
import aiomysql
import os
from dotenv import load_dotenv
load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
DB_CONFIG = {
    'host': os.getenv("DB_HOST", "127.0.0.1"),
    'port': 3306,
    'user': os.getenv("DB_USER", "root"),
    'password': os.getenv("DB_PASSWORD", "my_secret_password"),
    'db': os.getenv("DB_NAME", "shop_db"),
    'auth_plugin': 'mysql_native_password' 
}
# ПРОВЕРКА ПОДКЛЮЧЕНИЯ БД!
# async def test_bd():
#     try:
#         pool = await aiomysql.create_pool(**DB_CONFIG)
#         print("[БД] Успешное подключение к MySQL через Docker!")

#         pool.close()
#         await pool.wait_closed()

#     except Exception as e:
#         print(f"[Ошибка] Не удалось подключиться к БД: {e}")

async def get_categories():
    """1. Возвращает список всех уникальных категорий из базы"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT DISTINCT category FROM products;")
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

async def get_brands_by_category(category_name: str):
    """2. Возвращает уникальные бренды, которые принадлежат конкретной категории"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT DISTINCT brand FROM products WHERE category = %s;", 
                (category_name,)
            )
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

async def get_products_by_brand(brand_name: str):
    """3. Возвращает все товары конкретного бренда + подтягивает категорию для кнопки Назад"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # 🔥 ДОБАВИЛИ category в SELECT, теперь бот будет знать категорию товара из базы!
            await cur.execute(
                "SELECT id, category, name, price, stock FROM products WHERE brand = %s;", 
                (brand_name,)
            )
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

# КОРЗИНА
async def add_to_cart(user_id: int, product_id: int):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, quantity FROM cart WHERE user_id = %s AND product_id = %s;",
                (user_id, product_id)
            )
            item = await cur.fetchone()
            if item:
                new_quantity = item[1] + 1
                await cur.execute("UPDATE cart SET quantity = %s WHERE id = %s;", (new_quantity, item[0]))
            else:
                await cur.execute("INSERT INTO cart (user_id, product_id, quantity) VALUES (%s, %s, 1);", (user_id, product_id))
            await conn.commit()
    pool.close()
    await pool.wait_closed()

async def get_cart(user_id: int):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            query = """
                SELECT c.id AS cart_id, p.brand, p.name, p.price, c.quantity 
                FROM cart c
                INNER JOIN products p ON c.product_id = p.id
                WHERE c.user_id = %s;
            """
            await cur.execute(query, (user_id,))
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

async def clear_cart_in_db(user_id: int):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM cart WHERE user_id = %s;", (user_id,))
            await conn.commit()
    pool.close()
    await pool.wait_closed()

# ЗАКАЗЫ
async def checkout_cart(user_id: int):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            query_cart = """
                SELECT c.product_id, c.quantity, p.price, p.stock, p.brand, p.name
                FROM cart c
                INNER JOIN products p ON c.product_id = p.id
                WHERE c.user_id = %s;
            """
            await cur.execute(query_cart, (user_id,))
            cart_items = await cur.fetchall()
            if not cart_items:
                pool.close()
                await pool.wait_closed()
                return None
                
            total_price = sum(item[1] * item[2] for item in cart_items)
            await cur.execute("INSERT INTO orders (user_id, total_price) VALUES (%s, %s);", (user_id, total_price))
            order_id = cur.lastrowid
            
            for item in cart_items:
                product_id, quantity, price, stock, brand, name = item
                if stock < quantity:
                    pool.close()
                    await pool.wait_closed()
                    return f"Ошибка: товара {brand} {name} недостаточно на складе (осталось {stock} шт.)"
                
                await cur.execute(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) VALUES (%s, %s, %s, %s);",
                    (order_id, product_id, quantity, price)
                )
                await cur.execute("UPDATE products SET stock = stock - %s WHERE id = %s;", (quantity, product_id))
                
            await cur.execute("DELETE FROM cart WHERE user_id = %s;", (user_id,))
            await conn.commit()
    pool.close()
    await pool.wait_closed()
    return order_id

async def get_user_orders(user_id: int):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT id, total_price, status, created_at FROM orders WHERE user_id = %s ORDER BY id DESC;",
                (user_id,)
            )
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

async def update_order_status(order_id: int, new_status: str):
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("UPDATE orders SET status = %s WHERE id = %s;", (new_status, order_id))
            await conn.commit()
    pool.close()
    await pool.wait_closed()

# 🔥 ФУНКЦИИ ДЛЯ РАБОТЫ АДМИН-ПАНЕЛИ (были утеряны)
# АДМИНСКИЕ ФУНКЦИИ ВЫГРУЗКИ ЗАКАЗОВ
async def get_all_orders():
    """Выгружает абсолютно все заказы из базы данных для админа"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT id, user_id, total_price, status, created_at FROM orders ORDER BY id DESC;")
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

async def get_active_orders():
    """Выгружает только новые/активные заказы для админа"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT id, user_id, total_price, status, created_at FROM orders WHERE status = 'Новый' ORDER BY id DESC;")
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result
async def clear_products_in_db():
    """Очищает таблицу товаров для синхронизации"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            await cur.execute("TRUNCATE TABLE products;")
            await cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
            await conn.commit()
    pool.close()
    await pool.wait_closed()

async def clear_orders_in_db():
    """Удаляет тестовые заказы"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            await cur.execute("TRUNCATE TABLE order_items;")
            await cur.execute("TRUNCATE TABLE orders;")
            await cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
            await conn.commit()
    pool.close()
    await pool.wait_closed()

async def get_order_items(order_id: int):
    """Возвращает состав конкретного заказа для уведомления админа"""
    pool = await aiomysql.create_pool(**DB_CONFIG)
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            query = """
                SELECT oi.quantity, oi.price, p.brand, p.name 
                FROM order_items oi
                INNER JOIN products p ON oi.product_id = p.id
                WHERE oi.order_id = %s;
            """
            await cur.execute(query, (order_id,))
            result = await cur.fetchall()
    pool.close()
    await pool.wait_closed()
    return result

# # Тестовый запуск для проверки функций
# async def main():
#     print("[БД] Тестирую получение категорий...")
#     cats = await get_categories()
#     print("Категории в базе:", cats)
    
#     print("\n[БД] Тестирую бренды для категории 'Жижа'...")
#     brands = await get_brands_by_category("Жижа")
#     print("Бренды жиж:", brands)

# Тестовый запуск для проверки функций
async def main():
    print("[БД] Запуск очистки проверочных заявок...")
    await clear_orders_in_db()
    print("[БД] Готово! База заказов девственно чиста.")

if __name__ == "__main__":
    asyncio.run(main())
