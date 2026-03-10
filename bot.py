import asyncio
from datetime import datetime
from aiogram import Bot, Dispatcher, F, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramBadRequest
import gspread
from oauth2client.service_account import ServiceAccountCredentials

# --- НАСТРОЙКИ ---
BOT_TOKEN = "8631858021:AAGFKT5qIMI4_HfUtkuVFP_K5Oq17xmvleM"
SHEET_URL = "https://docs.google.com/spreadsheets/d/1H8KVjhVBbS9-KAIxo4ddl7m_e2KCOCdhrma8yKZP13s/edit?usp=sharing"
CREDENTIALS_FILE = "credentials.json"
CHANNEL_ID = "@kanzpark_poima" 

LEADERBOARD_MESSAGE_ID = None 
POYMA_SCHOOLS = ["МБОУ Полёт", "№19", "№16", "№14", "№1564", "№1544", "№1900", "№1538"]

# --- ИНИЦИАЛИЗАЦИЯ ---
scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
creds = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIALS_FILE, scope)
gc = gspread.authorize(creds)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

class RegisterState(StatesGroup):
    search_query = State()
    name_alias = State()
    school_choice = State() 
    grade_num = State()     
    grade_letter = State()  
    contact = State()

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def get_sheet():
    global gc, creds
    if creds.access_token_expired: gc.login()
    sheet = gc.open_by_url(SHEET_URL)
    return sheet.worksheet("Участники"), sheet.worksheet("Админы")

async def is_admin(user_id: int) -> bool:
    try:
        _, admin_sheet = await asyncio.to_thread(get_sheet)
        admin_ids = await asyncio.to_thread(admin_sheet.col_values, 1)
        return str(user_id) in admin_ids
    except: return False

def get_top_10() -> str:
    try:
        main_sheet, _ = get_sheet()
        all_data = main_sheet.get_all_values()
        if not all_data: return "В рейтинге пока пусто 📭"
        
        leaderboard = []
        for row in all_data:
            # Проверяем, что в строке есть данные и имя не пустое
            if len(row) >= 5 and row[0].strip():
                name = str(row[0]).strip()
                # Пропускаем техническую шапку таблицы, если она есть
                if name.lower() in ["имя", "фио", "участник"]: 
                    continue
                    
                school = str(row[1]).strip()
                grade = str(row[2]).strip()
                
                raw_pts = str(row[4]).replace('\xa0', '').replace(' ', '').replace(',', '.')
                try: 
                    pts = int(float(raw_pts)) if raw_pts else 0
                except: 
                    pts = 0
                
                # ФИЛЬТР: Если хочешь убрать тех, у кого 0 баллов, раскомментируй строку ниже:
                # if pts == 0: continue 

                leaderboard.append((pts, name, school, grade))
        
        # Сортировка: сначала баллы (убывание), потом имя (алфавит)
        leaderboard.sort(key=lambda x: (-x[0], x[1]))
        
        text = "🏆 **РЕЙТИНГ УЧАСТНИКОВ «3 ПЯТЕРКИ»** 🏆\n\n"
        
        # Если хочешь ограничить топ, верни [:10] в строку ниже
        display_list = leaderboard # Пока показываем всех
        
        if not display_list:
            return "В рейтинге пока нет активных участников ⭐️"

        for i, (pts, name, school, grade) in enumerate(display_list, 1):
            if i == 1: prefix = "🥇"
            elif i == 2: prefix = "🥈"
            elif i == 3: prefix = "🥉"
            else: prefix = f"{i}."
            
            text += f"{prefix} {name}, {school}, {grade} - *{pts}* ⭐️\n\n"
            
        text += f"_Обновлено: {datetime.now().strftime('%H:%M:%S')}_"
        return text
    except Exception as e: return f"Ошибка ТОПа: {e}"

async def update_leaderboard_message():
    global LEADERBOARD_MESSAGE_ID
    if LEADERBOARD_MESSAGE_ID:
        text = await asyncio.to_thread(get_top_10)
        try: await bot.edit_message_text(text=text, chat_id=CHANNEL_ID, message_id=LEADERBOARD_MESSAGE_ID, parse_mode="Markdown")
        except: pass

def get_main_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🔍 Поиск участника")],
        [KeyboardButton(text="📝 Регистрация")]
    ], resize_keyboard=True)

def get_cancel_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    return kb.as_markup()

# --- ОБРАБОТЧИКИ ---

@dp.message(CommandStart())
async def start_cmd(message: types.Message):
    if not await is_admin(message.from_user.id): return
    await message.answer("Панель управления КАНЦПАРК", reply_markup=get_main_kb())

