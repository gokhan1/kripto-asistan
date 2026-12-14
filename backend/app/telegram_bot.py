"""Telegram long-polling responder for the Kripto Asistanı MVP.

The bot provides read-only prices, technical signals, and RSS headlines. It
does not connect a user's exchange account or place trades.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

try:
    from . import market_intelligence
except ImportError:  # Supports direct execution by the GitHub Actions workflow.
    import market_intelligence

fetch_market_candles = market_intelligence.fetch_market_candles
analyze_candles = market_intelligence.analyze_candles
render_signal = market_intelligence.render_signal
fetch_airdrop_articles = market_intelligence.fetch_airdrop_articles
render_airdrop_news = market_intelligence.render_airdrop_news
MarketDataUnavailable = market_intelligence.MarketDataUnavailable
NewsUnavailable = market_intelligence.NewsUnavailable

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
AUTO_SCAN_CHAT_ID = os.environ.get("KRIPTO_ASISTANI_TELEGRAM_CHAT_ID", "").strip()
STATE_PATH = os.environ.get("BOT_STATE_PATH", "/tmp/kripto-asistani-telegram-state.sqlite3")
API_TIMEOUT_SECONDS = 40
_ACTIVE_MARKET_SCANS: set[str] = set()
_ACTIVE_MARKET_SCANS_LOCK = threading.Lock()

LANGUAGES = {
    "tr": "Türkçe",
    "en": "English",
    "es": "Español",
    "de": "Deutsch",
    "ru": "Русский",
    "ar": "العربية",
}

TEXT = {
    "tr": {
        "help": "Kripto Asistanı botu çalışıyor.\n\nKomutlar:\n/start — Başlangıç\n/help — Yardım\n/language — Dil seç\n/status — Bot ve özellik durumu\n/profit — Kâr verisi durumu\n/stop — İşlem motoru durumu\n/cancel_open_order — Açık emir durumu\n\nSinyaller teknik gösterge temellidir; emir gönderimi ve gerçek işlem kapalıdır.",
        "choose_language": "Bu sohbet için dili seçin:",
        "language_saved": "Dil {language} olarak ayarlandı. Bu sohbetteki bot yanıtları seçilen dilde devam edecek.",
        "unknown_language": "Bu dil desteklenmiyor. Desteklenen diller: Türkçe, English, Español, Deutsch, Русский, العربية. /language yazıp listeden seçin.",
        "status": "Telegram dinleyicisi aktif ve mesajlara yanıt veriyor.\nBorsa hesap bağlantısı: yok.\nCanlı işlem: kapalı; bu bot emir göndermez.\nBitget/MEXC Spot sinyalleri ve son 90 günün airdrop haberleri komutla kullanılabilir.\n\nKomutlar için /help yazın.",
        "profit": "Henüz işlem kaydı veya kâr/zarar hesaplayıcısı bağlı değil; bu nedenle kâr verisi bulunmuyor.",
        "stop": "Aktif bir işlem motoru veya canlı emir bulunmuyor. Gerçek işlemler bu sürümde kapalıdır.",
        "cancel": "Borsaya bağlı açık emir bulunmuyor; bu bot şu anda emir gönderemez veya iptal edemez.",
        "unknown_command": "Bu komut henüz desteklenmiyor. Kullanılabilir komutlar için /help yazın.",
        "generic": "Mesajınızı aldım. Serbest biçimli yapay zekâ sohbeti bu sürümde etkin değil. Kullanılabilir komutlar için /help yazın.",
        "callback_ack": "Dil güncellendi",
    },
    "en": {
        "help": "The Kripto Asistanı bot is running.\n\nCommands:\n/start — Start\n/help — Help\n/language — Choose language\n/status — Bot and feature status\n/profit — Profit data status\n/stop — Trading engine status\n/cancel_open_order — Open order status\n\nSignals use technical indicators; order placement and live trading are disabled.",
        "choose_language": "Choose the language for this chat:",
        "language_saved": "Language set to {language}. Bot replies in this chat will continue in the selected language.",
        "unknown_language": "That language is not supported. Available: Türkçe, English, Español, Deutsch, Русский, العربية. Send /language and choose from the list.",
        "status": "Telegram listener is active and replying.\nExchange account connection: none.\nLive trading: off; this bot does not place orders.\nBitget/MEXC Spot signals and airdrop news from the last 90 days are available on demand.\n\nSend /help for commands.",
        "profit": "No trade ledger or profit/loss calculator is connected yet, so profit data is unavailable.",
        "stop": "There is no active trading engine or live order. Real trading is disabled in this version.",
        "cancel": "No exchange order is connected; this bot cannot place or cancel orders at this time.",
        "unknown_command": "That command is not supported yet. Send /help for available commands.",
        "generic": "I received your message. Open-ended AI chat is not enabled in this version. Send /help for available commands.",
        "callback_ack": "Language updated",
    },
    "es": {
        "help": "El bot de Kripto Asistanı está funcionando.\n\nComandos:\n/start — Inicio\n/help — Ayuda\n/language — Elegir idioma\n/status — Estado del bot y funciones\n/profit — Estado de los datos de ganancias\n/stop — Estado del motor de operaciones\n/cancel_open_order — Estado de órdenes abiertas\n\nLas señales usan indicadores técnicos; las órdenes y operaciones reales están desactivadas.",
        "choose_language": "Elige el idioma de este chat:",
        "language_saved": "Idioma configurado en {language}. Las respuestas del bot en este chat continuarán en el idioma seleccionado.",
        "unknown_language": "Ese idioma no está disponible. Opciones: Türkçe, English, Español, Deutsch, Русский, العربية. Envía /language y elige de la lista.",
        "status": "El listener de Telegram está activo y responde.\nConexión de cuenta de exchange: ninguna.\nOperaciones reales: desactivadas; este bot no envía órdenes.\nHay señales Spot de Bitget/MEXC y noticias de airdrops de los últimos 90 días disponibles bajo demanda.\n\nEnvía /help para ver los comandos.",
        "profit": "Aún no hay un registro de operaciones ni una calculadora de pérdidas y ganancias conectados; no hay datos de beneficio.",
        "stop": "No hay ningún motor de operaciones activo ni órdenes reales. Las operaciones reales están desactivadas en esta versión.",
        "cancel": "No hay órdenes conectadas a un exchange; este bot no puede enviar ni cancelar órdenes por ahora.",
        "unknown_command": "Ese comando aún no está disponible. Envía /help para ver los comandos.",
        "generic": "He recibido tu mensaje. El chat abierto con IA no está habilitado en esta versión. Envía /help para ver los comandos disponibles.",
        "callback_ack": "Idioma actualizado",
    },
    "de": {
        "help": "Der Kripto-Asistanı-Bot läuft.\n\nBefehle:\n/start — Start\n/help — Hilfe\n/language — Sprache wählen\n/status — Bot- und Funktionsstatus\n/profit — Status der Gewinndaten\n/stop — Status der Handelsfunktion\n/cancel_open_order — Status offener Orders\n\nSignale beruhen auf Indikatoren; Orders und Live-Handel sind deaktiviert.",
        "choose_language": "Wähle die Sprache für diesen Chat:",
        "language_saved": "Sprache auf {language} eingestellt. Bot-Antworten in diesem Chat werden in der gewählten Sprache fortgesetzt.",
        "unknown_language": "Diese Sprache wird nicht unterstützt. Verfügbar: Türkçe, English, Español, Deutsch, Русский, العربية. Sende /language und wähle aus der Liste.",
        "status": "Der Telegram-Listener ist aktiv und antwortet.\nBörsenkonto nicht verbunden.\nLive-Handel: deaktiviert; dieser Bot sendet keine Orders.\nBitget/MEXC-Spot-Signale und Airdrop-Nachrichten der letzten 90 Tage sind auf Anfrage verfügbar.\n\nSende /help für Befehle.",
        "profit": "Es ist noch kein Handelsbuch und kein Gewinn-/Verlustrechner verbunden; daher sind keine Gewinndaten verfügbar.",
        "stop": "Es gibt keine aktive Handelsfunktion und keine Live-Order. Echter Handel ist in dieser Version deaktiviert.",
        "cancel": "Es ist keine Börsenorder verbunden; dieser Bot kann derzeit keine Orders senden oder stornieren.",
        "unknown_command": "Dieser Befehl wird noch nicht unterstützt. Sende /help für verfügbare Befehle.",
        "generic": "Ich habe deine Nachricht erhalten. Freier KI-Chat ist in dieser Version nicht aktiviert. Sende /help für verfügbare Befehle.",
        "callback_ack": "Sprache aktualisiert",
    },
    "ru": {
        "help": "Бот Kripto Asistanı работает.\n\nКоманды:\n/start — Начало\n/help — Помощь\n/language — Выбрать язык\n/status — Состояние бота и функций\n/profit — Данные о прибыли\n/stop — Состояние торгового движка\n/cancel_open_order — Состояние открытых ордеров\n\nСигналы основаны на индикаторах; отправка ордеров и реальная торговля отключены.",
        "choose_language": "Выберите язык для этого чата:",
        "language_saved": "Язык установлен: {language}. Ответы бота в этом чате будут продолжаться на выбранном языке.",
        "unknown_language": "Этот язык не поддерживается. Доступны: Türkçe, English, Español, Deutsch, Русский, العربية. Отправьте /language и выберите язык из списка.",
        "status": "Слушатель Telegram активен и отвечает.\nАккаунт биржи не подключён.\nРеальная торговля выключена; бот не отправляет ордера.\nSpot-сигналы Bitget/MEXC и новости об airdrop за последние 90 дней доступны по запросу.\n\nОтправьте /help для списка команд.",
        "profit": "Журнал сделок и калькулятор прибыли/убытка пока не подключены; данных о прибыли нет.",
        "stop": "Активного торгового движка или реальных ордеров нет. Реальная торговля в этой версии отключена.",
        "cancel": "Ордера на бирже не подключены; сейчас бот не может размещать или отменять ордера.",
        "unknown_command": "Эта команда пока не поддерживается. Отправьте /help для списка доступных команд.",
        "generic": "Я получил ваше сообщение. Свободный ИИ-чат в этой версии не включён. Отправьте /help для списка команд.",
        "callback_ack": "Язык обновлён",
    },
    "ar": {
        "help": "بوت Kripto Asistanı يعمل.\n\nالأوامر:\n/start — بدء\n/help — المساعدة\n/language — اختيار اللغة\n/status — حالة البوت والميزات\n/profit — حالة بيانات الأرباح\n/stop — حالة محرك التداول\n/cancel_open_order — حالة الأوامر المفتوحة\n\nالإشارات مبنية على مؤشرات فنية؛ إرسال الأوامر والتداول الحقيقي معطّلان.",
        "choose_language": "اختر لغة هذه المحادثة:",
        "language_saved": "تم ضبط اللغة على {language}. ستستمر ردود البوت في هذه المحادثة باللغة المحددة.",
        "unknown_language": "هذه اللغة غير مدعومة. اللغات المتاحة: Türkçe, English, Español, Deutsch, Русский, العربية. أرسل /language واختر من القائمة.",
        "status": "مستمع Telegram نشط ويرد على الرسائل.\nحساب البورصة غير متصل.\nالتداول الحقيقي متوقف؛ هذا البوت لا يرسل أوامر.\nإشارات Bitget/MEXC Spot وأخبار الإسقاطات لآخر 90 يوماً متاحة عند الطلب.\n\nأرسل /help لعرض الأوامر.",
        "profit": "لم يتم ربط سجل تداول أو حاسبة ربح/خسارة بعد؛ لذلك لا تتوفر بيانات الأرباح.",
        "stop": "لا يوجد محرك تداول نشط أو أوامر حقيقية. التداول الحقيقي معطّل في هذا الإصدار.",
        "cancel": "لا توجد أوامر مرتبطة ببورصة؛ لا يستطيع هذا البوت حالياً إرسال الأوامر أو إلغاءها.",
        "unknown_command": "هذا الأمر غير مدعوم بعد. أرسل /help لعرض الأوامر المتاحة.",
        "generic": "وصلتني رسالتك. المحادثة المفتوحة بالذكاء الاصطناعي غير مفعّلة في هذا الإصدار. أرسل /help لعرض الأوامر المتاحة.",
        "callback_ack": "تم تحديث اللغة",
    },
}

DATA_TEXT = {
    "tr": {
        "commands": "/price [coin] — Bitget Spot fiyatı\n/market — BTC, ETH ve SOL özeti\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — coin yoksa tüm piyasayı tara; /signal BTC ayrıntı verir\n/airdrops — son 90 günün airdrop haberleri ve katılım keşif bağlantısı",
        "signal_usage": "Kullanım: /signal veya /signal all (tüm aktif USDT Spot paritelerini tara), /signal mexc (tek borsa), /signal BTC (tek coin ayrıntısı), /signal BTC 1w. Tarama API hız sınırları nedeniyle uzun sürebilir.",
        "airdrops_usage": "Kullanım: /airdrops. Son 90 gün içindeki haberler ve açıkça etiketlenmiş keşif bağlantısı gösterilir.",
        "price_usage": "Kullanım: /price BTC veya /price BTCUSDT. Varsayılan parite BTCUSDT.",
        "price_not_found": "{symbol} için Bitget Spot paritesi bulunamadı.",
        "price_unavailable": "Bitget Spot fiyat verisine şu anda ulaşılamıyor.",
        "price_result": "Bitget Spot | {symbol}\nSon fiyat: {last}\n24s değişim: {change}\n24s yüksek/düşük: {high} / {low}\n24s hacim (USDT): {volume}\nVeri zamanı: {time} UTC",
        "market_header": "Bitget Spot canlı piyasa özeti\nVeri zamanı: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24s)",
        "market_unavailable": "Bitget Spot piyasa verisi şu anda alınamıyor.",
        "prices_available": "Fiyat: /price veya /market. Piyasa taraması: /signal. Tek coin: /signal BTC. Aralık/borsa seçimi: /signal all mexc 4h. Airdrop haberleri: /airdrops (90 gün).",
    },
    "en": {
        "commands": "/price [coin] — Bitget Spot price\n/market — BTC, ETH, and SOL snapshot\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — scans market without a coin; /signal BTC shows details\n/airdrops — 90-day airdrop news and a discovery link",
        "signal_usage": "Usage: /signal or /signal all scans active USDT Spot pairs; /signal mexc scans one venue; /signal BTC shows one pair in detail. API-safe full scans may take a while.",
        "airdrops_usage": "Usage: /airdrops. Shows news from the last 90 days and a clearly labeled discovery link.",
        "price_usage": "Usage: /price BTC or /price BTCUSDT. Default pair: BTCUSDT.",
        "price_not_found": "No Bitget Spot pair was found for {symbol}.",
        "price_unavailable": "Bitget Spot price data is temporarily unavailable.",
        "price_result": "Bitget Spot | {symbol}\nLast price: {last}\n24h change: {change}\n24h high/low: {high} / {low}\n24h volume (USDT): {volume}\nData time: {time} UTC",
        "market_header": "Bitget Spot live market snapshot\nData time: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24h)",
        "market_unavailable": "Bitget Spot market data is temporarily unavailable.",
        "prices_available": "Prices: /price or /market. Market scan: /signal. Single pair: /signal BTC. Venue/period: /signal all mexc 4h. Airdrop news: /airdrops (90 days).",
    },
    "es": {
        "commands": "/price [coin] — Precio Spot de Bitget\n/market — Resumen de BTC, ETH y SOL\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — escanea el mercado si no se indica una moneda\n/airdrops — noticias de 90 días y enlace de descubrimiento",
        "signal_usage": "Uso: /signal o /signal all analiza los pares Spot USDT activos; /signal mexc limita el exchange; /signal BTC muestra un par en detalle. El escaneo completo puede tardar por los límites de API.",
        "airdrops_usage": "Uso: /airdrops. Muestra noticias de los últimos 90 días y un enlace de descubrimiento claramente etiquetado.",
        "price_usage": "Uso: /price BTC o /price BTCUSDT. Par predeterminado: BTCUSDT.",
        "price_not_found": "No se encontró un par Spot de Bitget para {symbol}.",
        "price_unavailable": "Los datos de precios Spot de Bitget no están disponibles temporalmente.",
        "price_result": "Bitget Spot | {symbol}\nÚltimo precio: {last}\nCambio 24 h: {change}\nMáximo/mínimo 24 h: {high} / {low}\nVolumen 24 h (USDT): {volume}\nHora de datos: {time} UTC",
        "market_header": "Resumen del mercado Spot de Bitget\nHora de datos: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24 h)",
        "market_unavailable": "Los datos del mercado Spot de Bitget no están disponibles temporalmente.",
        "prices_available": "Precios: /price o /market. Escaneo: /signal. Par individual: /signal BTC. Exchange/periodo: /signal all mexc 4h. Airdrops: /airdrops (90 días).",
    },
    "de": {
        "commands": "/price [coin] — Bitget-Spotkurs\n/market — Übersicht für BTC, ETH und SOL\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — scannt den Markt ohne Münzangabe\n/airdrops — Airdrop-Nachrichten der letzten 90 Tage und Entdeckungslink",
        "signal_usage": "Verwendung: /signal oder /signal all scannt aktive USDT-Spotpaare; /signal mexc beschränkt die Börse; /signal BTC zeigt ein Paar im Detail. Der vollständige Scan kann wegen API-Limits dauern.",
        "airdrops_usage": "Verwendung: /airdrops. Zeigt Nachrichten der letzten 90 Tage und einen gekennzeichneten Entdeckungslink.",
        "price_usage": "Verwendung: /price BTC oder /price BTCUSDT. Standardpaar: BTCUSDT.",
        "price_not_found": "Für {symbol} wurde kein Bitget-Spotpaar gefunden.",
        "price_unavailable": "Bitget-Spotkursdaten sind momentan nicht verfügbar.",
        "price_result": "Bitget Spot | {symbol}\nLetzter Preis: {last}\nÄnderung 24 Std.: {change}\nHoch/Tief 24 Std.: {high} / {low}\nVolumen 24 Std. (USDT): {volume}\nDatenzeit: {time} UTC",
        "market_header": "Bitget Spot Marktübersicht\nDatenzeit: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24 Std.)",
        "market_unavailable": "Bitget-Spotmarktdaten sind momentan nicht verfügbar.",
        "prices_available": "Kurse: /price oder /market. Marktscan: /signal. Einzelpaar: /signal BTC. Börse/Zeitraum: /signal all mexc 4h. Airdrops: /airdrops (90 Tage).",
    },
    "ru": {
        "commands": "/price [coin] — цена Bitget Spot\n/market — сводка BTC, ETH и SOL\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — без монеты сканирует рынок\n/airdrops — новости за 90 дней и ссылка для поиска",
        "signal_usage": "Формат: /signal или /signal all сканирует активные Spot-пары USDT; /signal mexc — одну биржу; /signal BTC показывает пару подробно. Полное сканирование может занять время из-за лимитов API.",
        "airdrops_usage": "Формат: /airdrops. Новости за последние 90 дней и помеченная ссылка для поиска.",
        "price_usage": "Формат: /price BTC или /price BTCUSDT. Пара по умолчанию: BTCUSDT.",
        "price_not_found": "Пара Bitget Spot для {symbol} не найдена.",
        "price_unavailable": "Данные о цене Bitget Spot временно недоступны.",
        "price_result": "Bitget Spot | {symbol}\nПоследняя цена: {last}\nИзменение за 24 ч: {change}\nМаксимум/минимум за 24 ч: {high} / {low}\nОбъём за 24 ч (USDT): {volume}\nВремя данных: {time} UTC",
        "market_header": "Сводка рынка Bitget Spot\nВремя данных: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24 ч)",
        "market_unavailable": "Данные рынка Bitget Spot временно недоступны.",
        "prices_available": "Цены: /price или /market. Сканирование: /signal. Одна пара: /signal BTC. Биржа/период: /signal all mexc 4h. Новости об airdrop: /airdrops (90 дней).",
    },
    "ar": {
        "commands": "/price [coin] — سعر Bitget Spot\n/market — ملخص BTC وETH وSOL\n/signal [coin|all] [bitget|mexc] [1h|4h|1d|1w] — يمسح السوق عند عدم تحديد عملة\n/airdrops — أخبار آخر 90 يوماً ورابط استكشاف",
        "signal_usage": "الاستخدام: /signal أو /signal all لمسح أزواج USDT Spot النشطة؛ /signal mexc لتحديد البورصة؛ /signal BTC لعرض زوج واحد. قد يستغرق المسح الكامل وقتاً بسبب حدود API.",
        "airdrops_usage": "الاستخدام: /airdrops. يعرض أخبار آخر 90 يوماً ورابط استكشاف موسوماً بوضوح.",
        "price_usage": "الاستخدام: /price BTC أو /price BTCUSDT. الزوج الافتراضي: BTCUSDT.",
        "price_not_found": "لم يتم العثور على زوج Bitget Spot لـ {symbol}.",
        "price_unavailable": "بيانات أسعار Bitget Spot غير متاحة مؤقتاً.",
        "price_result": "Bitget Spot | {symbol}\nآخر سعر: {last}\nالتغير خلال 24 ساعة: {change}\nالأعلى/الأدنى خلال 24 ساعة: {high} / {low}\nحجم 24 ساعة (USDT): {volume}\nوقت البيانات: {time} UTC",
        "market_header": "ملخص سوق Bitget Spot المباشر\nوقت البيانات: {time} UTC\n{lines}",
        "market_line": "{symbol}: {last} ({change} / 24 ساعة)",
        "market_unavailable": "بيانات سوق Bitget Spot غير متاحة مؤقتاً.",
        "prices_available": "الأسعار: /price أو /market. مسح السوق: /signal. زوج واحد: /signal BTC. البورصة/الإطار: /signal all mexc 4h. أخبار الإسقاطات: /airdrops (90 يوماً).",
    },
}

SCAN_COMMAND_TEXT = {
    "tr": {
        "started": "Piyasa taraması başladı: {exchanges} · {intervals}. Sonuçlar tamamlanınca bu sohbete gönderilecek. Seçili USDT Spot paritelerinin {interval_count} aralıkta taranması borsa büyüklüğü ve API sınırlarına göre zaman alabilir; tek coin için /signal BTC kullanın.",
        "running": "Bu sohbet için piyasa taraması zaten sürüyor; bitince sonuç gönderilecek.",
        "busy": "Başka bir sohbette piyasa taraması sürüyor. API hız sınırlarını korumak için eşzamanlı ikinci tarama açılmadı; daha sonra yeniden deneyin.",
        "unavailable": "{exchange} Spot taraması başlatılamadı: borsa piyasa verisine şu anda ulaşılamıyor.",
        "rate_limited": "{exchange} API hız sınırı nedeniyle tarama başlatılamadı; bir süre sonra yeniden deneyin.",
    },
    "en": {
        "started": "Market scan started: {exchanges} · {intervals}. Results will be sent here when complete. Scanning selected USDT Spot pairs across {interval_count} periods can take several minutes or longer depending on venue size and API limits; use /signal BTC for one pair.",
        "running": "A market scan is already running for this chat; results will be sent when it finishes.",
        "busy": "A scan is already running in another chat. A second concurrent scan was not started to protect exchange rate limits; please retry later.",
        "unavailable": "Could not start the {exchange} Spot scan because exchange market data is unavailable.",
        "rate_limited": "The {exchange} API rate-limited the scan before it could start; please retry later.",
    },
    "es": {
        "started": "Escaneo iniciado: {exchanges} · {intervals}. Los resultados llegarán aquí al terminar. Analizar los pares USDT Spot seleccionados en {interval_count} periodos puede tardar según el tamaño del exchange y los límites de API; usa /signal BTC para un par.",
        "running": "Ya hay un escaneo en curso para este chat; recibirás los resultados al terminar.",
        "busy": "Ya hay un escaneo en otro chat. No se inició otro para respetar los límites de API; inténtalo más tarde.",
        "unavailable": "No se pudo iniciar el escaneo Spot de {exchange}: los datos del mercado no están disponibles.",
        "rate_limited": "La API de {exchange} limitó el escaneo antes de empezar; inténtalo más tarde.",
    },
    "de": {
        "started": "Marktscan gestartet: {exchanges} · {intervals}. Ergebnisse werden nach Abschluss hier gesendet. Der Scan ausgewählter USDT-Spotpaare über {interval_count} Zeiträume kann je nach Börsengröße und API-Limits dauern; für ein Paar /signal BTC.",
        "running": "Für diesen Chat läuft bereits ein Marktscan; das Ergebnis folgt nach Abschluss.",
        "busy": "In einem anderen Chat läuft bereits ein Marktscan. Wegen API-Limits wurde kein zweiter gestartet; bitte später erneut versuchen.",
        "unavailable": "Der {exchange}-Spot-Scan konnte nicht starten, da Marktdaten nicht verfügbar sind.",
        "rate_limited": "Die {exchange}-API hat den Scan vor dem Start begrenzt; bitte später erneut versuchen.",
    },
    "ru": {
        "started": "Сканирование начато: {exchanges} · {intervals}. Результат придёт сюда после завершения. Проверка выбранных USDT Spot-пар по {interval_count} периодам может занять время в зависимости от размера биржи и лимитов API; для одной пары используйте /signal BTC.",
        "running": "Для этого чата уже выполняется сканирование; результат будет отправлен после завершения.",
        "busy": "В другом чате уже выполняется сканирование. Второе не запущено из-за лимитов API; повторите позже.",
        "unavailable": "Не удалось начать сканирование Spot на {exchange}: данные рынка недоступны.",
        "rate_limited": "API {exchange} ограничил запросы до начала сканирования; повторите позже.",
    },
    "ar": {
        "started": "بدأ مسح السوق: {exchanges} · {intervals}. ستصل النتائج هنا عند الانتهاء. قد يستغرق فحص أزواج USDT Spot المحددة عبر {interval_count} إطاراً وقتاً حسب حجم المنصة وحدود API؛ استخدم /signal BTC لزوج واحد.",
        "running": "يوجد مسح قيد التشغيل لهذه المحادثة؛ ستُرسل النتائج عند انتهائه.",
        "busy": "يوجد مسح قيد التشغيل في محادثة أخرى. لم يبدأ مسح ثانٍ احتراماً لحدود API؛ حاول لاحقاً.",
        "unavailable": "تعذر بدء مسح Spot لـ {exchange} لأن بيانات السوق غير متاحة حالياً.",
        "rate_limited": "فرضت API لدى {exchange} حداً قبل بدء المسح؛ حاول مرة أخرى لاحقاً.",
    },
}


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


def bitget_tickers(symbol: str | None = None) -> list[dict[str, Any]]:
    """Read public Bitget Spot tickers; this endpoint does not require keys."""
    query = urllib.parse.urlencode({"symbol": symbol} if symbol else {})
    url = "https://api.bitget.com/api/v2/spot/market/tickers"
    if query:
        url += "?" + query
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "KriptoAsistani/0.1"},
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if str(payload.get("code")) != "00000":
        raise ValueError("Bitget did not return market data")
    return payload.get("data") or []


def normalize_symbol(value: str) -> str | None:
    symbol = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,20}", symbol):
        return None
    if symbol in {"BTC", "ETH", "USDC", "USDT", "EUR"}:
        symbol += "USDT"
    elif not symbol.endswith(("USDT", "USDC", "BTC", "ETH", "EUR")):
        symbol += "USDT"
    return symbol


def parse_signal_request(args: list[str]) -> tuple[list[str], str | None, tuple[str, ...]]:
    """Parse exchange, optional symbol, and period; no symbol requests a market scan."""
    supported_intervals = set(market_intelligence.TIMEFRAME_SPECS)
    scan_words = {"all", "scan", "tara", "tümü"}
    if any(
        re.fullmatch(r"\d+[mhdw]", item.lower()) and item.lower() not in supported_intervals
        for item in args
    ):
        raise ValueError("Unsupported signal interval")
    exchanges = [item.lower() for item in args if item.lower() in {"bitget", "mexc"}]
    intervals = [item.lower() for item in args if item.lower() in supported_intervals]
    scan_requested = any(item.lower() in scan_words for item in args)
    symbols = [
        item for item in args
        if item.lower() not in {"bitget", "mexc"}
        and item.lower() not in supported_intervals
        and item.lower() not in scan_words
    ]
    if len(exchanges) > 1 or len(intervals) > 1 or len(symbols) > 1 or (scan_requested and symbols):
        raise ValueError("Too many signal arguments")
    symbol = normalize_symbol(symbols[0]) if symbols else None
    if symbols and not symbol:
        raise ValueError("Invalid trading pair")
    selected_exchanges = exchanges or ["bitget", "mexc"]
    selected_intervals = tuple(intervals) if intervals else market_intelligence.TIMEFRAME_ORDER
    return selected_exchanges, symbol, selected_intervals


def format_number(value: Any, language: str, places: int = 8) -> str:
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return "—"
        rendered = f"{number:,.{places}f}".rstrip("0").rstrip(".")
    except (InvalidOperation, ValueError, TypeError):
        return "—"
    if language in {"tr", "de", "es", "ru"}:
        rendered = rendered.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return rendered


def format_change(value: Any, language: str) -> str:
    try:
        change = Decimal(str(value)) * Decimal(100)
        if not change.is_finite():
            return "—"
        rendered = f"{change:+.2f}"
    except (InvalidOperation, ValueError, TypeError):
        return "—"
    if language in {"tr", "de", "es", "ru"}:
        rendered = rendered.replace(".", ",")
    return rendered + "%"


def format_data_time(timestamp: Any) -> str:
    try:
        moment = datetime.fromtimestamp(int(timestamp) / 1000, tz=timezone.utc)
        return moment.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OSError, OverflowError):
        return "—"


def render_price(ticker: dict[str, Any], language: str) -> str:
    phrases = DATA_TEXT.get(language, DATA_TEXT["tr"])
    return phrases["price_result"].format(
        symbol=ticker.get("symbol", "—"),
        last=format_number(ticker.get("lastPr"), language),
        change=format_change(ticker.get("change24h"), language),
        high=format_number(ticker.get("high24h"), language),
        low=format_number(ticker.get("low24h"), language),
        volume=format_number(ticker.get("usdtVolume"), language, 2),
        time=format_data_time(ticker.get("ts")),
    )


def render_market_snapshot(tickers: list[dict[str, Any]], language: str) -> str:
    phrases = DATA_TEXT.get(language, DATA_TEXT["tr"])
    requested = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
    found = {ticker.get("symbol"): ticker for ticker in tickers if ticker.get("symbol") in requested}
    if not found:
        return phrases["market_unavailable"]

    lines = [
        phrases["market_line"].format(
            symbol=symbol,
            last=format_number(found[symbol].get("lastPr"), language),
            change=format_change(found[symbol].get("change24h"), language),
        )
        for symbol in requested
        if symbol in found
    ]
    timestamp = max((int(found[symbol].get("ts", 0)) for symbol in found), default=0)
    return phrases["market_header"].format(
        time=format_data_time(timestamp),
        lines="\n".join(lines),
    )


def init_state() -> None:
    parent = os.path.dirname(STATE_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with sqlite3.connect(STATE_PATH) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS chat_language (chat_key TEXT PRIMARY KEY, language TEXT NOT NULL)"
        )


def _chat_key(chat_id: str | int) -> str:
    # The cache stores only an HMAC digest, not the Telegram chat ID itself.
    return hmac.new(TOKEN.encode("utf-8"), str(chat_id).encode("utf-8"), hashlib.sha256).hexdigest()


def get_language(chat_id: str | int, telegram_language_code: str | None = None) -> str:
    key = _chat_key(chat_id)
    with sqlite3.connect(STATE_PATH) as db:
        row = db.execute("SELECT language FROM chat_language WHERE chat_key = ?", (key,)).fetchone()
    if row and row[0] in LANGUAGES:
        return row[0]
    locale = (telegram_language_code or "").split("-", maxsplit=1)[0].lower()
    return locale if locale in LANGUAGES else "tr"


def set_language(chat_id: str | int, language: str) -> None:
    if language not in LANGUAGES:
        raise ValueError("Unsupported language")
    key = _chat_key(chat_id)
    with sqlite3.connect(STATE_PATH) as db:
        db.execute(
            "INSERT INTO chat_language(chat_key, language) VALUES (?, ?) "
            "ON CONFLICT(chat_key) DO UPDATE SET language=excluded.language",
            (key, language),
        )


def language_keyboard() -> str:
    names = list(LANGUAGES.items())
    rows = []
    for index in range(0, len(names), 2):
        row = [
            {"text": name, "callback_data": f"lang:{code}"}
            for code, name in names[index:index + 2]
        ]
        rows.append(row)
    return json.dumps({"inline_keyboard": rows}, ensure_ascii=False)


def send_message(chat_id: str | int, text: str, reply_markup: str | None = None) -> None:
    data: dict[str, Any] = {"chat_id": str(chat_id), "text": text}
    if reply_markup:
        data["reply_markup"] = reply_markup
    api_call("sendMessage", data)


def send_long_message(chat_id: str | int, text: str, limit: int = 3800) -> None:
    """Send long reports as line-preserving chunks below Telegram's text limit."""
    lines = text.splitlines() or [text]
    chunks: list[str] = []
    current = ""
    for line in lines:
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    for chunk in chunks:
        send_message(chat_id, chunk)


