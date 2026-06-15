import asyncio
import logging
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart, Command
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder 
from aiogram.types import Message
from sync import sync_google_sheets
from db import (
    get_categories, 
    get_brands_by_category, 
    get_products_by_brand, 
    add_to_cart, get_cart, 
    checkout_cart, 
    get_user_orders, 
    clear_cart_in_db, 
    update_order_status,
    clear_products_in_db,
    clear_orders_in_db,
    get_order_items,
    get_all_orders,      
    get_active_orders
)
import os
from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
ADMIN_USERNAME = "@c0ba9"

bot = Bot(token=TOKEN)
dp = Dispatcher()

def main_menu_keyboard(user_id: int):
    builder = ReplyKeyboardBuilder()
    builder.add(types.KeyboardButton(text="📦 Каталог товаров"))
    builder.add(types.KeyboardButton(text="🛒 Корзина"))
    builder.add(types.KeyboardButton(text="📝 Мои заявки"))
    
    if user_id == ADMIN_ID:
        builder.add(types.KeyboardButton(text="👨‍💻 Admin-панель"))
        builder.adjust(2, 1, 1)
    else:
        builder.adjust(2, 1)
        
    return builder.as_markup(resize_keyboard=True)

@dp.message(CommandStart())
async def command_start_handler(message: types.Message):
    await message.answer(
        f"Привет, {message.from_user.full_name}! Добро пожаловать в The Smoke House!\n"
        f"Используй меню ниже для навигации 👇",
        reply_markup=main_menu_keyboard(message.from_user.id)
    )

