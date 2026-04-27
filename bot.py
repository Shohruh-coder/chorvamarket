import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from keep_alive import keep_alive

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv

# ------------------ CONFIG ------------------
load_dotenv()
keep_alive()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
CHANNEL_ID = os.getenv("CHANNEL_ID")

DB_PATH = "chorva.db"
CARD_NUMBER = "9860 0101 1801 2912"
CARD_HOLDER = "Jomboyev O'rolboy"
FREE_TARIFF = "Bepul - 1 kun"

logging.basicConfig(level=logging.INFO)

AUTHORIZED_ADMIN_USERS: set[int] = set()

IDX_ID = 0
IDX_USER_ID = 1
IDX_FULL_NAME = 2
IDX_USERNAME = 3
IDX_ANIMAL_TYPE = 4
IDX_PRICE = 5
IDX_WEIGHT = 6
IDX_AGE = 7
IDX_REGION = 8
IDX_DISTRICT = 9
IDX_PHONE = 10
IDX_DESCRIPTION = 11
IDX_PHOTOS = 12
IDX_STATUS = 13
IDX_TARIFF = 14
IDX_CHANNEL_MESSAGE_IDS = 15
IDX_DELETE_AT = 16
IDX_PAYMENT_RECEIPT = 17

# ------------------ KEYBOARDS ------------------
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📢 E'lon berish")],
        [KeyboardButton(text="ℹ️ Yordam")],
    ],
    resize_keyboard=True,
)

admin_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=" E'lon berish")],
        [KeyboardButton(text=" Admin panel"), KeyboardButton(text="Yordam")],
    ],
    resize_keyboard=True,
)

animal_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🐄 Sigir"), KeyboardButton(text="🐑 Qo'y")],
        [KeyboardButton(text="🐐 Echki"), KeyboardButton(text="🐂 Buzoq")],
    ],
    resize_keyboard=True,
)

finish_photo_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="✅ Yakunlash")],
    ],
    resize_keyboard=True,
)

tariff_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=FREE_TARIFF)],
        [KeyboardButton(text="1 hafta - 15000 so'm")],
        [KeyboardButton(text="1 oy - 50000 so'm")],
    ],
    resize_keyboard=True,
)

admin_panel_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="рџ“‹ Kutilayotgan cheklar")],
        [KeyboardButton(text="рџЏ  Bosh menu")],
    ],
    resize_keyboard=True,
)


def admin_decision_keyboard(listing_id: int, is_paid: bool = False):
    approve_text = "✅ Chekni tasdiqlash" if is_paid else "✅ Tasdiqlash"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=approve_text,
                    callback_data=f"approve:{listing_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Rad etish",
                    callback_data=f"reject:{listing_id}",
                ),
            ]
        ]
    )


# ------------------ FSM STATES ------------------
class ListingState(StatesGroup):
    animal_type = State()
    price = State()
    weight = State()
    age = State()
    region = State()
    district = State()
    phone = State()
    description = State()
    photos = State()
    tariff = State()
    payment_receipt = State()


class AdminAccessState(StatesGroup):
    password = State()


receipt_wait_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Chekni bekor qilish")],
    ],
    resize_keyboard=True,
)