@dp.message(Command("hook"))
async def setup_hook(message: types.Message):
    if not await is_admin(message.from_user.id): return
    text = await asyncio.to_thread(get_top_10)
    msg = await bot.send_message(chat_id=CHANNEL_ID, text=text, parse_mode="Markdown")
    global LEADERBOARD_MESSAGE_ID
    LEADERBOARD_MESSAGE_ID = msg.message_id
    await message.answer("✅ Хук активен.")

@dp.callback_query(F.data == "cancel_all")
async def cancel_all(callback: types.Callback_query, state: FSMContext):
    try: await callback.answer()
    except TelegramBadRequest: pass
    await state.clear()
    await callback.message.answer("❌ Действие отменено.", reply_markup=get_main_kb())
    try: await callback.message.delete()
    except: pass

# --- ПОИСК (С ПАМЯТЬЮ ЗАПРОСА) ---
@dp.message(F.text == "🔍 Поиск участника")
async def search_start(message: types.Message, state: FSMContext):
    if not await is_admin(message.from_user.id): return
    await message.answer("Введите Имя или контакт для поиска:", reply_markup=get_cancel_kb())
    await state.set_state(RegisterState.search_query)

@dp.message(RegisterState.search_query)
async def search_process(message: types.Message, state: FSMContext):
    query = message.text.lower().strip()
    await state.update_data(last_query=query) # Запоминаем запрос
    await perform_search(message, query)

async def perform_search(message: types.Message, query: str):
    def find():
        sh, _ = get_sheet()
        all_rows = sh.get_all_values()
        # Вытаскиваем: i+1 (номер строки), r[0] (ФИО), r[1] (Школа), r[2] (Класс)
        return [(i+1, r[0], r[1], r[2]) for i, r in enumerate(all_rows) 
                if len(r) > 3 and (query in r[0].lower() or query in r[3].lower())]
    
    found = await asyncio.to_thread(find)
    if not found: 
        return await message.answer(f"❌ По запросу '{query}' ничего не найдено.", reply_markup=get_main_kb())
    
    kb = InlineKeyboardBuilder()
    for row_idx, fio, sch, grade in found:
        # Формат кнопки: Иван И. (№1538, 5А)
        button_text = f"{fio} ({sch}, {grade})"
        kb.button(text=button_text, callback_data=f"sel:{row_idx}:{fio}")
    
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(1)
    await message.answer(f"🔍 Результаты по запросу '{query}':", reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith("sel:"))
async def select_user(callback: types.Callback_query):
    try: await callback.answer()
    except TelegramBadRequest: pass
    _, row, fio = callback.data.split(":")
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить +1 звезду", callback_data=f"add:{row}:{fio}")
    kb.button(text="⬅️ Назад к результатам", callback_data="back_to_search_results")
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(1)
    await callback.message.edit_text(f"👤 {fio}\nНачислить звезду?", reply_markup=kb.as_markup())

