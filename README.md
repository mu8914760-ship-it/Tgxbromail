# Temporary Mail Telegram Bot — Render

## Files
- `bot.py` — Telegram bot
- `requirements.txt` — Python dependencies
- `render.yaml` — Render Background Worker configuration

## Deploy on Render
1. Upload these files to a GitHub repository.
2. In Render, choose **New → Blueprint** and connect the repository.
   Alternatively, create a **Background Worker** manually.
3. Use:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `python bot.py`
4. Add the environment variable `BOT_TOKEN` with your Telegram bot token.
5. Deploy.

## Important security note
The token that was present in the previously uploaded `bot.py` should be considered exposed.
Revoke/regenerate it with BotFather, then put the new token in Render's `BOT_TOKEN`
environment variable. Do not put the token in source code or commit it to GitHub.

## Runtime note
This bot keeps mailbox session details in memory. Sessions are lost when Render restarts
or redeploys the worker. This package does not claim durable session storage.