# ------------------ DATABASE ------------------
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                full_name TEXT,
                username TEXT,
                animal_type TEXT,
                price TEXT,
                weight TEXT,
                age TEXT,
                region TEXT,
                district TEXT,
                phone TEXT,
                description TEXT,
                photos TEXT,
                tariff TEXT,
                payment_receipt TEXT,
                channel_message_ids TEXT,
                delete_at TEXT,
                status TEXT DEFAULT 'pending'
            )
            """
        )

        cursor = await db.execute("PRAGMA table_info(listings)")
        columns = [row[1] for row in await cursor.fetchall()]
        if "tariff" not in columns:
            await db.execute("ALTER TABLE listings ADD COLUMN tariff TEXT")
        if "payment_receipt" not in columns:
            await db.execute("ALTER TABLE listings ADD COLUMN payment_receipt TEXT")
        if "channel_message_ids" not in columns:
            await db.execute("ALTER TABLE listings ADD COLUMN channel_message_ids TEXT")
        if "delete_at" not in columns:
            await db.execute("ALTER TABLE listings ADD COLUMN delete_at TEXT")

        await db.commit()


async def save_listing(data: dict):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO listings (
                user_id, full_name, username, animal_type, price, weight,
                age, region, district, phone, description, photos, tariff, payment_receipt, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["user_id"],
                data["full_name"],
                data["username"],
                data["animal_type"],
                data["price"],
                data["weight"],
                data["age"],
                data["region"],
                data["district"],
                data["phone"],
                data["description"],
                ",".join(data["photos"]),
                data["tariff"],
                data.get("payment_receipt"),
                "pending",
            ),
        )
        await db.commit()
        return cursor.lastrowid


async def get_listing(listing_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT * FROM listings WHERE id = ?",
            (listing_id,),
        )
        return await cursor.fetchone()


async def update_listing_status(listing_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE listings SET status = ? WHERE id = ?",
            (status, listing_id),
        )
        await db.commit()


async def update_listing_publish_info(
    listing_id: int,
    channel_message_ids: list[int],
    delete_at: str | None = None,
):
    ids = ",".join(str(message_id) for message_id in channel_message_ids)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE listings
            SET channel_message_ids = ?, delete_at = ?
            WHERE id = ?
            """,
            (ids, delete_at, listing_id),
        )
        await db.commit()


async def get_expiring_free_listings():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT id, channel_message_ids, delete_at
            FROM listings
            WHERE status = 'approved'
              AND tariff = ?
              AND channel_message_ids IS NOT NULL
              AND delete_at IS NOT NULL
            """,
            (FREE_TARIFF,),
        )
        return await cursor.fetchall()


async def get_pending_paid_listings():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT *
            FROM listings
            WHERE status = 'pending'
              AND payment_receipt IS NOT NULL
              AND TRIM(payment_receipt) != ''
            ORDER BY id DESC
            """
        )
        return await cursor.fetchall()


# ------------------ HELPERS ------------------
def sanitize_text(text: str) -> str:
    return text.strip()


def make_receipt_ref(receipt_type: str, file_id: str) -> str:
    return f"{receipt_type}:{file_id}"


def parse_receipt_ref(receipt_ref: str | None) -> tuple[str, str] | tuple[None, None]:
    if not receipt_ref:
        return None, None
    if ":" not in receipt_ref:
        return "photo", receipt_ref

    receipt_type, file_id = receipt_ref.split(":", 1)
    return receipt_type, file_id


def is_supported_receipt_document(document: Document | None) -> bool:
    if not document:
        return False

    mime_type = document.mime_type or ""
    return mime_type.startswith("image/") or mime_type == "application/pdf"


async def send_receipt_file(chat_id: int, receipt_ref: str, caption: str, reply_markup=None):
    receipt_type, file_id = parse_receipt_ref(receipt_ref)
    if not file_id:
        return

    if receipt_type == "document":
        await bot.send_document(
            chat_id=chat_id,
            document=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
        return

    await bot.send_photo(
        chat_id=chat_id,
        photo=file_id,
        caption=caption,
        reply_markup=reply_markup,
    )


def get_main_menu(user_id: int) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="E'lon berish")],
            [KeyboardButton(text="Admin panel"), KeyboardButton(text="Yordam")],
        ],
        resize_keyboard=True,
    )


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID or user_id in AUTHORIZED_ADMIN_USERS


def get_admin_panel_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Kutilayotgan cheklar")],
            [KeyboardButton(text="Bosh menu"), KeyboardButton(text="Admin chiqish")],
        ],
        resize_keyboard=True,
    )