@dp.callback_query(F.data == "back_to_search_results")
async def back_to_search_results(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    
    data = await state.get_data()
    query = data.get("last_query")
    
    if query:
        # Удаляем старое сообщение с выбором пользователя
        try: await call.message.delete()
        except: pass
        # Вызываем поиск заново с сохраненным запросом
        await perform_search(call.message, query)
    else:
        # Если почему-то памяти нет, кидаем в начало поиска
        await search_start(call.message, state)

@dp.callback_query(F.data.startswith("add:"))
async def add_point(callback: types.Callback_query, state: FSMContext):
    try: await callback.answer("Звезда начисляется...")
    except TelegramBadRequest: pass
    _, row, fio = callback.data.split(":")
    def update():
        sh, _ = get_sheet()
        val = sh.cell(int(row), 5).value
        cur = int(val) if val else 0
        sh.update_cell(int(row), 5, cur + 1)
        return cur + 1
    new_v = await asyncio.to_thread(update)
    await callback.message.edit_text(f"✅ {fio}: Итого {new_v} звезд.")
    await update_leaderboard_message()
    await state.clear() # Очищаем состояние после успешного добавления

# --- РЕГИСТРАЦИЯ ---
@dp.message(F.text == "📝 Регистрация")
async def reg_start(message: types.Message, state: FSMContext):
    if not await is_admin(message.from_user.id): return
    await message.answer("Введите Имя и первую букву фамилии (Максим В):", reply_markup=get_cancel_kb())
    await state.set_state(RegisterState.name_alias)

@dp.message(RegisterState.name_alias)
async def reg_name(message: types.Message, state: FSMContext):
    name = message.text.strip().rstrip('.')
    await state.update_data(name_alias=name)
    await ask_school(message, state)

async def ask_school(msg_or_call, state: FSMContext):
    kb = InlineKeyboardBuilder()
    for s in POYMA_SCHOOLS: kb.button(text=s, callback_data=f"sch:{s}")
    kb.button(text="📝 Другая (ввести)", callback_data="sch:other")
    kb.button(text="⬅️ Назад", callback_data="back_to_name_start")
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(2)
    text = "Выберите школу:"
    if isinstance(msg_or_call, types.Message): await msg_or_call.answer(text, reply_markup=kb.as_markup())
    else: await msg_or_call.message.edit_text(text, reply_markup=kb.as_markup())

@dp.callback_query(F.data == "back_to_name_start")
async def back_name_start(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    await reg_start(call.message, state)

@dp.callback_query(F.data == "sch:other")
async def sch_other(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад к списку", callback_data="back_to_sch_list")
    await call.message.edit_text("Введите название школы вручную:", reply_markup=kb.as_markup())
    await state.set_state(RegisterState.school_choice)

@dp.callback_query(F.data == "back_to_sch_list")
async def back_to_sch_list(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    await ask_school(call, state)

@dp.message(RegisterState.school_choice)
async def reg_school_manual(message: types.Message, state: FSMContext):
    await state.update_data(school=message.text.strip())
    await ask_grade_num(message, state)

@dp.callback_query(F.data.startswith("sch:"))
async def reg_sch_list(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    if call.data == "sch:other": return
    await state.update_data(school=call.data.split(":")[1])
    await ask_grade_num(call, state)

async def ask_grade_num(msg_or_call, state: FSMContext):
    kb = InlineKeyboardBuilder()
    for n in range(1, 12): kb.button(text=str(n), callback_data=f"gn:{n}")
    kb.button(text="⬅️ Назад", callback_data="back_to_sch_list")
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(4)
    text = "Выберите цифру класса:"
    if isinstance(msg_or_call, types.Message): await msg_or_call.answer(text, reply_markup=kb.as_markup())
    else: await msg_or_call.message.edit_text(text, reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith("gn:"))
async def reg_gn(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    n = call.data.split(":")[1]
    await state.update_data(gn=n)
    kb = InlineKeyboardBuilder()
    for c in "АБВГДЕ": kb.button(text=f"{n}{c}", callback_data=f"gf:{n}{c}")
    kb.button(text="📝 Своя литера", callback_data="gf:other")
    kb.button(text="⬅️ Назад", callback_data="back_to_gn_num")
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(3)
    await call.message.edit_text(f"Класс {n}. Выберите литеру:", reply_markup=kb.as_markup())

@dp.callback_query(F.data == "back_to_gn_num")
async def back_to_gn_num(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    await ask_grade_num(call, state)

@dp.callback_query(F.data == "gf:other")
async def gf_other(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад к литерам", callback_data="back_to_letters")
    await call.message.edit_text("Введите только литеру (букву):", reply_markup=kb.as_markup())
    await state.set_state(RegisterState.grade_letter)

@dp.callback_query(F.data == "back_to_letters")
async def back_to_letters(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    data = await state.get_data()
    call.data = f"gn:{data['gn']}"
    await reg_gn(call, state)

@dp.message(RegisterState.grade_letter)
async def reg_letter_manual(message: types.Message, state: FSMContext):
    data = await state.get_data()
    letter = message.text.strip().upper()
    await state.update_data(grade=f"{data['gn']}{letter}")
    await ask_contact(message, state)

@dp.callback_query(F.data.startswith("gf:"))
async def reg_gf_list(call: types.Callback_query, state: FSMContext):
    try: await call.answer()
    except TelegramBadRequest: pass
    if call.data == "gf:other": return
    await state.update_data(grade=call.data.split(":")[1])
    await ask_contact(call, state)

async def ask_contact(msg_or_call, state: FSMContext):
    data = await state.get_data()
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data="back_to_letters")
    kb.button(text="❌ Отмена", callback_data="cancel_all")
    kb.adjust(1)
    text = f"Класс: {data['grade']}. Введите контакт (Телефон/TG):"
    if isinstance(msg_or_call, types.Message): await msg_or_call.answer(text, reply_markup=kb.as_markup())
    else: await msg_or_call.message.edit_text(text, reply_markup=kb.as_markup())
    await state.set_state(RegisterState.contact)

@dp.message(RegisterState.contact)
async def reg_fin(message: types.Message, state: FSMContext):
    con = message.text.strip(); data = await state.get_data()
    def save():
        sh, _ = get_sheet()
        sh.append_row([data['name_alias'], data['school'], data['grade'], con, 1])
    await asyncio.to_thread(save)
    await message.answer(f"✅ {data['name_alias']} зарегистрирован (+1 звезда)!", reply_markup=get_main_kb())
    await state.clear(); await update_leaderboard_message()

async def main(): await dp.start_polling(bot)
if __name__ == "__main__": asyncio.run(main())