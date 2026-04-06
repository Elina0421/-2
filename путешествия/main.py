import logging
import asyncio
import requests
from datetime import datetime
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from base import SQL

# Импортируем fast-hotels
from fast_hotels.hotels_impl import HotelData, Guests
from fast_hotels import get_hotels

# ===== НАСТРОЙКИ =====
TOKEN = "8768017671:AAGoRXpBgFir1wP177qPzBVvtVmcxa-Utm8"
TRAVELPAYOUTS_TOKEN = "4e7197b9501327a4a08e0d4469461e83"

db = SQL('db.db')
bot = Bot(token=TOKEN)
dp = Dispatcher()

logging.basicConfig(level=logging.INFO)

# Словарь городов IATA для билетов
CITIES = {
    "москва": "MOW", "санкт-петербург": "LED", "сочи": "AER",
    "казань": "KZN", "екатеринбург": "SVX", "новосибирск": "OVB",
    "стамбул": "IST", "анкара": "ESB", "анталья": "AYT",
    "лондон": "LON", "париж": "PAR", "берлин": "BER"
}

# Главное меню
main_keyboard = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="✈️ Поиск билетов", callback_data="search_tickets")],
    [InlineKeyboardButton(text="🏨 Поиск отелей", callback_data="search_hotels")],
    [InlineKeyboardButton(text="📋 История запросов", callback_data="history")],
    [InlineKeyboardButton(text="📊 Мои данные", callback_data="all")]
])


# ===== ФУНКЦИИ ПОИСКА БИЛЕТОВ =====

def get_city_code(city_name):
    city_lower = city_name.lower().strip()
    return CITIES.get(city_lower, city_name.upper())


def get_airline_name(code):
    airlines = {"SU": "Аэрофлот", "TK": "Turkish Airlines"}
    return airlines.get(code, code)


def search_flights(origin, destination, depart_date, budget=None):
    url = "https://api.travelpayouts.com/v1/prices/cheap"
    params = {"origin": origin, "destination": destination, "depart_date": depart_date, "currency": "rub"}
    headers = {"X-Access-Token": TRAVELPAYOUTS_TOKEN}

    try:
        response = requests.get(url, headers=headers, params=params, timeout=15)
        if response.status_code == 200:
            data = response.json()
            if data.get('success') and data.get('data'):
                flights = []
                for dest, dest_data in data['data'].items():
                    for flight_key, flight_data in dest_data.items():
                        price = flight_data.get('price')
                        if budget and price > budget:
                            continue
                        flights.append({
                            'airline': flight_data.get('airline'),
                            'price': price,
                            'departure_at': flight_data.get('departure_at')
                        })
                flights.sort(key=lambda x: x['price'])
                return flights
        return []
    except Exception as e:
        print(f"Ошибка поиска билетов: {e}")
        return []


def format_flights(flights, limit=5):
    if not flights:
        return "❌ Билеты не найдены."

    result = f"✈️ *Найдено билетов: {len(flights)}*\n\n"
    for i, flight in enumerate(flights[:limit], 1):
        result += f"🎫 *Вариант {i}*\n"
        result += f"💰 Цена: {flight['price']:,} RUB\n"
        result += f"🛫 Авиакомпания: {get_airline_name(flight['airline'])}\n"
        if flight.get('departure_at'):
            result += f"📅 Вылет: {flight['departure_at'].replace('T', ' ')}\n"
        result += "\n" + "─" * 30 + "\n"
    return result


# ===== ФУНКЦИИ ПОИСКА ОТЕЛЕЙ (fast-hotels) =====

async def search_google_hotels(city, check_in, check_out, adults=2, limit=10):
    """
    Поиск отелей через Google Hotels (библиотека fast-hotels)
    НЕ ТРЕБУЕТ API КЛЮЧА!
    """
    try:
        # Создаем запрос
        hotel_data = [
            HotelData(
                checkin_date=check_in,  # "2024-12-01"
                checkout_date=check_out,  # "2024-12-07"
                location=city,  # Название города или код IATA ("IST")
                room_type="standard",
                amenities=["wifi", "breakfast"]
            )
        ]

        guests = Guests(adults=adults, children=0, infants=0)

        # Запускаем поиск (может быть долгим, используем to_thread)
        result = await asyncio.to_thread(
            get_hotels,
            hotel_data=hotel_data,
            guests=guests,
            room_type="standard",
            limit=limit,
            sort_by="rating"
        )

        # Форматируем результат
        hotels = []
        for hotel in result.hotels:
            hotels.append({
                'name': hotel.name,
                'price': hotel.price,
                'currency': 'USD',
                'rating': hotel.rating,
                'amenities': hotel.amenities,
                'url': hotel.url
            })

        return hotels

    except Exception as e:
        print(f"Ошибка поиска отелей: {e}")
        return []