def format_listing_text(data: dict) -> str:
    username_part = (
        f"👤 <b>Username:</b> @{data['username']}\n"
        if data.get("username")
        else ""
    )

    return (
        "📢 <b>Yangi chorva e'loni</b>\n\n"
        f"🐾 <b>Turi:</b> {data['animal_type']}\n"
        f"💰 <b>Narxi:</b> {data['price']}\n"
        f"⚖️ <b>Vazni:</b> {data['weight']}\n"
        f"🎂 <b>Yoshi:</b> {data['age']}\n"
        f"📍 <b>Viloyat:</b> {data['region']}\n"
        f"🏘 <b>Tuman:</b> {data['district']}\n"
        f"📞 <b>Telefon:</b> {data['phone']}\n"
        f"📝 <b>Izoh:</b> {data['description']}\n"
        f"💳 <b>Tarif:</b> {data['tariff']}\n\n"
        f"🙌 <b>Yubordi:</b> {data['full_name']}\n"
        f"{username_part}"
    )


def build_caption_from_db(row) -> str:
    username_part = (
        f"👤 <b>Username:</b> @{row[IDX_USERNAME]}\n"
        if row[IDX_USERNAME]
        else ""
    )

    return (
        "📢 <b>Chorva e'loni</b>\n\n"
        f"🐾 <b>Turi:</b> {row[IDX_ANIMAL_TYPE]}\n"
        f"💰 <b>Narxi:</b> {row[IDX_PRICE]}\n"
        f"⚖️ <b>Vazni:</b> {row[IDX_WEIGHT]}\n"
        f"🎂 <b>Yoshi:</b> {row[IDX_AGE]}\n"
        f"📍 <b>Viloyat:</b> {row[IDX_REGION]}\n"
        f"🏘 <b>Tuman:</b> {row[IDX_DISTRICT]}\n"
        f"📞 <b>Telefon:</b> {row[IDX_PHONE]}\n"
        f"📝 <b>Izoh:</b> {row[IDX_DESCRIPTION]}\n"
        f"💳 <b>Tarif:</b> {row[IDX_TARIFF]}\n\n"
        f"🙌 <b>Sotuvchi:</b> {row[IDX_FULL_NAME]}\n"
        f"{username_part}"
    )


def build_admin_receipt_caption(row) -> str:
    username_part = f"@{row[IDX_USERNAME]}" if row[IDX_USERNAME] else "Username yo'q"

    return (
        f"💳 <b>To'lov cheki #{row[IDX_ID]}</b>\n\n"
        f"🙌 <b>Foydalanuvchi:</b> {row[IDX_FULL_NAME]}\n"
        f"👤 <b>Username:</b> {username_part}\n"
        f"🐾 <b>Turi:</b> {row[IDX_ANIMAL_TYPE]}\n"
        f"💰 <b>Narxi:</b> {row[IDX_PRICE]}\n"
        f"💳 <b>Tarif:</b> {row[IDX_TARIFF]}\n\n"
        "Tasdiqlansa e'lon kanalga chiqariladi."
    )


def payment_text() -> str:
    return (
        "E'lon joylash tariflaridan birini tanlang:\n\n"
        f"1. {FREE_TARIFF} (tasdiqlansa 1 kundan keyin o'chadi)\n"
        "2. 1 hafta - 15000 so'm\n"
        "3. 1 oy - 50000 so'm\n\n"
        "To'lov uchun karta:\n"
        f"<code>{CARD_NUMBER}</code>\n"
        f"Karta egasi: <b>{CARD_HOLDER}</b>"
    )


def is_free_tariff(tariff: str) -> bool:
    return tariff == FREE_TARIFF


def receipt_request_text(tariff: str) -> str:
    return (
        f"Siz <b>{tariff}</b> tarifini tanladingiz.\n\n"
        "To'lovni mana shu kartaga qiling:\n"
        f"<code>{CARD_NUMBER}</code>\n"
        f"Karta egasi: <b>{CARD_HOLDER}</b>\n\n"
        "To'lov qilganingizdan keyin chekni rasm yoki PDF fayl ko'rinishida shu yerga yuboring."
    )