def _run_market_scan(
    chat_id: str | int,
    language: str,
    exchanges: list[str],
    intervals: tuple[str, ...],
    scan_key: str,
) -> None:
    phrases = SCAN_COMMAND_TEXT.get(language, SCAN_COMMAND_TEXT["tr"])
    try:
        for exchange in exchanges:
            try:
                result = market_intelligence.scan_market(exchange, intervals=intervals)
                report = market_intelligence.render_market_scan(result, language)
            except market_intelligence.MarketRateLimited:
                report = phrases["rate_limited"].format(exchange=exchange.upper())
            except (
                MarketDataUnavailable,
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                ValueError,
                OSError,
            ):
                report = phrases["unavailable"].format(exchange=exchange.upper())
            send_long_message(chat_id, report)
    except (TelegramAPIError, ConnectionError) as exc:
        print(f"Market-scan result delivery failed ({type(exc).__name__}).", file=sys.stderr, flush=True)
    finally:
        with _ACTIVE_MARKET_SCANS_LOCK:
            _ACTIVE_MARKET_SCANS.discard(scan_key)


def start_market_scan(
    chat_id: str | int,
    language: str,
    exchanges: list[str],
    intervals: tuple[str, ...],
) -> bool:
    """Acknowledge and launch one nonblocking market scan per chat."""
    scan_key = _chat_key(chat_id)
    phrases = SCAN_COMMAND_TEXT.get(language, SCAN_COMMAND_TEXT["tr"])
    with _ACTIVE_MARKET_SCANS_LOCK:
        already_running = scan_key in _ACTIVE_MARKET_SCANS
        another_running = bool(_ACTIVE_MARKET_SCANS) and not already_running
        if not already_running and not another_running:
            _ACTIVE_MARKET_SCANS.add(scan_key)
    if already_running:
        send_message(chat_id, phrases["running"])
        return False
    if another_running:
        send_message(chat_id, phrases["busy"])
        return False

    exchange_names = ", ".join("Bitget" if item == "bitget" else "MEXC" for item in exchanges)
    try:
        send_message(
            chat_id,
            phrases["started"].format(
                exchanges=exchange_names,
                intervals="/".join(intervals),
                interval_count=len(intervals),
            ),
        )
        thread = threading.Thread(
            target=_run_market_scan,
            args=(chat_id, language, exchanges, intervals, scan_key),
            name="market-scan",
            daemon=True,
        )
        thread.start()
    except Exception:
        with _ACTIVE_MARKET_SCANS_LOCK:
            _ACTIVE_MARKET_SCANS.discard(scan_key)
        raise
    return True