def format_hotels(hotels, limit=5):
    """Форматирует результаты поиска отелей"""
    if not hotels:
        return "❌ Отели не найдены.\n\nПопробуйте изменить даты или город."

    result = f"🏨 *Найдено отелей: {len(hotels)}*\n\n"

    for i, hotel in enumerate(hotels[:limit], 1):
        result += f"🏨 *{i}. {hotel['name']}*\n"
        result += f"💰 Цена: ${hotel['price']} USD\n"
        if hotel.get('rating'):
            result += f"⭐ Рейтинг: {hotel['rating']}\n"
        if hotel.get('amenities'):
            amenities_str = ", ".join(hotel['amenities'][:3])
            result += f"🛎️ Удобства: {amenities_str}\n"
        result += "\n" + "─" * 30 + "\n"

    return result


# ===== ОБРАБОТЧИКИ =====

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    id = message.from_user.id
    if not db.user_exist(id):
        db.add_user(id)

    welcome_text = """
✈️ *Добро пожаловать в TravelBot!*

Я помогу найти:
• ✈️ Авиабилеты по самым низким ценам
• 🏨 Отели через Google Hotels

Нажмите на кнопку ниже, чтобы начать!
    """

    await message.answer(welcome_text, parse_mode='Markdown', reply_markup=main_keyboard)


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    help_text = """
📚 *Как пользоваться ботом:*

*Поиск билетов:*
1. Нажмите "Поиск билетов"
2. Введите: откуда, куда, бюджет, дату

*Поиск отелей:*
1. Нажмите "Поиск отелей"
2. Введите: город, даты заезда/выезда

*Доступные города:*
Москва, Санкт-Петербург, Сочи, Стамбул, Анталья, Лондон, Париж

*Форматы даты:* ГГГГ-ММ-ДД (например: 2024-12-15)
    """
    await message.answer(help_text, parse_mode='Markdown')


