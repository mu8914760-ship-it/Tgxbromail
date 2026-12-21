import telebot
from telebot import types
import requests
import random
import string
import time

# ================= CONFIGURATION =================
BOT_TOKEN = "9293287433:AAF0MPkFPObfO26vJVHM6wPcEjRiiESZ5VU"  # Apna bot token yahan daalein
# =================================================

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
BASE_URL = "https://api.mail.tm"

# In-memory session store: {chat_id: {"email": str, "token": str, "id": str}}
user_sessions = {}

def get_random_string(length=8):
    letters = string.ascii_lowercase + string.digits
    return "".join(random.choice(letters) for _ in range(length))

def create_temp_account():
    """Generates a real active temporary email using Mail.tm."""
    try:
        # Step 1: Available domain fetch karna
        domains_resp = requests.get(f"{BASE_URL}/domains", timeout=10)
        if domains_resp.status_code != 200:
            return None, None, None
        
        domain = domains_resp.json()["hydra:member"][0]["domain"]
        username = get_random_string(10)
        email = f"{username}@{domain}"
        password = get_random_string(12)

        # Step 2: Account register karna
        reg_payload = {"address": email, "password": password}
        reg_resp = requests.post(f"{BASE_URL}/accounts", json=reg_payload, timeout=10)
        if reg_resp.status_code not in [200, 201]:
            return None, None, None

        # Step 3: Auth token generate karna
        auth_resp = requests.post(f"{BASE_URL}/token", json=reg_payload, timeout=10)
        if auth_resp.status_code != 200:
            return None, None, None

        token = auth_resp.json().get("token")
        account_id = reg_resp.json().get("id")
        return email, token, account_id
    except Exception:
        return None, None, None

def fetch_messages(token):
    """Fetches inbox messages from the temporary account."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        resp = requests.get(f"{BASE_URL}/messages", headers=headers, timeout=10)
        if resp.status_code == 200:
            return resp.json().get("hydra:member", [])
    except Exception:
        pass
    return []

def get_message_detail(token, msg_id):
    """Fetches full content of an email message."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        resp = requests.get(f"{BASE_URL}/messages/{msg_id}", headers=headers, timeout=10)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None

def main_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    btn_gen = types.InlineKeyboardButton("⚡ New Email", callback_data="gen_email")
    btn_inbox = types.InlineKeyboardButton("📬 Refresh Inbox", callback_data="check_inbox")
    btn_del = types.InlineKeyboardButton("🗑 Delete Session", callback_data="del_email")
    markup.add(btn_gen, btn_inbox)
    markup.add(btn_del)
    return markup

@bot.message_handler(commands=['start'])
def start_handler(message):
    welcome_msg = (
        "🛡 <b>Disposable Temp Mail Engine</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "Apne personal email ko spam aur leaks se bachayein. Instant temporary inbox generate karein "
        "aur OTP / verification codes direct yahan receive karein.\n\n"
        "▫️ <b>Instant Generation:</b> Ek tap me functional email\n"
        "▫️ <b>Live OTP Reception:</b> Real-time inbox tracking\n"
        "▫️ <b>Full Privacy:</b> Session end hote hi complete purge\n\n"
        "Niche diye buttons se manage karein 👇"
    )
    bot.send_message(message.chat.id, welcome_msg, reply_markup=main_keyboard())

@bot.callback_query_handler(func=lambda call: True)
def callback_router(call):
    chat_id = call.message.chat.id

    if call.data == "gen_email":
        bot.answer_callback_query(call.id, "Generating fresh mailbox...")
        email, token, acc_id = create_temp_account()

        if email and token:
            user_sessions[chat_id] = {
                "email": email,
                "token": token,
                "seen_ids": set()
            }
            msg = (
                "🎉 <b>New Inbox Activated</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"📧 <b>Your Address:</b>\n<code>{email}</code>\n\n"
                "<i>(Tap email to copy directly)</i>\n\n"
                "Is email ko kisi bhi website par use karein aur OTP ke liye "
                "<b>Refresh Inbox</b> par tap karein."
            )
            bot.edit_message_text(msg, chat_id, call.message.message_id, reply_markup=main_keyboard())
        else:
            bot.send_message(chat_id, "⚠️ Service busy hai, 5 seconds baad dobara try karein.")

    elif call.data == "check_inbox":
        session = user_sessions.get(chat_id)
        if not session:
            bot.answer_callback_query(call.id, "Pehle ek email generate karein!", show_alert=True)
            return

        bot.answer_callback_query(call.id, "Checking server for incoming mails...")
        messages = fetch_messages(session["token"])

        if not messages:
            bot.send_message(
                chat_id, 
                f"📭 <b>Inbox Empty!</b>\nEmail: <code>{session['email']}</code>\n\nAbhi tak koi message receive nahi hua."
            )
            return

        new_found = False
        for m in messages:
            m_id = m.get("id")
            if m_id not in session["seen_ids"]:
                session["seen_ids"].add(m_id)
                new_found = True
                
                details = get_message_detail(session["token"], m_id)
                sender = details.get("from", {}).get("address", "Unknown Sender")
                subject = details.get("subject", "No Subject")
                body = details.get("text", "No Body Text Found").strip()
                
                # Truncate large body
                if len(body) > 1200:
                    body = body[:1200] + "... [Trimmed]"

                inbox_msg = (
                    "📩 <b>New Mail Received!</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>From:</b> <code>{sender}</code>\n"
                    f"📌 <b>Subject:</b> <b>{subject}</b>\n\n"
                    f"📝 <b>Content / OTP:</b>\n"
                    f"<code>{body}</code>"
                )
                bot.send_message(chat_id, inbox_msg)

        if not new_found:
            bot.send_message(chat_id, "ℹ️ Koi naya mail nahi aaya hai. Purane mails already deliver ho chuke hain.")

    elif call.data == "del_email":
        if chat_id in user_sessions:
            del user_sessions[chat_id]
            bot.answer_callback_query(call.id, "Session wiped out!", show_alert=True)
            bot.edit_message_text(
                "🗑 <b>Mailbox destroyed successfully.</b>\nNaya address create karne ke liye button press karein.",
                chat_id,
                call.message.message_id,
                reply_markup=main_keyboard()
            )
        else:
            bot.answer_callback_query(call.id, "Koi active mailbox nahi tha.")

if __name__ == "__main__":
    print("Disposable Mail Bot is up and running...")
    bot.infinity_polling(skip_pending=True)