def _command_and_args(text: str) -> tuple[str, list[str]]:
    parts = text.strip().split()
    if not parts:
        return "", []
    command = parts[0].split("@", maxsplit=1)[0].lower()
    return command, parts[1:]


def response_for(text: str, language: str) -> str:
    phrases = TEXT.get(language, TEXT["tr"])
    data_phrases = DATA_TEXT.get(language, DATA_TEXT["tr"])
    command, _ = _command_and_args(text)
    if command in ("/start", "/help"):
        return phrases["help"] + "\n\n" + data_phrases["commands"]
    if command == "/status":
        return phrases["status"] + "\n" + data_phrases["prices_available"]
    if command == "/profit":
        return phrases["profit"]
    if command == "/stop":
        return phrases["stop"]
    if command == "/cancel_open_order":
        return phrases["cancel"]
    if command.startswith("/"):
        return phrases["unknown_command"]
    return phrases["generic"]


def process_update(update: dict[str, Any]) -> None:
    callback = update.get("callback_query")
    if callback:
        callback_id = callback.get("id")
        data = callback.get("data", "")
        message = callback.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if isinstance(data, str) and data.startswith("lang:") and chat_id is not None:
            language = data.split(":", maxsplit=1)[1]
            if language in LANGUAGES:
                set_language(chat_id, language)
                phrases = TEXT[language]
                if callback_id:
                    try:
                        api_call("answerCallbackQuery", {
                            "callback_query_id": callback_id,
                            "text": phrases["callback_ack"],
                        })
                    except (TelegramAPIError, ConnectionError):
                        pass
                send_message(chat_id, phrases["language_saved"].format(language=LANGUAGES[language]))
                return
        if callback_id:
            try:
                api_call("answerCallbackQuery", {"callback_query_id": callback_id})
            except (TelegramAPIError, ConnectionError):
                pass
        return

    message = update.get("message") or update.get("edited_message")
    if not message:
        return
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = message.get("text")
    if chat_id is None or not isinstance(text, str):
        return

    from_user = message.get("from") or {}
    language = get_language(chat_id, from_user.get("language_code"))
    command, args = _command_and_args(text)

    if command == "/language":
        if args:
            requested = args[0].split("-", maxsplit=1)[0].lower()
            if requested in LANGUAGES:
                set_language(chat_id, requested)
                language = requested
                send_message(chat_id, TEXT[language]["language_saved"].format(language=LANGUAGES[language]))
            else:
                send_message(chat_id, TEXT[language]["unknown_language"])
        else:
            send_message(chat_id, TEXT[language]["choose_language"], language_keyboard())
        return

    if command == "/price":
        phrases = DATA_TEXT[language]
        if len(args) > 1:
            send_message(chat_id, phrases["price_usage"])
            return
        symbol = normalize_symbol(args[0] if args else "BTCUSDT")
        if not symbol:
            send_message(chat_id, phrases["price_usage"])
            return
        try:
            tickers = bitget_tickers(symbol)
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, OSError, json.JSONDecodeError):
            send_message(chat_id, phrases["price_unavailable"])
            return
        ticker = next((item for item in tickers if item.get("symbol") == symbol), None)
        if ticker is None:
            send_message(chat_id, phrases["price_not_found"].format(symbol=symbol))
        else:
            send_message(chat_id, render_price(ticker, language))
        return

    if command == "/market":
        phrases = DATA_TEXT[language]
        try:
            tickers = bitget_tickers()
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, OSError, json.JSONDecodeError):
            send_message(chat_id, phrases["market_unavailable"])
            return
        send_message(chat_id, render_market_snapshot(tickers, language))
        return

    if command == "/signal":
        phrases = DATA_TEXT[language]
        try:
            exchanges, symbol, intervals = parse_signal_request(args)
        except ValueError:
            send_message(chat_id, phrases["signal_usage"])
            return

        if symbol is None:
            start_market_scan(chat_id, language, exchanges, intervals)
            return

        signals: dict[str, dict[str, market_intelligence.MarketSignal | None]] = {
            exchange: {} for exchange in exchanges
        }

        def fetch_and_analyze(exchange: str, interval: str):
            try:
                rows = fetch_market_candles(exchange, symbol, interval=interval)
                signal = analyze_candles(
                    rows, symbol, exchange=exchange, interval=interval
                )
                return exchange, interval, signal
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                MarketDataUnavailable,
                ValueError,
                OSError,
            ):
                return exchange, interval, None

        requests = [(exchange, interval) for exchange in exchanges for interval in intervals]
        with ThreadPoolExecutor(max_workers=max(1, len(requests))) as pool:
            futures = [pool.submit(fetch_and_analyze, exchange, interval) for exchange, interval in requests]
            for future in as_completed(futures):
                exchange, interval, signal = future.result()
                signals[exchange][interval] = signal

        for exchange in exchanges:
            send_message(
                chat_id,
                market_intelligence.render_signal_group(
                    symbol, exchange, intervals, signals[exchange], language
                ),
            )
        return

    if command == "/airdrops":
        if args:
            send_message(chat_id, DATA_TEXT[language]["airdrops_usage"])
            return
        try:
            articles, live_sources = fetch_airdrop_articles()
        except (NewsUnavailable, urllib.error.URLError, TimeoutError, ConnectionError, ValueError, OSError):
            send_message(chat_id, market_intelligence.render_airdrop_unavailable(language))
            return
        send_message(chat_id, render_airdrop_news(articles, live_sources, language))
        return

    send_message(chat_id, response_for(text, language))


