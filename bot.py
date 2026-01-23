import logging
import json
import os
import html
import re
from datetime import datetime, timedelta
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, \
    PreCheckoutQueryHandler, filters

# Загрузка конфигурации
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID"))
DB_FILE = "bot_database.json"

# Настройки
STARS_PRICE = 100
RUB_PRICE = 150
SUB_DAYS = 7
TECH_BOT_USERNAME = "svchostt_tech_bot"
REQUISITES = "💳 Карта: `2200 0000 0000 0000` (Получатель: Алексей В.)"

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)


class Database:
    def __init__(self, filename):
        self.filename = filename
        self.data = self.load()

    def load(self):
        if os.path.exists(self.filename):
            try:
                with open(self.filename, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for key in ["messages", "banned", "protected_users"]:
                        if key not in data: data[key] = []
                    for key in ["users", "subscriptions", "user_states"]:
                        if key not in data: data[key] = {}
                    if "statistics" not in data: data["statistics"] = {"total_messages": 0, "total_users": 0}
                    return data
            except:
                return self._create_empty_db()
        return self._create_empty_db()

    def _create_empty_db(self):
        return {
            "users": {},
            "user_states": {},
            "messages": [],
            "banned": [],
            "subscriptions": {},
            "protected_users": [],
            "statistics": {"total_messages": 0, "total_users": 0}
        }

    def save(self):
        with open(self.filename, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def has_subscription(self, user_id):
        uid = str(user_id)
        if uid not in self.data["subscriptions"]: return False
        try:
            until = datetime.fromisoformat(self.data["subscriptions"][uid])
            return datetime.now() < until
        except:
            return False

    def remove_subscription(self, user_id):
        uid = str(user_id)
        if uid in self.data["subscriptions"]:
            del self.data["subscriptions"][uid]
            self.save()
            return True
        return False

    def add_subscription(self, user_id, time_str):
        uid = str(user_id)
        now = datetime.now()
        match = re.match(r"(\d+)([smhd]?)", str(time_str).strip().lower())
        if not match:
            return None
        value = int(match.group(1))
        unit = match.group(2)
        if value <= 0:
            self.remove_subscription(user_id)
            return None
        if unit == 's':
            delta = timedelta(seconds=value)
        elif unit == 'm':
            delta = timedelta(minutes=value)
        elif unit == 'h':
            delta = timedelta(hours=value)
        else:
            delta = timedelta(days=value)
        if self.has_subscription(user_id):
            current_until = datetime.fromisoformat(self.data["subscriptions"][uid])
            new_until = current_until + delta
        else:
            new_until = now + delta
        self.data["subscriptions"][uid] = new_until.isoformat()
        self.save()
        return new_until

    def get_info(self, user_id):
        uid = str(user_id)
        u = self.data["users"].get(uid, {})
        un = u.get("username")
        return f"(@{un})" if un else "(без юзера)"

    def is_protected(self, user_id):
        return int(user_id) in self.data["protected_users"]

    def add_protected_user(self, user_id):
        uid = int(user_id)
        if uid not in self.data["protected_users"]:
            self.data["protected_users"].append(uid)
            self.save()
            return True
        return False

    def remove_protected_user(self, user_id):
        uid = int(user_id)
        if uid in self.data["protected_users"]:
            self.data["protected_users"].remove(uid)
            self.save()
            return True
        return False

    def get_protected_users(self):
        return self.data["protected_users"]


db = Database(DB_FILE)


async def check_subscriptions_task(context: ContextTypes.DEFAULT_TYPE):
    now = datetime.now()
    to_remove = []
    for uid, date_str in list(db.data["subscriptions"].items()):
        try:
            until = datetime.fromisoformat(date_str)
            if now >= until:
                to_remove.append(uid)
        except:
            continue
    for uid in to_remove:
        if uid in db.data["subscriptions"]:
            del db.data["subscriptions"][uid]
            try:
                kb = InlineKeyboardMarkup([[InlineKeyboardButton("💳 Продлить VIP", callback_data="sub_menu")]])
                await context.bot.send_message(
                    chat_id=int(uid),
                    text="⚠️ Срок действия вашей VIP-подписки истек. Продлите её, чтобы сохранить доступ к функциям!",
                    reply_markup=kb
                )
            except:
                pass
    if to_remove:
        db.save()


def generate_users_html(data):
    html_content = """
    <html><head><meta charset="utf-8">
    <title>Пользователи</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #1a1a1a; color: #eee; padding: 20px; }
        .search-box { margin-bottom: 20px; position: sticky; top: 0; background: #1a1a1a; padding: 10px 0; z-index: 100; }
        input { width: 100%; padding: 12px; border-radius: 8px; border: 1px solid #444; background: #2a2a2a; color: white; font-size: 16px; }
        .user-card { background: #2a2a2a; border-radius: 8px; padding: 15px; margin-bottom: 10px; border-left: 5px solid #0088cc; transition: 0.3s; }
        details { cursor: pointer; }
        summary { font-size: 1.1em; font-weight: bold; padding: 5px; outline: none; }
        .info { margin-top: 10px; display: grid; grid-template-columns: 150px 1fr; gap: 5px; font-family: monospace; border-top: 1px solid #444; padding-top: 10px; }
        .vip { color: #f1c40f; } .protected { color: #3498db; } .ban { color: #e74c3c; }
    </style></head><body>
    <h2>👥 Список пользователей</h2>
    <div class="search-box">
        <input type="text" id="searchInput" placeholder="Поиск по ID, Имени или Юзернейму..." autofocus>
    </div>
    <div id="usersContainer">"""
    for uid, u in data.get("users", {}).items():
        is_vip = db.has_subscription(uid)
        is_ban = int(uid) in data.get("banned", [])
        is_protected = db.is_protected(int(uid))
        vip_status = "❌ Нет"
        if is_vip:
            try:
                until_dt = datetime.fromisoformat(data.get('subscriptions', {}).get(uid))
                date_fmt = until_dt.strftime("%d.%m %H:%M")
                vip_status = f"<span class='vip'>💎 Активна (до {date_fmt})</span>"
            except (ValueError, TypeError):
                vip_status = f"<span class='vip'>💎 Активна (неверная дата)</span>"
        ban_status = f"<span class='ban'>🚫 ЗАБАНЕН</span>" if is_ban else "✅ Чист"
        protected_status = f"<span class='protected'>🛡 ЗАЩИЩЁН</span>" if is_protected else "👤 Обычный"
        full_name = html.escape(u.get('full_name') or 'No Name')
        username_val = u.get('username') or 'нет'
        username = html.escape(username_val)
        username_display = f"@{username}" if username != 'нет' else 'нет'
        html_content += f"""
        <div class="user-card" data-search="{uid} {full_name.lower()} {username.lower()}">
            <details>
                <summary>{full_name} | ID: {uid} ({username_display})</summary>
                <div class="info">
                    <div>ID:</div><div>{uid}</div>
                    <div>Юзернейм:</div><div>{username_display}</div>
                    <div>Регистрация:</div><div>{u.get('first_seen', 'н/д')}</div>
                    <div>VIP статус:</div><div>{vip_status}</div>
                    <div>Бан:</div><div>{ban_status}</div>
                    <div>Защита:</div><div>{protected_status}</div>
                    <div>Отправлено:</div><div>{u.get('messages_sent', 0)}</div>
                    <div>Получено:</div><div>{u.get('messages_received', 0)}</div>
                </div>
            </details>
        </div>"""
    html_content += """</div>
    <script>
        document.getElementById('searchInput').addEventListener('input', function(e) {
            let filter = e.target.value.toLowerCase();
            let cards = document.querySelectorAll('.user-card');
            cards.forEach(card => {
                let text = card.getAttribute('data-search');
                card.style.display = text.includes(filter) ? '' : 'none';
            });
        });
        window.addEventListener('load', () => document.getElementById('searchInput').focus());
    </script></body></html>"""
    return html_content


def generate_messages_html(data):
    html_content = """
    <html><head><meta charset="utf-8">
    <title>Все сообщения</title>
    <style>
        body { font-family: 'Segoe UI', sans-serif; background: #1a1a1a; color: #eee; padding: 20px; }
        .filters { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-bottom: 20px; position: sticky; top: 0; background: #1a1a1a; padding: 10px 0; }
        input { padding: 10px; border-radius: 5px; border: 1px solid #444; background: #2a2a2a; color: white; }
        table { width: 100%; border-collapse: collapse; background: #2a2a2a; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #444; font-size: 14px; }
        th { background: #0088cc; color: white; position: sticky; top: 60px; }
        tr:hover { background: #333; }
        .msg-text { color: #2ecc71; font-weight: 500; }
    </style></head><body>
    <h2>📜 История всех сообщений</h2>
    <div class="filters">
        <input type="text" id="fDate" placeholder="Дата/Время">
        <input type="text" id="fFrom" placeholder="От кого (ID/Юзер)">
        <input type="text" id="fTo" placeholder="Кому (ID/Юзер)">
        <input type="text" id="fMsg" placeholder="Текст сообщения">
    </div>
    <table id="msgTable">
        <thead><tr><th>Время</th><th>От кого</th><th>Кому</th><th>Сообщение</th></tr></thead>
        <tbody>"""
    for m in reversed(data["messages"]):
        s_id = str(m.get('from'))
        r_id = str(m.get('to'))
        s_info = db.get_info(s_id)
        r_info = db.get_info(r_id)
        dt = m.get('date', 'н/д').replace('T', ' ')[:16]
        content = html.escape(str(m.get('content', '[Медиа]')))
        html_content += f"""
        <tr>
            <td>{dt}</td>
            <td>{s_id} {s_info}</td>
            <td>{r_id} {r_info}</td>
            <td class="msg-text">{content}</td>
        </tr>"""
    html_content += """</tbody></table>
    <script>
        const inputs = document.querySelectorAll('.filters input');
        inputs.forEach(input => {
            input.addEventListener('input', () => {
                const rows = document.querySelectorAll('#msgTable tbody tr');
                const valDate = document.getElementById('fDate').value.toLowerCase();
                const valFrom = document.getElementById('fFrom').value.toLowerCase();
                const valTo = document.getElementById('fTo').value.toLowerCase();
                const valMsg = document.getElementById('fMsg').value.toLowerCase();
                rows.forEach(row => {
                    const tDate = row.cells[0].innerText.toLowerCase();
                    const tFrom = row.cells[1].innerText.toLowerCase();
                    const tTo = row.cells[2].innerText.toLowerCase();
                    const tMsg = row.cells[3].innerText.toLowerCase();
                    const visible = tDate.includes(valDate) && tFrom.includes(valFrom) && 
                                    tTo.includes(valTo) && tMsg.includes(valMsg);
                    row.style.display = visible ? '' : 'none';
                });
            });
        });
    </script></body></html>"""
    return html_content


def main_kb(user_id):
    uid = str(user_id)
    if db.has_subscription(user_id):
        until_str = db.data["subscriptions"].get(uid, "")
        try:
            until_dt = datetime.fromisoformat(until_str)
            date_fmt = until_dt.strftime("%d.%m %H:%M")
            sub_txt = f"💎 VIP до {date_fmt}"
        except:
            sub_txt = "💎 Подписка (Активна)"
    else:
        sub_txt = "💳 Купить подписку"
    buttons = [
        [InlineKeyboardButton("🔗 Моя ссылка", callback_data="get_link"),
         InlineKeyboardButton("📊 Статистика", callback_data="get_my_stats")],
        [InlineKeyboardButton(sub_txt, callback_data="sub_menu")],
        [InlineKeyboardButton("🆘 Поддержка", url=f"https://t.me/{TECH_BOT_USERNAME}")]
    ]
    if user_id == OWNER_ID:
        buttons.append([InlineKeyboardButton("⚙️ Админ-панель", callback_data="admin_panel")])
    return InlineKeyboardMarkup(buttons)


def admin_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Рассылка", callback_data="admin_broadcast"),
         InlineKeyboardButton("🚫 Бан/Разбан", callback_data="admin_ban_manage")],
        [InlineKeyboardButton("🎁 Изменить VIP", callback_data="admin_give_sub"),
         InlineKeyboardButton("🛡 Защита юзеров", callback_data="admin_protect_manage")],
        [InlineKeyboardButton("👥 Пользователи", callback_data="admin_users_html"),
         InlineKeyboardButton("🔍 Поиск по ID", callback_data="admin_search_id")],
        [InlineKeyboardButton("📜 Все сообщения", callback_data="admin_messages_html")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="back_to_main")]
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id in db.data["banned"]: return
    uid = str(user.id)
    if uid not in db.data["users"]:
        db.data["users"][uid] = {"user_id": user.id, "username": user.username, "full_name": user.full_name,
                                 "first_seen": datetime.now().isoformat(), "messages_sent": 0, "messages_received": 0}
    else:
        db.data["users"][uid]["username"] = user.username
        db.data["users"][uid]["full_name"] = user.full_name
    db.save()
    if context.args:
        try:
            target = int(context.args[0])
            if target != user.id:
                db.data["user_states"][uid] = {"state": "waiting_anon", "target_id": target}
                db.save()
                return await update.message.reply_text("✉️ Введите сообщение (текст или медиа):")
        except:
            pass
    await update.message.reply_text(f"👋 Привет, {user.first_name}!", reply_markup=main_kb(user.id))


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data
    await query.answer()
    if data == "back_to_main":
        db.data["user_states"].pop(str(user_id), None)
        await query.edit_message_text("Выберите действие:", reply_markup=main_kb(user_id))
    elif data == "admin_panel" and user_id == OWNER_ID:
        await query.edit_message_text("🔒 Админ-панель:", reply_markup=admin_kb())
    elif data == "admin_users_html" and user_id == OWNER_ID:
        file_path = "users.html"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(generate_users_html(db.data))
        await query.message.reply_document(document=open(file_path, "rb"), filename="Пользователи.html")
        os.remove(file_path)
    elif data == "admin_messages_html" and user_id == OWNER_ID:
        file_path = "msgs.html"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(generate_messages_html(db.data))
        await query.message.reply_document(document=open(file_path, "rb"), filename="Все_сообщения.html")
        os.remove(file_path)
    elif data == "get_link":
        link = f"https://t.me/{context.bot.username}?start={user_id}"
        await query.edit_message_text(f"🔗 Ваша ссылка для получения сообщений:\n`{link}`", parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup(
                                          [[InlineKeyboardButton("⬅️ Назад", callback_data="back_to_main")]]))
    elif data == "get_my_stats":
        u = db.data["users"].get(str(user_id), {})
        sent = u.get("messages_sent", 0)
        received = u.get("messages_received", 0)
        await query.edit_message_text(f"📊 Ваша статистика:\n✉️ Отправлено: {sent}\n📥 Получено: {received}",
                                      reply_markup=InlineKeyboardMarkup(
                                          [[InlineKeyboardButton("⬅️ Назад", callback_data="back_to_main")]]))
    elif data == "sub_menu":
        if db.has_subscription(user_id):
            received = [m for m in db.data["messages"] if str(m.get('to')) == str(user_id)]
            if not received:
                return await query.edit_message_text("💎 VIP активен. Входящих сообщений пока нет.",
                                                     reply_markup=main_kb(user_id))
            text = "<b>📥 Ваши последние входящие:</b>\n\n"
            buttons = []
            for i, m in enumerate(received[-8:]):
                s_id = m.get('from')
                content = str(m.get('content', '[Медиа]'))
                text += f"{i + 1}. {content}\n"
                buttons.append([InlineKeyboardButton(f"🔎 Кто прислал №{i + 1}?", callback_data=f"reveal_{s_id}")])
            buttons.append([InlineKeyboardButton("⬅️ Назад", callback_data="back_to_main")])
            await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(buttons))
        else:
            await query.edit_message_text(
                f"👑 <b>Подписка на {SUB_DAYS} дней</b>\n\nVIP-статус позволяет видеть, кто прислал вам сообщение.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"🌟 Stars ({STARS_PRICE})", callback_data="buy_stars"),
                     InlineKeyboardButton(f"💳 Рубли ({RUB_PRICE}₽)", callback_data="buy_rub")],
                    [InlineKeyboardButton("⬅️ Назад", callback_data="back_to_main")]
                ]), parse_mode="HTML")
    # <--- ИЗМЕНЕНИЕ: Добавлен обработчик для кнопки "Ответить"
    elif data.startswith("reply_"):
        original_sender_id = data.split("_")[1]
        db.data["user_states"][str(user_id)] = {"state": "waiting_anon_reply", "target_id": original_sender_id}
        db.save()
        await query.edit_message_text(
            "✍️ Введите ваш ответ (текст или медиа).\nОн будет отправлен анонимно.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="back_to_main")]])
        )
    elif data.startswith("reveal_"):
        if not db.has_subscription(user_id):
            await query.message.reply_text(
                "⚠️ Купите VIP, чтобы узнать автора.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 Купить", callback_data="sub_menu")]
                ])
            )
        else:
            sender_id = data.split("_")[1]
            if db.is_protected(int(sender_id)):
                await query.message.reply_text(
                    "🔒 <b>Этот пользователь защищён.</b>\nАвтор сообщения не может быть раскрыт.",
                    parse_mode="HTML"
                )
            else:
                u = db.data["users"].get(sender_id, {})
                await query.message.reply_text(
                    f"👤 <b>Отправитель:</b>\nИмя: {u.get('full_name')}\nЮзер: @{u.get('username')}\nID: <code>{sender_id}</code>",
                    parse_mode="HTML"
                )
    elif data.startswith("admin_") and user_id == OWNER_ID:
        prompts = {
            "admin_broadcast": "📢 Введите текст для рассылки всем пользователям:",
            "admin_ban_manage": "🚫 Введите ID пользователя для Бана/Разбана:",
            "admin_give_sub": "🎁 Введите в формате ID:ВРЕМЯ\n(Например 12345:10s, 12345:5m, 12345:2h, 12345:7d).\nЧтобы забрать - поставьте 0.",
            "admin_search_id": "🔍 Введите ID пользователя, чью историю сообщений хотите увидеть:",
            "admin_protect_manage": ""
        }
        state_map = {
            "admin_broadcast": "waiting_broadcast",
            "admin_ban_manage": "waiting_ban_id",
            "admin_give_sub": "waiting_sub_id",
            "admin_search_id": "waiting_search_id",
            "admin_protect_manage": "waiting_protect_id"
        }
        if data == "admin_protect_manage":
            protected_list = db.get_protected_users()
            text = "🛡 <b>Защищённые пользователи</b>\n\n"
            if protected_list:
                for uid in protected_list:
                    u = db.data["users"].get(str(uid), {})
                    username = u.get('username', 'неизвестно')
                    text += f"• ID: {uid} (@{username})\n"
            else:
                text += "Список пуст.\n"
            text += "\nВведите ID пользователя для добавления/удаления из защищённых:"
            db.data["user_states"][str(user_id)] = {"state": "waiting_protect_id"}
            db.save()
            await query.edit_message_text(
                text,
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("❌ Отмена", callback_data="admin_panel")]
                ])
            )
        elif data in prompts:
            db.data["user_states"][str(user_id)] = {"state": state_map[data]}
            db.save()
            await query.edit_message_text(prompts[data], reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Отмена", callback_data="admin_panel")]]))
    elif data == "buy_stars":
        await context.bot.send_invoice(chat_id=user_id, title="VIP Подписка",
                                       description=f"Доступ к раскрытию авторов на {SUB_DAYS} дн.",
                                       payload=f"sub_{user_id}", provider_token="", currency="XTR",
                                       prices=[LabeledPrice("VIP", STARS_PRICE)])
    elif data == "buy_rub":
        await query.edit_message_text(
            f"💳 <b>Оплата рублями</b>\n\n{REQUISITES}\n\nПосле оплаты отправьте чек администратору: @{TECH_BOT_USERNAME}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("⬅️ Назад", callback_data="sub_menu")]]))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid_s = str(user.id)
    msg = update.message
    state_data = db.data["user_states"].get(uid_s)
    if not state_data: return
    state = state_data.get("state")
    if user.id == OWNER_ID:
        if state == "waiting_sub_id":
            try:
                target_id, time_val = msg.text.split(":")
                new_date = db.add_subscription(target_id, time_val)
                db.data["user_states"].pop(uid_s, None)
                db.save()
                try:
                    if not new_date:
                        await context.bot.send_message(target_id,
                                                       "⚠️ Ваша VIP-подписка была аннулирована администратором.")
                        status_text = "аннулирована"
                    else:
                        date_str = new_date.strftime("%d.%m.%Y %H:%M:%S")
                        await context.bot.send_message(target_id,
                                                       f"💎 Администратор обновил вам VIP-статус!\nДействует до: {date_str}")
                        status_text = f"обновлен (до {date_str})"
                except:
                    status_text = "обновлен (уведомление не доставлено)"
                return await msg.reply_text(f"✅ Для пользователя {target_id} статус {status_text}.",
                                            reply_markup=admin_kb())
            except:
                return await msg.reply_text("Ошибка. Используйте формат ID:ВРЕМЯ (например 12345:10m)")
        elif state == "waiting_broadcast":
            count = 0
            for u in db.data["users"]:
                try:
                    await context.bot.copy_message(u, user.id, msg.message_id)
                    count += 1
                except:
                    pass
            db.data["user_states"].pop(uid_s, None)
            db.save()
            return await msg.reply_text(f"✅ Рассылка завершена. Получили: {count} чел.", reply_markup=admin_kb())
        elif state == "waiting_ban_id":
            try:
                tid = int(msg.text)
                if tid in db.data["banned"]:
                    db.data["banned"].remove(tid)
                    txt = "Разбанен"
                else:
                    db.data["banned"].append(tid)
                    txt = "Забанен"
                db.data["user_states"].pop(uid_s, None)
                db.save()
                return await msg.reply_text(f"✅ Пользователь {tid}: {txt}", reply_markup=admin_kb())
            except:
                return await msg.reply_text("Ошибка. Введите числовой ID.")
        elif state == "waiting_protect_id":
            try:
                target_id = int(msg.text)
                if db.is_protected(target_id):
                    db.remove_protected_user(target_id)
                    action = "удалён из защищённых"
                else:
                    db.add_protected_user(target_id)
                    action = "добавлен в защищённые"
                db.data["user_states"].pop(uid_s, None)
                db.save()
                await msg.reply_text(
                    f"✅ Пользователь {target_id} {action}.",
                    reply_markup=admin_kb()
                )
            except:
                await msg.reply_text("❌ Ошибка. Введите числовой ID пользователя.")

    if state == "waiting_anon":
        target_id = state_data["target_id"]
        try:
            # <--- ИЗМЕНЕНИЕ: Добавлена кнопка "Ответить" к исходному сообщению
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("💬 Ответить", callback_data=f"reply_{user.id}"),
                    InlineKeyboardButton("🔍 Кто это?", callback_data=f"reveal_{user.id}")
                ]
            ])
            if msg.text:
                await context.bot.send_message(target_id, f"✉️ <b>Новое анонимное сообщение!</b>\n\n{msg.text}",
                                               reply_markup=kb, parse_mode="HTML")
            else:
                await context.bot.copy_message(target_id, user.id, msg.message_id,
                                               caption="✉️ <b>Новое анонимное сообщение!</b>", reply_markup=kb,
                                               parse_mode="HTML")
            db.data["messages"].append({"from": user.id, "to": target_id, "date": datetime.now().isoformat(),
                                        "content": msg.text or "[Медиа]"})
            db.data["users"][uid_s]["messages_sent"] += 1
            if str(target_id) in db.data["users"]:
                db.data["users"][str(target_id)]["messages_received"] += 1
            db.data["user_states"].pop(uid_s, None)
            db.save()
            await msg.reply_text("✅ Ваше сообщение успешно доставлено!", reply_markup=main_kb(user.id))
        except:
            await msg.reply_text("❌ Не удалось доставить сообщение. Возможно, пользователь заблокировал бота.")

    # <--- ИЗМЕНЕНИЕ: Добавлен новый блок для обработки анонимных ответов
    elif state == "waiting_anon_reply":
        target_id = state_data["target_id"]
        try:
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("💬 Ответить", callback_data=f"reply_{user.id}"),
                    InlineKeyboardButton("🔍 Кто это?", callback_data=f"reveal_{user.id}")
                ]
            ])
            caption = "✉️ <b>Вам пришел анонимный ответ!</b>"
            if msg.text:
                await context.bot.send_message(target_id, f"{caption}\n\n{msg.text}",
                                               reply_markup=kb, parse_mode="HTML")
            else:
                await context.bot.copy_message(target_id, user.id, msg.message_id,
                                               caption=caption, reply_markup=kb,
                                               parse_mode="HTML")
            db.data["messages"].append({"from": user.id, "to": target_id, "date": datetime.now().isoformat(),
                                        "content": msg.text or "[Медиа]"})
            db.data["users"][uid_s]["messages_sent"] += 1
            if str(target_id) in db.data["users"]:
                db.data["users"][str(target_id)]["messages_received"] += 1
            db.data["user_states"].pop(uid_s, None)
            db.save()
            await msg.reply_text("✅ Ваш ответ успешно доставлен!", reply_markup=main_kb(user.id))
        except Exception as e:
            logger.error(f"Failed to send reply to {target_id}: {e}")
            await msg.reply_text("❌ Не удалось доставить ответ. Возможно, пользователь заблокировал бота.")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.job_queue.run_repeating(check_subscriptions_task, interval=10, first=10)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(PreCheckoutQueryHandler(lambda u, c: u.pre_checkout_query.answer(ok=True)))
    app.add_handler(
        MessageHandler(filters.SUCCESSFUL_PAYMENT,
                       lambda u, c: db.add_subscription(u.effective_user.id, f"{SUB_DAYS}d")))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))
    app.run_polling()


if __name__ == '__main__': main()