async def send_listing_to_admin(data: dict):
    listing_id = await save_listing(data)
    caption = format_listing_text(data)

    if data.get("payment_receipt"):
        await bot.send_photo(
            chat_id=ADMIN_ID,
            photo=data["photos"][0],
            caption=caption,
        )
        await send_receipt_file(
            chat_id=ADMIN_ID,
            receipt_ref=data["payment_receipt"],
            caption=(
                "💳 <b>To'lov cheki admin tasdig'i uchun</b>\n\n"
                f"Tarif: {data['tariff']}\n"
                f"Foydalanuvchi: {data['full_name']}\n\n"
                "Chekni tekshirib, shu xabarning ostidagi tugma bilan tasdiqlang."
            ),
            reply_markup=admin_decision_keyboard(listing_id, is_paid=True),
        )
    else:
        await bot.send_photo(
            chat_id=ADMIN_ID,
            photo=data["photos"][0],
            caption=caption,
            reply_markup=admin_decision_keyboard(listing_id),
        )

    logging.info("Listing adminga yuborildi: id=%s, paid=%s", listing_id, bool(data.get("payment_receipt")))
    return listing_id


async def delete_listing_from_channel(listing_id: int, message_ids: list[int], delete_at: str):
    try:
        delete_time = datetime.fromisoformat(delete_at)
    except ValueError:
        logging.exception("delete_at noto'g'ri formatda: listing_id=%s", listing_id)
        return

    wait_seconds = (delete_time - datetime.now(timezone.utc)).total_seconds()
    if wait_seconds > 0:
        await asyncio.sleep(wait_seconds)

    for message_id in message_ids:
        try:
            await bot.delete_message(chat_id=CHANNEL_ID, message_id=message_id)
        except Exception:
            logging.exception(
                "Kanaldagi e'lonni o'chirishda xatolik: listing_id=%s, message_id=%s",
                listing_id,
                message_id,
            )

    await update_listing_status(listing_id, "expired")


async def schedule_listing_deletion(listing_id: int, message_ids: list[int], delete_at: str):
    asyncio.create_task(delete_listing_from_channel(listing_id, message_ids, delete_at))


async def restore_deletion_tasks():
    rows = await get_expiring_free_listings()
    for listing_id, raw_message_ids, delete_at in rows:
        message_ids = [
            int(message_id)
            for message_id in raw_message_ids.split(",")
            if message_id.strip()
        ]
        if message_ids and delete_at:
            await schedule_listing_deletion(listing_id, message_ids, delete_at)


# ------------------ BOT / DP ------------------
bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()


# ------------------ HANDLERS ------------------
@dp.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "Assalomu alaykum.\n"
        "Chorva Market botiga xush kelibsiz.\n\n"
        "Bu bot orqali chorva e'lonini yuborishingiz mumkin."
    )
    await message.answer(text, reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "Admin panel")
@dp.message(F.text == "/admin")
async def admin_login_entry(message: Message, state: FSMContext):
    if is_admin(message.from_user.id):
        await message.answer(
            "Admin panel ochildi.",
            reply_markup=get_admin_panel_menu(),
        )
        return

    await state.set_state(AdminAccessState.password)
    await message.answer(
        "Admin parolini kiriting.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="Bosh menu")]],
            resize_keyboard=True,
        ),
    )


@dp.message(AdminAccessState.password, F.text == "Bosh menu")
async def admin_login_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bekor qilindi.", reply_markup=get_main_menu(message.from_user.id))


@dp.message(AdminAccessState.password)
async def admin_login_password(message: Message, state: FSMContext):
    if sanitize_text(message.text) != ADMIN_PASSWORD:
        await message.answer("Parol noto'g'ri. Qayta urinib ko'ring yoki Bosh menu ni bosing.")
        return

    AUTHORIZED_ADMIN_USERS.add(message.from_user.id)
    await state.clear()
    await message.answer(
        "Parol to'g'ri. Admin panel ochildi.",
        reply_markup=get_admin_panel_menu(),
    )