@dp.message(lambda message: message.text in ["👨‍💻 Admin-панель", "👨‍💻 Админ-панель"])
async def admin_panel_message_handler(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    builder = InlineKeyboardBuilder()
    builder.add(types.InlineKeyboardButton(text="⏳ Активные заказы", callback_data="admin_panel:view_active"))
    builder.add(types.InlineKeyboardButton(text="📋 Все заказы", callback_data="admin_panel:view_all"))
    builder.add(types.InlineKeyboardButton(text="🔄 Синхронизировать с Sheets", callback_data="admin_panel:sync"))
    builder.add(types.InlineKeyboardButton(text="🗑 Очистить базу товаров", callback_data="admin_panel:clear_db"))
    builder.add(types.InlineKeyboardButton(text="📊 Сбросить тестовые заказы", callback_data="admin_panel:clear_orders"))
    builder.adjust(2, 1, 1, 1)

    await message.answer(
        "🛠 <b>ПАНЕЛЬ УПРАВЛЕНИЯ АДМИНИСТРАТОРА</b>\n\n"
        "Выбери нужное действие на кнопках ниже:", 
        parse_mode="HTML", 
        reply_markup=builder.as_markup()
    )

@dp.callback_query(lambda call: call.data.startswith("admin_panel:"))
async def admin_panel_callback_handler(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        await call.answer("У вас нет прав!", show_alert=True)
        return
    await call.answer()
    action = call.data.split(":")[1]

    if action == "view_active":
        orders = await get_active_orders()
        if not orders:
            await call.message.answer("⏳ <b>Активных заказов нет.</b> Все заявки обработаны!")
            return
        response_text = "⏳ <b>АКТИВНЫЕ ЗАКАЗЫ (СТАТУС: НОВЫЙ):</b>\n\n"
        for order in orders:
            date_str = order['created_at'].strftime("%d.%m.%Y %H:%M")
            response_text += (
                f"📦 <b>Заказ №{order['id']}</b> от {date_str}\n"
                f"👤 ID Покупателя: <code>{order['user_id']}</code>\n"
                f"💰 Сумма: {order['total_price']} руб.\n"
                f"------------\n"
            )
        await call.message.answer(response_text, parse_mode="HTML")

    elif action == "view_all":
        orders = await get_all_orders()
        if not orders:
            await call.message.answer("📋 <b>В базе данных еще нет ни одного заказа.</b>")
            return
        response_text = "📋 <B>ИСТОРИЯ ВСЕХ ЗАКАЗОВ:</B>\n\n"
        for order in orders:
            date_str = order['created_at'].strftime("%d.%m.%Y %H:%M")
            status_emoji = "⏳" if order['status'] == "Новый" else "✅" if order['status'] == "Завершен" else "❌"
            response_text += (
                f"📦 <b>Заказ №{order['id']}</b> ({status_emoji} {order['status']})\n"
                f"📅 Дата: {date_str}\n"
                f"👤 ID Покупателя: <code>{order['user_id']}</code>\n"
                f"💰 Сумма: {order['total_price']} руб.\n"
                f"------------\n"
            )
        await call.message.answer(response_text, parse_mode="HTML")

    elif action == "sync":
        try:
            await call.message.edit_text("⏳ Запускаю синхронизацию товаров с Google Таблицей...")
            await sync_google_sheets()
            await call.message.edit_text("✅ Ассортимент успешно обновлен и готов к работе!")
        except Exception as e:
            if "message is not modified" not in str(e):
                await call.message.answer(f"❌ Ошибка при синхронизации:\n<code>{e}</code>", parse_mode="HTML")

    elif action == "clear_db":
        try:
            await call.message.edit_text("⏳ Запускаю очистку таблицы товаров...")
            await clear_products_in_db()
            await call.message.edit_text("🗑 Table товаров успешно очищена!")
        except Exception as e:
            if "message is not modified" not in str(e):
                await call.message.answer(f"❌ Ошибка при очистке БД:\n<code>{e}</code>", parse_mode="HTML")

    elif action == "clear_orders":
        try:
            await call.message.edit_text("⏳ Удаляю все проверочные заявки...")
            await clear_orders_in_db()
            await call.message.edit_text("🗑 Все старые проверочные заказы успешно удалены!")
        except Exception as e:
            if "message is not modified" not in str(e):
                await call.message.answer(f"❌ Ошибка при удалении заявок:\n<code>{e}</code>", parse_mode="HTML")

# --- 1 ШАГ: Каталог ---
@dp.message(lambda message: message.text == "📦 Каталог товаров")
async def show_categories_handler(message: types.Message):
    categories = await get_categories()
    if not categories:
        await message.answer("В базе данных пока нет категорий.")
        return
    builder = InlineKeyboardBuilder()
    for cat in categories:
        name = cat['category']
        builder.add(types.InlineKeyboardButton(text=name, callback_data=f"cat:{name}"))
    builder.adjust(2)
    await message.answer("Выберите интересующую категорию:", reply_markup=builder.as_markup())

# --- Назад к категориям ---
@dp.callback_query(lambda call: call.data == "back_to_categories")
async def back_to_categories_handler(call: types.CallbackQuery):
    await call.answer()
    categories = await get_categories()
    if not categories: return
    builder = InlineKeyboardBuilder()
    for cat in categories:
        name = cat['category']
        builder.add(types.InlineKeyboardButton(text=name, callback_data=f"cat:{name}"))
    builder.adjust(2)
    try:
        await call.message.edit_text("Выберите интересующую категорию:", reply_markup=builder.as_markup())
    except Exception: pass

# --- 2 ШАГ: Выбор КАТЕГОРИИ -> БРЕНДЫ ---
@dp.callback_query(lambda call: call.data.startswith("cat:"))
async def show_brands_handler(call: types.CallbackQuery):
    await call.answer()
    category_name = call.data.split(":")[1]
    brands = await get_brands_by_category(category_name)
    
    builder = InlineKeyboardBuilder()
    for b in brands:
        brand_name = b['brand']
        # 🔥 Кнопка снова легкая и безопасная (без перегрузки байтами)
        builder.add(types.InlineKeyboardButton(text=brand_name, callback_data=f"brand:{brand_name}"))
    
    builder.adjust(2)
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад к категориям", callback_data="back_to_categories"))
    try:
        await call.message.edit_text(f"Категория: {category_name}\nВыберите бренд:", reply_markup=builder.as_markup())
    except Exception: pass

# --- 3 ШАГ: Выбор БРЕНДА -> СПИСОК ТОВАРОВ ---
@dp.callback_query(lambda call: call.data.startswith("brand:"))
async def show_products_handler(call: types.CallbackQuery):
    await call.answer()
    brand_name = call.data.split(":")[1]
    
    # Подгружаем товары (теперь внутри каждого товара лежит его категория!)
    products = await get_products_by_brand(brand_name)
    
    response_text = f"<b>🔥 Ассортимент бренда {brand_name}:</b>\n\n"
    builder = InlineKeyboardBuilder()
    for prod in products:
        status = f"{int(prod['stock'])} шт." if prod['stock'] > 0 else "❌ Нет в наличии"
        response_text += f"🔹 <b>{prod['name']}</b>\nЦена: {prod['price']} руб. | Остаток: {status}\n\n"
        if prod['stock'] > 0:
            builder.add(types.InlineKeyboardButton(text=f"Купить {prod['name']}", callback_data=f"buy:{prod['id']}"))
            
    builder.adjust(1)
    
    # 🔥 Кнопка «Назад» безопасно берет категорию прямо из ответа базы данных!
    if products:
        category_name = products[0]['category']
        builder.row(types.InlineKeyboardButton(text="⬅️ Назад к брендам", callback_data=f"cat:{category_name}"))
    else:
        builder.row(types.InlineKeyboardButton(text="⬅️ Назад к категориям", callback_data="back_to_categories"))
        
    try:
        await call.message.edit_text(response_text, parse_mode="HTML", reply_markup=builder.as_markup())
    except Exception: pass

# --- 4 ШАГ: Купить ---
@dp.callback_query(lambda call: call.data.startswith("buy:"))
async def add_product_to_cart_handler(call: types.CallbackQuery):
    product_id = int(call.data.split(":")[1])
    user_id = call.from_user.id
    await add_to_cart(user_id, product_id)
    await call.answer("✅ Товар добавлен в корзину!")

# --- ШАГ 5: Оформить заказ ---
@dp.callback_query(lambda call: call.data == "checkout")
async def checkout_handler(call: types.CallbackQuery):
    user_id = call.from_user.id
    username_link = f"@{call.from_user.username}" if call.from_user.username else "скрыт"
    full_name = call.from_user.full_name
    
    order_result = await checkout_cart(user_id)
    if order_result is None:
        await call.answer("Ошибка: Корзина пуста!", show_alert=True)
        return
    if isinstance(order_result, str):
        await call.answer(order_result, show_alert=True)
        return
        
    order_id = order_result
    try:
        await call.message.edit_text(
            f"🎉 <b>Заказ №{order_id} успешно оформлен!</b>\n\n"
            f"Администратор {ADMIN_USERNAME} свяжется с вами в ближайшее время.",
            parse_mode="HTML"
        )
    except Exception: pass
    await call.answer()
    
    try:
        order_items = await get_order_items(order_id)
        items_text = ""
        total_price = 0
        for item in order_items:
            item_total = item['price'] * item['quantity']
            total_price += item_total
            items_text += f"▪️ <b>{item['brand']} {item['name']}</b> — {item['quantity']} шт. ({item['price']} руб.)\n"
        
        admin_message = (
            f"🚨 <b>НОВЫЙ ЗАКАЗ №{order_id}!</b>\n\n"
            f"👤 <b>Покупатель:</b> {full_name}\n"
            f"🔗 <b>Профиль:</b> {username_link}\n\n"
            f"📦 <b>Состав:</b>\n{items_text}\n"
            f"💰 <b>ИТОГО: {total_price} руб.</b>"
        )
        admin_builder = InlineKeyboardBuilder()
        admin_builder.add(types.InlineKeyboardButton(text="✅ Завершить заказ", callback_data=f"admin_order:complete:{order_id}"))
        admin_builder.add(types.InlineKeyboardButton(text="❌ Отменить заказ", callback_data=f"admin_order:cancel:{order_id}"))
        admin_builder.adjust(1)
        await bot.send_message(chat_id=ADMIN_ID, text=admin_message, parse_mode="HTML", reply_markup=admin_builder.as_markup())
    except Exception as e:
        print(f"Ошибка уведомления админа: {e}")

# --- Очистить корзину ---
@dp.callback_query(lambda call: call.data == "clear_cart")
async def clear_cart_handler(call: types.CallbackQuery):
    user_id = call.from_user.id
    await clear_cart_in_db(user_id)
    try:
        await call.message.edit_text("🗑 <b>Ваша корзина успешно очищена!</b>", parse_mode="HTML")
    except Exception: pass
    await call.answer()

# --- Просмотр корзины ---
@dp.message(lambda message: message.text == "🛒 Корзина")
async def show_cart_handler(message: types.Message):
    user_id = message.from_user.id
    cart_items = await get_cart(user_id)
    if not cart_items:
        await message.answer("Ваша корзина пока пуста. 😉")
        return
    response_text = "<b>🛒 ВАША КОРЗИНА:</b>\n\n"
    total_price = 0
    for item in cart_items:
        item_total = item['price'] * item['quantity']
        total_price += item_total
        response_text += f"🔸 <b>{item['brand']} {item['name']}</b>\nЦена: {item['price']} руб. | Кол-во: {item['quantity']} шт.\n Стоимость: {item_total} руб.\n------------\n"
    response_text += f"<b>💰 Итого к оплате: {total_price} руб.</b>"
    builder = InlineKeyboardBuilder()
    builder.add(types.InlineKeyboardButton(text="🗑 Очистить корзину", callback_data="clear_cart"))
    builder.add(types.InlineKeyboardButton(text="🚀 Оформить заказ", callback_data="checkout"))
    await message.answer(response_text, parse_mode="HTML", reply_markup=builder.as_markup())

# --- Просмотр заявок ---
@dp.message(lambda message: message.text == "📝 Мои заявки")
async def show_orders_handler(message: types.Message):
    user_id = message.from_user.id
    orders = await get_user_orders(user_id)
    if not orders:
        await message.answer("У вас пока нет оформленных заявок. 📦")
        return
    response_text = "<b>📝 ВАШИ ЗАЯВКИ:</b>\n\n"
    for order in orders:
        date_str = order['created_at'].strftime("%d.%m.%Y %H:%M")
        status_emoji = "⏳" if order['status'] == "Новый" else "✅" if order['status'] == "Завершен" else "❌"
        response_text += f"📦 <b>Заказ №{order['id']}</b> от {date_str}\nСтатус: {status_emoji} {order['status']}\nСумма: {order['total_price']} руб.\n------------\n"
    await message.answer(response_text, parse_mode="HTML")

# --- Обработка админских статусов ---
@dp.callback_query(lambda call: call.data.startswith("admin_order:"))
async def admin_order_status_handler(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    await call.answer()
    data = call.data.split(":")
    action = data[1]      
    order_id = int(data[2]) 
    new_status = "Завершен" if action == "complete" else "Отменен"
    status_emoji = "✅" if action == "complete" else "❌"
    await update_order_status(order_id, new_status)
    try:
        await call.message.edit_text(
            f"{call.message.html_text}\n\n-----------------------------------------\n🛑 <b>ЗАКАЗ ОБРАБОТАН: {status_emoji} Статус изменен на «{new_status}»</b>",
            parse_mode="HTML", reply_markup=None 
        )
    except Exception: pass

async def main():
    print("Бот успешно запущен на оптимизированной логике кнопок...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())