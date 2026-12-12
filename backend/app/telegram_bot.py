"""Minimal Telegram long-polling responder for the Kripto Asistanı MVP.

This process only answers basic informational commands. It does not trade,
connect to an exchange, or provide market signals.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API_TIMEOUT_SECONDS = 40


class TelegramAPIError(RuntimeError):
    def __init__(self, status: int | None, description: str):
        self.status = status
        self.description = description
        super().__init__(f"Telegram API error ({status}): {description}")


def api_call(method: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    if not TOKEN:
        raise TelegramAPIError(None, "TELEGRAM_BOT_TOKEN is not configured")

    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    payload = None
    headers = {}
    if data is not None:
        payload = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=payload, headers=headers)

    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            error_body = json.loads(exc.read().decode("utf-8", "replace"))
            description = str(error_body.get("description", "Telegram request failed"))
        except Exception:
            description = "Telegram request failed"
        # Never emit the request URL, which contains the bot token.
        raise TelegramAPIError(exc.code, description) from None
    except urllib.error.URLError as exc:
        raise ConnectionError("Could not reach the Telegram API") from exc

    if not result.get("ok"):
        raise TelegramAPIError(None, "Telegram returned an unsuccessful response")
    return result


def help_text() -> str:
    return (
        "Kripto Asistanı başlangıç botu çalışıyor.\n\n"
        "Komutlar:\n"
        "/start — Başlangıç\n"
        "/help — Yardım\n"
        "/status — Bot ve özellik durumu\n"
        "/profit — Kâr verisi durumu\n"
        "/stop — İşlem motoru durumu\n"
        "/cancel_open_order — Açık emir durumu\n\n"
        "Not: Piyasa analizi, sinyal üretimi ve Bitget işlemleri henüz bu sürümde etkin değil."
    )


def response_for(text: str) -> str:
    raw = text.strip()
    first = raw.split(maxsplit=1)[0] if raw else ""
    command = first.split("@", maxsplit=1)[0].lower()

    if command in ("/start", "/help"):
        return help_text()
    if command == "/status":
        return (
            "Telegram dinleyicisi aktif ve mesajlara yanıt veriyor.\n"
            "Borsa bağlantısı: yok.\n"
            "Canlı işlem: kapalı; bu bot emir göndermez.\n"
            "Piyasa analizi ve haber taraması: henüz etkin değil.\n\n"
            "Komutlar için /help yazın."
        )
    if command == "/profit":
        return "Henüz işlem kaydı veya kâr/zarar hesaplayıcısı bağlı değil; bu nedenle kâr verisi bulunmuyor."
    if command == "/stop":
        return "Aktif bir işlem motoru veya canlı emir bulunmuyor. Gerçek işlemler bu sürümde kapalıdır."
    if command == "/cancel_open_order":
        return "Borsaya bağlı açık emir bulunmuyor; bu bot şu anda emir gönderemez veya iptal edemez."
    if command.startswith("/"):
        return "Bu komut henüz desteklenmiyor. Kullanılabilir komutlar için /help yazın."
    return (
        "Mesajınızı aldım. Bu ilk sürüm yalnızca temel Telegram komutlarını yanıtlıyor; "
        "piyasa analizi ve sohbet özellikleri henüz etkin değil. Komutlar için /help yazın."
    )


def process_update(update: dict[str, Any], bot_username: str) -> None:
    message = update.get("message") or update.get("edited_message")
    if not message:
        return
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = message.get("text")
    if chat_id is None or not isinstance(text, str):
        return

    reply = response_for(text)
    api_call("sendMessage", {"chat_id": str(chat_id), "text": reply})


def main() -> int:
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing; listener was not started.", file=sys.stderr)
        return 1

    try:
        me = api_call("getMe").get("result", {})
        bot_username = me.get("username")
        if not bot_username:
            print("Telegram did not return a bot username; listener was not started.", file=sys.stderr)
            return 1

        webhook_info = api_call("getWebhookInfo").get("result", {})
        if webhook_info.get("url"):
            print("A Telegram webhook is configured. Remove it before using this polling listener.", file=sys.stderr)
            return 1

        commands = [
            {"command": "start", "description": "Botu başlat ve bilgi al"},
            {"command": "help", "description": "Komutları ve kapsamı göster"},
            {"command": "status", "description": "Botun çalışma durumunu göster"},
            {"command": "profit", "description": "Kâr verisi durumunu göster"},
            {"command": "stop", "description": "İşlem motoru durumunu göster"},
            {"command": "cancel_open_order", "description": "Açık emir durumunu göster"},
        ]
        try:
            api_call("setMyCommands", {"commands": json.dumps(commands, ensure_ascii=False)})
        except (TelegramAPIError, ConnectionError):
            print("Could not update the Telegram command menu; message listening will continue.", flush=True)

        print(f"Listening for Telegram messages as @{bot_username}.", flush=True)
        offset: int | None = None
        backoff = 2

        while True:
            params: dict[str, Any] = {"timeout": 30, "allowed_updates": json.dumps(["message"])}
            if offset is not None:
                params["offset"] = offset
            try:
                updates = api_call("getUpdates", params).get("result", [])
                backoff = 2
                for update in updates:
                    try:
                        process_update(update, bot_username)
                    except (TelegramAPIError, ConnectionError) as exc:
                        # Do not log update/chat IDs or any credentials.
                        print(f"Reply failed ({type(exc).__name__}); will retry pending update.", file=sys.stderr, flush=True)
                        time.sleep(backoff)
                        backoff = min(backoff * 2, 60)
                        break
                    else:
                        offset = int(update["update_id"]) + 1
            except TelegramAPIError as exc:
                if exc.status == 409:
                    print(
                        "Telegram reports another polling listener is active for this bot. "
                        "Stop the other listener, then restart this workflow.",
                        file=sys.stderr,
                        flush=True,
                    )
                    return 1
                if exc.status in (401, 403):
                    print("Telegram rejected the bot credentials or permissions; token was not printed.", file=sys.stderr, flush=True)
                    return 1
                print(f"Telegram API error ({exc.status}); retrying without logging secrets.", file=sys.stderr, flush=True)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
            except ConnectionError:
                print("Telegram connection interrupted; retrying.", file=sys.stderr, flush=True)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
    except TelegramAPIError as exc:
        if exc.status in (401, 403):
            print("Telegram rejected the bot token; token was not printed.", file=sys.stderr)
        else:
            print(f"Telegram startup failed ({exc.status}); no credentials were printed.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Telegram listener stopped.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