@dp.message()
async def handle_message(message: types.Message):
    id = message.from_user.id
    text = message.text.strip()

    if not db.user_exist(id):
        db.add_user(id)

    status = db.get_field("users", id, "status")
    search_type = db.get_field("users", id, "search_type")

    # ===== ПОИСК БИЛЕТОВ =====
    if search_type == "flights":
        if status == 1:  # Откуда
            db.update_field("users", id, "where_fly_from", text)
            db.update_field("users", id, "status", 2)
            await message.answer("📍 *Куда летим?*", parse_mode='Markdown')

        elif status == 2:  # Куда
            db.update_field("users", id, "where_to_fly", text)
            db.update_field("users", id, "status", 3)
            await message.answer("💰 *Бюджет на билеты?* (например: 30000)", parse_mode='Markdown')

        elif status == 3:  # Бюджет
            try:
                budget = int(text.replace(' ', ''))
                db.update_field("users", id, "budget", budget)
            except:
                db.update_field("users", id, "budget", text)
            db.update_field("users", id, "status", 4)
            await message.answer("📅 *Дата вылета?* (ГГГГ-ММ-ДД)", parse_mode='Markdown')

        elif status == 4:  # Дата
            db.update_field("users", id, "departure_date", text)
            db.update_field("users", id, "status", 0)
            db.update_field("users", id, "search_type", None)

            where_from = db.get_field("users", id, "where_fly_from")
            where_to = db.get_field("users", id, "where_to_fly")
            budget = db.get_field("users", id, "budget")
            date = db.get_field("users", id, "departure_date")

            searching_msg = await message.answer(f"🔍 Ищу билеты {where_from} → {where_to}...\n⏳ Подождите")

            origin_code = get_city_code(where_from)
            dest_code = get_city_code(where_to)
            api_date = date[:7] if len(date) > 7 else date

            try:
                budget_int = int(budget) if budget and str(budget).isdigit() else None
            except:
                budget_int = None

            flights = search_flights(origin_code, dest_code, api_date, budget_int)
            result = format_flights(flights)

            await searching_msg.delete()
            await message.answer(result, parse_mode='Markdown', disable_web_page_preview=True)
            await message.answer("✅ *Поиск завершен!*", parse_mode='Markdown', reply_markup=main_keyboard)

    # ===== ПОИСК ОТЕЛЕЙ (fast-hotels) =====
    elif search_type == "hotels":
        if status == 10:  # Город
            db.update_field("users", id, "hotel_city", text)
            db.update_field("users", id, "status", 11)
            await message.answer("📅 *Дата заезда?* (ГГГГ-ММ-ДД, например: 2024-12-01)", parse_mode='Markdown')

        elif status == 11:  # Дата заезда
            db.update_field("users", id, "hotel_check_in", text)
            db.update_field("users", id, "status", 12)
            await message.answer("📅 *Дата выезда?* (ГГГГ-ММ-ДД, например: 2024-12-07)", parse_mode='Markdown')

        elif status == 12:  # Дата выезда
            db.update_field("users", id, "hotel_check_out", text)
            db.update_field("users", id, "status", 13)
            await message.answer("👥 *Количество гостей?* (например: 2)", parse_mode='Markdown')

        elif status == 13:  # Количество гостей
            try:
                guests = int(text)
            except:
                guests = 2

            city = db.get_field("users", id, "hotel_city")
            check_in = db.get_field("users", id, "hotel_check_in")
            check_out = db.get_field("users", id, "hotel_check_out")

            db.update_field("users", id, "status", 0)
            db.update_field("users", id, "search_type", None)

            searching_msg = await message.answer(
                f"🔍 Ищу отели в *{city}* с {check_in} по {check_out}...\n⏳ Пожалуйста, подождите (до 30 секунд)",
                parse_mode='Markdown'
            )

            # Ищем отели через fast-hotels
            hotels = await search_google_hotels(city, check_in, check_out, guests, limit=10)
            result = format_hotels(hotels)

            await searching_msg.delete()
            await message.answer(result, parse_mode='Markdown')
            await message.answer("✅ *Поиск завершен!*", parse_mode='Markdown', reply_markup=main_keyboard)


# ===== INLINE КНОПКИ =====

@dp.callback_query()
async def handle_callback(call: types.CallbackQuery):
    id = call.from_user.id

    if not db.user_exist(id):
        db.add_user(id)

    if call.data == "search_tickets":
        db.update_field("users", id, "search_type", "flights")
        db.update_field("users", id, "status", 1)
        await call.message.answer("✈️ *Откуда летим?* (город или код IATA)", parse_mode='Markdown')
        await call.answer("Начинаем поиск билетов!")

    elif call.data == "search_hotels":
        db.update_field("users", id, "search_type", "hotels")
        db.update_field("users", id, "status", 10)
        await call.message.answer("🏨 *В каком городе ищем отель?*", parse_mode='Markdown')
        await call.answer("Начинаем поиск отелей!")

    elif call.data == "history":
        await call.message.answer("📋 *История запросов*\n\nФункция в разработке!", parse_mode='Markdown')
        await call.answer()

    elif call.data == "all":
        where_from = db.get_field("users", id, "where_fly_from")
        where_to = db.get_field("users", id, "where_to_fly")
        budget = db.get_field("users", id, "budget")
        hotel_city = db.get_field("users", id, "hotel_city")

        info = f"📊 *Ваши данные:*\n\n"
        info += f"✈️ *Авиабилеты:*\n"
        info += f"  🛫 Откуда: {where_from or 'Не указано'}\n"
        info += f"  🛬 Куда: {where_to or 'Не указано'}\n"
        info += f"  💰 Бюджет: {budget or 'Не указан'} RUB\n\n"
        info += f"🏨 *Отели:*\n"
        info += f"  🏙️ Город: {hotel_city or 'Не указан'}\n"

        await call.message.answer(info, parse_mode='Markdown')
        await call.answer()

    await bot.answer_callback_query(call.id)


# ===== ЗАПУСК =====

async def main():
    print("=" * 50)
    print("🚀 TRAVEL BOT ЗАПУЩЕН!")
    print("=" * 50)
    print("📱 Бот ищет:")
    print("   ✈️ Авиабилеты (Travelpayouts API)")
    print("   🏨 Отели (Google Hotels / fast-hotels)")
    print("=" * 50)
    print("💡 Команды: /start, /help")
    print("=" * 50)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())