def main() -> int:
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing; listener was not started.", file=sys.stderr)
        return 1

    try:
        init_state()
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
            {"command": "start", "description": "Başlangıç ve komutlar"},
            {"command": "help", "description": "Yardım ve kapsam"},
            {"command": "language", "description": "Yanıt dilini seç"},
            {"command": "price", "description": "Bitget Spot fiyatını göster"},
            {"command": "market", "description": "BTC, ETH ve SOL piyasa özeti"},
            {"command": "signal", "description": "Bitget/MEXC Spot piyasa taraması"},
            {"command": "airdrops", "description": "90 günlük airdrop haberleri"},
            {"command": "status", "description": "Bot ve özellik durumu"},
            {"command": "profit", "description": "Kâr verisi durumu"},
            {"command": "stop", "description": "İşlem motoru durumu"},
            {"command": "cancel_open_order", "description": "Açık emir durumu"},
        ]
        try:
            api_call("setMyCommands", {"commands": json.dumps(commands, ensure_ascii=False)})
        except (TelegramAPIError, ConnectionError):
            print("Could not update the Telegram command menu; message listening will continue.", flush=True)

        if AUTO_SCAN_CHAT_ID:
            try:
                start_market_scan(
                    AUTO_SCAN_CHAT_ID,
                    get_language(AUTO_SCAN_CHAT_ID),
                    ["bitget", "mexc"],
                    market_intelligence.TIMEFRAME_ORDER,
                )
            except (TelegramAPIError, ConnectionError):
                print("Automatic market scan could not be announced; listener will continue.", file=sys.stderr, flush=True)

        print(f"Listening for Telegram messages as @{bot_username}.", flush=True)
        offset: int | None = None
        backoff = 2

        while True:
            params: dict[str, Any] = {"timeout": 30, "allowed_updates": json.dumps(["message", "callback_query"])}
            if offset is not None:
                params["offset"] = offset
            try:
                updates = api_call("getUpdates", params).get("result", [])
                backoff = 2
                for update in updates:
                    try:
                        process_update(update)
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