@dp.message(F.text == "ℹ️ Yordam")
async def help_handler(message: Message):
    text = (
        "Botdan foydalanish tartibi:\n\n"
        "1. 📢 E'lon berish tugmasini bosing\n"
        "2. Kerakli ma'lumotlarni kiriting\n"
        "3. Rasmlarni yuboring\n"
        "4. ✅ Yakunlash tugmasini bosing\n"
        "5. Tarif tanlang\n"
        "6. To'lovli tarif bo'lsa chek skrinshotini yuboring\n"
        "7. Bepul tarifdagi e'lon 1 kun turadi\n"
        "8. Admin tekshirganidan keyin e'lon kanalga chiqadi"
    )
    await message.answer(text, reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "рџ“Љ Admin panel")
async def admin_panel_handler(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Bu bo'lim faqat admin uchun.", reply_markup=get_main_menu(message.from_user.id))
        return

    await message.answer(
        "Admin panel.\nKutilayotgan to'lov cheklariga o'tishingiz mumkin.",
        reply_markup=get_admin_panel_menu(),
    )


@dp.message(F.text == "рџЏ  Bosh menu")
async def admin_back_to_main(message: Message):
    await message.answer("Asosiy menu.", reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "Admin chiqish")
async def admin_logout(message: Message, state: FSMContext):
    AUTHORIZED_ADMIN_USERS.discard(message.from_user.id)
    await state.clear()
    await message.answer("Admin sessiya yopildi.", reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "рџ“‹ Kutilayotgan cheklar")
async def pending_receipts_handler(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Bu bo'lim faqat admin uchun.", reply_markup=get_main_menu(message.from_user.id))
        return

    rows = await get_pending_paid_listings()
    if not rows:
        await message.answer("Hozircha kutilayotgan to'lov cheklari yo'q.", reply_markup=get_admin_panel_menu())
        return

    await message.answer(f"Kutilayotgan cheklar soni: {len(rows)}", reply_markup=get_admin_panel_menu())

    for row in rows:
        photos = row[IDX_PHOTOS].split(",") if row[IDX_PHOTOS] else []
        if photos:
            await bot.send_photo(
                chat_id=message.chat.id,
                photo=photos[0],
                caption=build_caption_from_db(row),
            )

        if row[IDX_PAYMENT_RECEIPT]:
            await send_receipt_file(
                chat_id=message.chat.id,
                receipt_ref=row[IDX_PAYMENT_RECEIPT],
                caption=build_admin_receipt_caption(row),
                reply_markup=admin_decision_keyboard(row[IDX_ID], is_paid=True),
            )


@dp.message(F.text == "📢 E'lon berish")
async def listing_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Chorva turini tanlang:", reply_markup=animal_menu)
    await state.set_state(ListingState.animal_type)


@dp.message(ListingState.animal_type)
async def get_animal_type(message: Message, state: FSMContext):
    text = sanitize_text(message.text)

    allowed = ["🐄 Sigir", "🐑 Qo'y", "🐐 Echki", "🐂 Buzoq"]
    if text not in allowed:
        await message.answer(
            "Iltimos, tugmalardan birini tanlang.",
            reply_markup=animal_menu,
        )
        return

    await state.update_data(animal_type=text, photos=[])
    await message.answer("Narxini kiriting:\nMasalan: 18 500 000 so'm")
    await state.set_state(ListingState.price)


@dp.message(ListingState.price)
async def get_price(message: Message, state: FSMContext):
    await state.update_data(price=sanitize_text(message.text))
    await message.answer("Vaznini kiriting:\nMasalan: 250 kg")
    await state.set_state(ListingState.weight)


@dp.message(ListingState.weight)
async def get_weight(message: Message, state: FSMContext):
    await state.update_data(weight=sanitize_text(message.text))
    await message.answer("Yoshini kiriting:\nMasalan: 2 yosh")
    await state.set_state(ListingState.age)


@dp.message(ListingState.age)
async def get_age(message: Message, state: FSMContext):
    await state.update_data(age=sanitize_text(message.text))
    await message.answer("Viloyatini kiriting:")
    await state.set_state(ListingState.region)


@dp.message(ListingState.region)
async def get_region(message: Message, state: FSMContext):
    await state.update_data(region=sanitize_text(message.text))
    await message.answer("Tumanini kiriting:")
    await state.set_state(ListingState.district)


@dp.message(ListingState.district)
async def get_district(message: Message, state: FSMContext):
    await state.update_data(district=sanitize_text(message.text))
    await message.answer("Telefon raqamingizni kiriting:\nMasalan: +998901234567")
    await state.set_state(ListingState.phone)


@dp.message(ListingState.phone)
async def get_phone(message: Message, state: FSMContext):
    await state.update_data(phone=sanitize_text(message.text))
    await message.answer("Qo'shimcha izoh yozing:")
    await state.set_state(ListingState.description)


@dp.message(ListingState.description)
async def get_description(message: Message, state: FSMContext):
    await state.update_data(description=sanitize_text(message.text))
    await message.answer(
        "Endi rasm yuboring.\n"
        "Bir nechta rasm yuborishingiz mumkin.\n"
        "Tugatgach ✅ Yakunlash tugmasini bosing.",
        reply_markup=finish_photo_menu,
    )
    await state.set_state(ListingState.photos)


@dp.message(ListingState.photos, F.photo)
async def get_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])
    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)

    await message.answer(
        f"Rasm saqlandi. Jami rasmlar soni: {len(photos)}\n"
        "Yana rasm yuboring yoki ✅ Yakunlash ni bosing."
    )


