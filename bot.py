import html
import logging
import os
import random
import string
import time

import requests
import telebot
from telebot import types

# Configure BOT_TOKEN in Render -> Environment. Never commit the token.
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BASE_URL = "https://api.mail.tm"
HTTP_TIMEOUT = 15
MAX_BODY_LENGTH = 1200

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("temp-mail-bot")

if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN is missing. Add it under Render → Environment Variables."
    )

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# In-memory sessions are cleared whenever the Render worker restarts.
# Do not treat this as durable storage.
user_sessions = {}


def get_random_string(length=10):
    alphabet = string.ascii_lowercase + string.digits
    return "".join(random.choice(alphabet) for _ in range(length))


def api_get(path, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.get(
        f"{BASE_URL}{path}", headers=headers, timeout=HTTP_TIMEOUT
    )
    response.raise_for_status()
    return response.json()


def create_temp_account():
    """Create a mailbox using the Mail.tm API."""
    try:
        domains_data = api_get("/domains")
        domains = domains_data.get("hydra:member", [])
        if not domains:
            logger.warning("Mail.tm returned no available domains.")
            return None

        domain = domains[0].get("domain")
        if not domain:
            logger.warning("Mail.tm domain response was missing a domain.")
            return None

        email = f"{get_random_string()}@{domain}"
        password = get_random_string(16)
        payload = {"address": email, "password": password}

        account_response = requests.post(
            f"{BASE_URL}/accounts", json=payload, timeout=HTTP_TIMEOUT
        )
        account_response.raise_for_status()

        token_response = requests.post(
            f"{BASE_URL}/token", json=payload, timeout=HTTP_TIMEOUT
        )
        token_response.raise_for_status()

        token = token_response.json().get("token")
        if not token:
            logger.warning("Mail.tm did not return an authentication token.")
            return None

        return {"email": email, "token": token, "seen_ids": set()}
    except requests.RequestException:
        logger.exception("Could not create a Mail.tm mailbox.")
    except (ValueError, KeyError, TypeError):
        logger.exception("Unexpected Mail.tm response while creating mailbox.")
    return None


def fetch_messages(token):
    try:
        data = api_get("/messages", token=token)
        return data.get("hydra:member", [])
    except requests.RequestException:
        logger.exception("Could not fetch inbox messages.")
    except (ValueError, TypeError):
        logger.exception("Unexpected inbox response.")
    return []


def get_message_detail(token, message_id):
    try:
        return api_get(f"/messages/{message_id}", token=token)
    except requests.RequestException:
        logger.exception("Could not fetch message details.")
    except (ValueError, TypeError):
        logger.exception("Unexpected message detail response.")
    return None


def main_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⚡ New Email", callback_data="gen_email"),
        types.InlineKeyboardButton("📬 Refresh Inbox", callback_data="check_inbox"),
    )
    markup.add(
        types.InlineKeyboardButton("🗑 Delete Session", callback_data="del_email")
    )
    return markup


@bot.message_handler(commands=["start", "help"])
def start_handler(message):
    welcome_msg = (
        "🛡 <b>Disposable Temp Mail</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "Create a temporary inbox and check incoming messages here.\n\n"
        "▫️ <b>New Email:</b> Generate a mailbox\n"
        "▫️ <b>Refresh Inbox:</b> Check for new messages\n"
        "▫️ <b>Delete Session:</b> Remove this bot's saved session\n\n"
        "Use the buttons below to continue 👇"
    )
    bot.send_message(message.chat.id, welcome_msg, reply_markup=main_keyboard())


@bot.callback_query_handler(func=lambda call: call.data in {
    "gen_email", "check_inbox", "del_email"
})
def callback_router(call):
    chat_id = call.message.chat.id

    if call.data == "gen_email":
        bot.answer_callback_query(call.id, "Generating mailbox…")
        session = create_temp_account()

        if not session:
            bot.send_message(
                chat_id,
                "⚠️ Mail service is temporarily unavailable. Please try again later.",
                reply_markup=main_keyboard(),
            )
            return

        user_sessions[chat_id] = session
        email = html.escape(session["email"])
        msg = (
            "🎉 <b>New Inbox Activated</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            f"📧 <b>Your Address:</b>\n<code>{email}</code>\n\n"
            "Use this address where appropriate, then tap "
            "<b>Refresh Inbox</b> to check for incoming messages."
        )
        try:
            bot.edit_message_text(
                msg, chat_id, call.message.message_id,
                reply_markup=main_keyboard()
            )
        except telebot.apihelper.ApiTelegramException:
            bot.send_message(chat_id, msg, reply_markup=main_keyboard())

    elif call.data == "check_inbox":
        session = user_sessions.get(chat_id)
        if not session:
            bot.answer_callback_query(
                call.id, "Generate an email first.", show_alert=True
            )
            return

        bot.answer_callback_query(call.id, "Checking inbox…")
        messages = fetch_messages(session["token"])
        new_found = False

        for item in messages:
            message_id = item.get("id")
            if not message_id or message_id in session["seen_ids"]:
                continue

            details = get_message_detail(session["token"], message_id)
            if not details:
                continue

            session["seen_ids"].add(message_id)
            new_found = True

            sender = html.escape(
                (details.get("from") or {}).get("address", "Unknown sender")
            )
            subject = html.escape(details.get("subject") or "No subject")
            body = details.get("text") or "No text content found"
            body = html.escape(body.strip()[:MAX_BODY_LENGTH])

            inbox_msg = (
                "📩 <b>New Mail Received</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>From:</b> <code>{sender}</code>\n"
                f"📌 <b>Subject:</b> {subject}\n\n"
                f"📝 <b>Content:</b>\n<pre>{body}</pre>"
            )
            bot.send_message(chat_id, inbox_msg)

        if not new_found:
            email = html.escape(session["email"])
            bot.send_message(
                chat_id,
                "📭 <b>No new messages.</b>\n"
                f"Email: <code>{email}</code>",
                reply_markup=main_keyboard(),
            )

    elif call.data == "del_email":
        if user_sessions.pop(chat_id, None) is not None:
            bot.answer_callback_query(call.id, "Session removed.", show_alert=True)
            bot.edit_message_text(
                "🗑 <b>Bot session removed.</b>\n"
                "Create a new address using the button below.",
                chat_id,
                call.message.message_id,
                reply_markup=main_keyboard(),
            )
        else:
            bot.answer_callback_query(call.id, "There is no active session.")


def main():
    logger.info("Telegram bot starting.")
    # Avoid accumulating stale updates after a worker restart.
    while True:
        try:
            bot.infinity_polling(
                timeout=30,
                long_polling_timeout=30,
                skip_pending=True,
                restart_on_change=False,
            )
        except Exception:
            logger.exception("Polling stopped unexpectedly; retrying shortly.")
            time.sleep(5)


if __name__ == "__main__":
    main()