@dp.message(ListingState.photos, F.text == "✅ Yakunlash")
async def finish_listing(message: Message, state: FSMContext):
    data = await state.get_data()

    if not data.get("photos"):
        await message.answer("Kamida 1 ta rasm yuborishingiz kerak.")
        return

    await message.answer(
        payment_text() + "\n\nTarif tugmalaridan birini tanlang.",
        reply_markup=tariff_menu,
    )
    await state.set_state(ListingState.tariff)


@dp.message(ListingState.tariff)
async def get_tariff(message: Message, state: FSMContext):
    selected_tariff = sanitize_text(message.text)
    allowed_tariffs = {
        FREE_TARIFF,
        "1 hafta - 15000 so'm",
        "1 oy - 50000 so'm",
    }

    if selected_tariff not in allowed_tariffs:
        await message.answer(
            "Iltimos, tarif tugmalaridan birini tanlang.",
            reply_markup=tariff_menu,
        )
        return

    data = await state.get_data()
    full_name = message.from_user.full_name or "Noma'lum"
    username = message.from_user.username if message.from_user.username else ""

    data["user_id"] = message.from_user.id
    data["full_name"] = full_name
    data["username"] = username
    data["tariff"] = selected_tariff

    if is_free_tariff(selected_tariff):
        await send_listing_to_admin(data)
        response_text = (
            "Bepul tarif tanlandi.\n"
            "E'lon tasdiqlansa kanalda 1 kun turadi va keyin avtomatik o'chadi.\n\n"
            "E'loningiz adminga yuborildi.\n"
            "Tasdiqlangandan keyin kanalga joylanadi."
        )
        await message.answer(response_text, reply_markup=get_main_menu(message.from_user.id))
        await state.clear()
    else:
        await state.update_data(payment_receipt=None)
        await message.answer(
            receipt_request_text(selected_tariff),
            reply_markup=receipt_wait_menu,
        )
        await state.set_state(ListingState.payment_receipt)


@dp.message(ListingState.photos)
async def invalid_photo_state(message: Message):
    await message.answer("Iltimos, rasm yuboring yoki ✅ Yakunlash tugmasini bosing.")


@dp.message(ListingState.payment_receipt, F.photo)
async def get_payment_receipt(message: Message, state: FSMContext):
    data = await state.get_data()
    data["payment_receipt"] = make_receipt_ref("photo", message.photo[-1].file_id)
    logging.info("Chek photo qabul qilindi: user_id=%s", message.from_user.id)

    listing_id = await send_listing_to_admin(data)
    await message.answer(
        "To'lov cheki qabul qilindi.\n"
        f"So'rov ID: #{listing_id}\n"
        "Admin to'lovni tekshiradi. Tasdiqlansa e'lon kanalga chiqariladi.",
        reply_markup=get_main_menu(message.from_user.id),
    )
    await state.clear()


@dp.message(ListingState.payment_receipt, F.text == "Chekni bekor qilish")
async def cancel_payment_receipt(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Chek yuborish bekor qilindi.",
        reply_markup=get_main_menu(message.from_user.id),
    )


@dp.message(ListingState.payment_receipt, F.document)
async def get_payment_receipt_document(message: Message, state: FSMContext):
    if not is_supported_receipt_document(message.document):
        await message.answer(
            "Chekni rasm yoki PDF fayl qilib yuboring."
        )
        return

    data = await state.get_data()
    data["payment_receipt"] = make_receipt_ref("document", message.document.file_id)
    logging.info("Chek document qabul qilindi: user_id=%s", message.from_user.id)

    listing_id = await send_listing_to_admin(data)
    await message.answer(
        "To'lov cheki qabul qilindi.\n"
        f"So'rov ID: #{listing_id}\n"
        "Admin to'lovni tekshiradi. Tasdiqlansa e'lon kanalga chiqariladi.",
        reply_markup=get_main_menu(message.from_user.id),
    )
    await state.clear()


@dp.message(ListingState.payment_receipt)
async def invalid_payment_receipt(message: Message):
    await message.answer("Iltimos, to'lov chekini rasm yoki PDF fayl qilib yuboring.")


@dp.callback_query(F.data.startswith("approve:"))
async def approve_listing(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Siz admin emassiz.", show_alert=True)
        return

    listing_id = int(callback.data.split(":")[1])
    row = await get_listing(listing_id)

    if not row:
        await callback.answer("E'lon topilmadi.", show_alert=True)
        return

    photos = row[IDX_PHOTOS].split(",") if row[IDX_PHOTOS] else []
    caption = build_caption_from_db(row)

    if not photos:
        await callback.answer("Rasm topilmadi.", show_alert=True)
        return

    try:
        sent_message_ids = []

        if len(photos) == 1:
            sent_message = await bot.send_photo(
                chat_id=CHANNEL_ID,
                photo=photos[0],
                caption=caption,
            )
            sent_message_ids.append(sent_message.message_id)
        else:
            media = []

            for i, photo_id in enumerate(photos):
                if i == 0:
                    media.append(
                        InputMediaPhoto(
                            media=photo_id,
                            caption=caption,
                            parse_mode="HTML",
                        )
                    )
                else:
                    media.append(InputMediaPhoto(media=photo_id))

            sent_messages = await bot.send_media_group(
                chat_id=CHANNEL_ID,
                media=media,
            )
            sent_message_ids.extend(message.message_id for message in sent_messages)

        await update_listing_status(listing_id, "approved")
        if is_free_tariff(row[IDX_TARIFF]):
            delete_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            await update_listing_publish_info(listing_id, sent_message_ids, delete_at)
            await schedule_listing_deletion(listing_id, sent_message_ids, delete_at)
        else:
            await update_listing_publish_info(listing_id, sent_message_ids, None)

        await callback.message.edit_reply_markup(reply_markup=None)
        await bot.send_message(
            chat_id=row[IDX_USER_ID],
            text="E'loningiz tasdiqlandi va kanalga joylandi.",
            reply_markup=get_main_menu(row[IDX_USER_ID]),
        )
        if is_free_tariff(row[IDX_TARIFF]):
            await callback.answer("Bepul e'lon tasdiqlandi. 1 kundan keyin avtomatik o'chadi.")
        else:
            await callback.answer("Chek tasdiqlandi va e'lon kanalga yuborildi.")

    except Exception as e:
        await callback.answer("Kanalga yuborishda xatolik bo'ldi.", show_alert=True)
        print(f"KANALGA YUBORISHDA XATOLIK: {e}")


@dp.callback_query(F.data.startswith("reject:"))
async def reject_listing(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Siz admin emassiz.", show_alert=True)
        return

    listing_id = int(callback.data.split(":")[1])
    row = await get_listing(listing_id)
    await update_listing_status(listing_id, "rejected")

    await callback.message.edit_reply_markup(reply_markup=None)
    if row:
        await bot.send_message(
            chat_id=row[IDX_USER_ID],
            text="E'loningiz admin tomonidan rad etildi. Zarur bo'lsa qayta yuboring.",
            reply_markup=get_main_menu(row[IDX_USER_ID]),
        )
    await callback.answer("E'lon rad etildi.")


@dp.message(F.text == "Yordam")
async def help_handler_plain(message: Message):
    text = (
        "Botdan foydalanish tartibi:\n\n"
        "1. E'lon berish tugmasini bosing\n"
        "2. Kerakli ma'lumotlarni kiriting\n"
        "3. Rasmlarni yuboring\n"
        "4. Yakunlash tugmasini bosing\n"
        "5. Tarif tanlang\n"
        "6. To'lovli tarif bo'lsa chek skrinshotini yuboring\n"
        "7. Bepul tarifdagi e'lon 1 kun turadi\n"
        "8. Admin tekshirganidan keyin e'lon kanalga chiqadi"
    )
    await message.answer(text, reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "Admin panel")
async def admin_panel_handler_plain(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Bu bo'lim faqat admin uchun.", reply_markup=get_main_menu(message.from_user.id))
        return

    await message.answer(
        "Admin panel.\nKutilayotgan to'lov cheklariga o'tishingiz mumkin.",
        reply_markup=get_admin_panel_menu(),
    )


@dp.message(F.text == "Bosh menu")
async def admin_back_to_main_plain(message: Message):
    await message.answer("Asosiy menu.", reply_markup=get_main_menu(message.from_user.id))


@dp.message(F.text == "Kutilayotgan cheklar")
async def pending_receipts_handler_plain(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Bu bo'lim faqat admin uchun.", reply_markup=get_main_menu(message.from_user.id))
        return

    rows = await get_pending_paid_listings()
    if not rows:
        await message.answer("Hozircha kutilayotgan to'lov cheklari yo'q.", reply_markup=get_admin_panel_menu())
        return

    await message.answer(f"Kutilayotgan cheklar soni: {len(rows)}", reply_markup=get_admin_panel_menu())

    for row in rows:
        photos = row[IDX_PHOTOS].split(",") if row[IDX_PHOTOS] else []
        if photos:
            await bot.send_photo(
                chat_id=message.chat.id,
                photo=photos[0],
                caption=build_caption_from_db(row),
            )

        if row[IDX_PAYMENT_RECEIPT]:
            await send_receipt_file(
                chat_id=message.chat.id,
                receipt_ref=row[IDX_PAYMENT_RECEIPT],
                caption=build_admin_receipt_caption(row),
                reply_markup=admin_decision_keyboard(row[IDX_ID], is_paid=True),
            )


@dp.message(F.text == "E'lon berish")
async def listing_start_plain(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Chorva turini tanlang:", reply_markup=animal_menu)
    await state.set_state(ListingState.animal_type)


@dp.message(ListingState.photos, F.text == "Yakunlash")
async def finish_listing_plain(message: Message, state: FSMContext):
    data = await state.get_data()

    if not data.get("photos"):
        await message.answer("Kamida 1 ta rasm yuborishingiz kerak.")
        return

    await message.answer(
        payment_text() + "\n\nTarif tugmalaridan birini tanlang.",
        reply_markup=tariff_menu,
    )
    await state.set_state(ListingState.tariff)


@dp.message(F.text == "/myid")
async def my_id_handler(message: Message):
    if message.from_user.username:
        await message.answer(
            f"Sizning ID: {message.from_user.id}\n"
            f"Full name: {message.from_user.full_name}\n"
            f"Username: @{message.from_user.username}"
        )
        return

    await message.answer(f"Sizning ID: {message.from_user.id}")


# ------------------ MAIN ------------------
async def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN topilmadi. .env faylni tekshiring.")
    if not CHANNEL_ID:
        raise ValueError("CHANNEL_ID topilmadi. .env faylni tekshiring.")

    await init_db()
    await restore_deletion_tasks()
    print("Bot ishga tushdi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
