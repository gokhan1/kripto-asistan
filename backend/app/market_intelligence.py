"""Read-only Bitget/MEXC Spot scenarios and source-linked airdrop news."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BITGET_CANDLES_URL = "https://api.bitget.com/api/v2/spot/market/candles"
MEXC_CANDLES_URL = "https://api.mexc.com/api/v3/klines"
BITGET_TICKERS_URL = "https://api.bitget.com/api/v2/spot/market/tickers"
MEXC_TICKERS_URL = "https://api.mexc.com/api/v3/ticker/24hr"
TIMEFRAME_SPECS = {
    "1h": {"duration_ms": 60 * 60 * 1000, "bitget": "1h", "mexc": "60m"},
    "4h": {"duration_ms": 4 * 60 * 60 * 1000, "bitget": "4h", "mexc": "4h"},
    "1d": {"duration_ms": 24 * 60 * 60 * 1000, "bitget": "1day", "mexc": "1d"},
    "1w": {"duration_ms": 7 * 24 * 60 * 60 * 1000, "bitget": "1week", "mexc": "1W"},
}
CANDLE_INTERVAL = "1h"
CANDLE_MS = TIMEFRAME_SPECS[CANDLE_INTERVAL]["duration_ms"]
CANDLE_LIMIT = 120
TIMEFRAME_ORDER = tuple(TIMEFRAME_SPECS)
SCAN_WORKERS = 4
SCAN_REQUEST_INTERVAL_SECONDS = 0.12
MAX_RSS_AGE = timedelta(hours=72)
MAX_ARTICLE_AGE = timedelta(days=90)
MAX_RSS_BYTES = 1_500_000
AIRDROP_CATALOG_URL = "https://airdrops.io/latest/"
USER_AGENT = "KriptoAsistani/0.2 (+https://github.com/gokhan1/kripto-asistan)"

RSS_SOURCES = (
    {
        "name": "CoinDesk",
        "url": "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "host": "www.coindesk.com",
    },
    {
        "name": "Cointelegraph",
        "url": "https://cointelegraph.com/rss",
        "host": "cointelegraph.com",
    },
    {
        "name": "CryptoPotato",
        "url": "https://cryptopotato.com/feed/",
        "host": "cryptopotato.com",
    },
)


class MarketDataUnavailable(ValueError):
    """Raised when candles are missing, malformed, stale, or too sparse."""


class MarketRateLimited(MarketDataUnavailable):
    """Raised when a public exchange API asks the scanner to stop requests."""


class NewsUnavailable(ValueError):
    """Raised when no RSS source can provide a fresh, parseable feed."""


@dataclass(frozen=True)
class MarketSignal:
    exchange: str
    symbol: str
    label: str
    score: int
    close: float
    ema20: float
    ema50: float
    rsi14: float
    macd: float
    macd_signal: float
    atr14: float
    stop_loss: float | None
    targets: tuple[float, ...]
    candle_open_ms: int
    interval: str = CANDLE_INTERVAL


@dataclass(frozen=True)
class AirdropArticle:
    source: str
    title: str
    url: str
    published: datetime


AIRDROP_TEXT = {
    "tr": {
        "title": "Airdrop ile ilgili son haberler",
        "empty": "Son 90 günde kaynaklarda eşleşen airdrop haberi bulunamadı.",
        "unavailable": "Şu anda güncel haber akışlarına ulaşılamıyor; eski içerik gösterilmedi.",
        "article_link": "Haber / katılım bilgisi (yayıncı; resmî kampanya teyidi değildir)",
        "catalog_link": "Katılım keşif kataloğu (Airdrops.io; toplayıcı/yönlendirme olabilir, resmî kampanya teyidi değildir)",
        "notice": "Bunlar medya haberidir; aktif kampanya veya uygunluk doğrulaması değildir. Katılmadan önce proje alan adını ve duyuruyu resmî kanallardan bağımsız doğrulayın. Seed phrase/özel anahtar paylaşmayın; para yatırma isteyen airdrop'lara dikkat edin.",
        "source_count": "Canlı kaynak sayısı: {count}. Başlıklar yayıncının özgün dilindedir.",
    },
    "en": {
        "title": "Latest airdrop-related news",
        "empty": "No matching airdrop-related articles were found in the feeds in the last 90 days.",
        "unavailable": "Fresh news feeds are unavailable right now; stale items were not shown.",
        "article_link": "News / participation information (publisher; not official campaign verification)",
        "catalog_link": "Airdrop discovery catalog (Airdrops.io; aggregator/redirects may be used, not official campaign verification)",
        "notice": "These are media reports, not verified active campaigns or eligibility. Independently verify the project domain and announcement through official channels before participating. Never share a seed phrase/private key; beware of airdrops requiring deposits.",
        "source_count": "Live sources: {count}. Headlines remain in the publisher's original language.",
    },
    "es": {
        "title": "Últimas noticias relacionadas con airdrops",
        "empty": "No se encontraron noticias coincidentes en los últimos 90 días.",
        "unavailable": "Los feeds recientes no están disponibles; no se muestran noticias antiguas.",
        "article_link": "Noticias / información para participar (editor; no verifica la campaña oficial)",
        "catalog_link": "Catálogo para descubrir airdrops (Airdrops.io; puede usar redirecciones, no es verificación oficial)",
        "notice": "Son noticias de medios, no campañas activas ni elegibilidad verificadas. Verifica por separado el dominio y el anuncio en canales oficiales antes de participar. Nunca compartas la frase semilla o clave privada; desconfía de airdrops que exijan depósitos.",
        "source_count": "Fuentes activas: {count}. Los titulares conservan el idioma original del editor.",
    },
    "de": {
        "title": "Aktuelle Airdrop-Nachrichten",
        "empty": "In den letzten 90 Tagen wurden keine passenden Meldungen gefunden.",
        "unavailable": "Aktuelle Feeds sind nicht erreichbar; veraltete Meldungen werden nicht angezeigt.",
        "article_link": "Nachricht / Teilnahmeinformationen (Verlag; keine offizielle Kampagnenbestätigung)",
        "catalog_link": "Airdrop-Entdeckungskatalog (Airdrops.io; Aggregator/Weiterleitungen möglich, keine offizielle Bestätigung)",
        "notice": "Dies sind Medienberichte, keine bestätigten aktiven Kampagnen oder Teilnahmebedingungen. Projektdomain und Ankündigung vor einer Teilnahme unabhängig über offizielle Kanäle prüfen. Niemals Seed-Phrase/Privatschlüssel teilen; Vorsicht bei Airdrops mit Einzahlungspflicht.",
        "source_count": "Aktuelle Quellen: {count}. Überschriften bleiben in der Originalsprache des Verlags.",
    },
    "ru": {
        "title": "Последние новости об airdrop",
        "empty": "За последние 90 дней подходящих новостей в лентах не найдено.",
        "unavailable": "Свежие ленты сейчас недоступны; устаревшие новости не показаны.",
        "article_link": "Новость / сведения об участии (издатель; не подтверждение официальной кампании)",
        "catalog_link": "Каталог поиска airdrop (Airdrops.io; агрегатор/редиректы, не официальное подтверждение)",
        "notice": "Это сообщения СМИ, а не подтверждённые кампании или право на участие. Перед участием независимо проверьте домен проекта и объявление через официальные каналы. Никогда не сообщайте seed-фразу/закрытый ключ; опасайтесь airdrop с требованием внести депозит.",
        "source_count": "Актуальных источников: {count}. Заголовки приведены на языке издателя.",
    },
    "ar": {
        "title": "أحدث أخبار الإسقاطات المجانية",
        "empty": "لم يتم العثور على أخبار مطابقة خلال آخر 90 يوماً.",
        "unavailable": "مصادر الأخبار الحديثة غير متاحة الآن؛ لم تُعرض أخبار قديمة.",
        "article_link": "خبر / معلومات المشاركة (الناشر؛ ليس تأكيداً رسمياً للحملة)",
        "catalog_link": "فهرس استكشاف الإسقاطات (Airdrops.io؛ مجمّع وقد يستخدم إعادة التوجيه، وليس تأكيداً رسمياً)",
        "notice": "هذه تقارير إعلامية وليست حملات نشطة أو أهلية مؤكدة. تحقّق بشكل مستقل من نطاق المشروع والإعلان عبر القنوات الرسمية قبل المشاركة. لا تشارك عبارة الاسترداد أو المفتاح الخاص؛ واحذر من إسقاطات تطلب إيداعاً.",
        "source_count": "عدد المصادر المتاحة: {count}. العناوين بلغة الناشر الأصلية.",
    },
}

SIGNAL_CARD_TEXT = {
    "tr": {
        "title": "{exchange} Spot teknik görünümü | {symbol}",
        "categories": {"strong_bull": "Güçlü yükseliş eğilimi", "moderate_bull": "Orta yükseliş eğilimi", "weak_bull": "Zayıf yükseliş eğilimi", "neutral": "Nötr / karışık", "weak_bear": "Zayıf düşüş eğilimi", "moderate_bear": "Orta düşüş eğilimi", "strong_bear": "Güçlü düşüş eğilimi"},
        "close": "Son tamamlanmış 1 saatlik mum",
        "score": "Teknik uyum puanı: {score} (−5…+5). Faktörler: kapanış/EMA20, EMA20/EMA50, RSI eşiği, MACD/sinyal ve MACD/0.",
        "indicators": "Kapanış: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/sinyal: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "Alış referansı (son kapanış; emir fiyatı değildir): {price} {quote}",
        "entry_bear": "Referans fiyat (Spot kısa satış sinyali değildir): {price} {quote}",
        "stop_bull": "Stop-loss referansı: {price} {quote} (1,5 × ATR14; otomatik emir değildir)",
        "stop_bear": "Yukarı yön senaryo geçersizleşme seviyesi: {price} {quote} (1,5 × ATR14; emir değildir)",
        "targets_bull": "Beş kademeli satış senaryosu (1R–5R; tahmin veya garanti değildir):",
        "targets_bear": "Aşağı yön izleme seviyeleri (Spot'ta kısa satış/take-profit talimatı değildir):",
        "neutral_levels": "Yönlü kurulum yeterince belirgin değil; alış, stop ve hedef seviyeleri üretilmedi.",
        "formula": "Formül: stop mesafesi 1,5 × ATR14; R = giriş-stop mesafesi; hedefler 1R, 2R, 3R, 4R, 5R. Ücret, spread, kayma ve parite fiyat adımı dahil değildir.",
        "timestamp": "Veri zamanı: {time} UTC | Kaynak: {exchange} Spot, tamamlanmış {interval} mumlar.",
        "score_warning": "Güç etiketi yalnızca göstergelerin aynı yöndeki uyumudur; başarı olasılığı değildir. Tek borsa/teknik veri, temel analiz veya emir defteri yoktur. Seviyeler senaryodur; bot emir göndermez ve zarar riski sürer.",
        "unavailable": "{exchange} Spot'ta {symbol} için yeterli, güncel ve tamamlanmış {interval} mum verisi alınamadı; sinyal ve seviyeler üretilmedi.",
    },
    "en": {
        "title": "{exchange} Spot technical view | {symbol}",
        "categories": {"strong_bull": "Strong bullish bias", "moderate_bull": "Moderate bullish bias", "weak_bull": "Weak bullish bias", "neutral": "Neutral / mixed", "weak_bear": "Weak bearish bias", "moderate_bear": "Moderate bearish bias", "strong_bear": "Strong bearish bias"},
        "close": "Last completed 1-hour candle",
        "score": "Indicator alignment score: {score} (−5 to +5). Factors: close/EMA20, EMA20/EMA50, RSI threshold, MACD/signal, and MACD/zero.",
        "indicators": "Close: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/signal: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "Reference buy price (last close; not an order price): {price} {quote}",
        "entry_bear": "Reference price (not a Spot short-sale signal): {price} {quote}",
        "stop_bull": "Reference stop-loss: {price} {quote} (1.5 × ATR14; no order is placed)",
        "stop_bear": "Upside scenario invalidation: {price} {quote} (1.5 × ATR14; not an order)",
        "targets_bull": "Five staged sell scenarios (1R–5R; not forecasts or guarantees):",
        "targets_bear": "Downside watch levels (not Spot short-sale/take-profit instructions):",
        "neutral_levels": "No sufficiently directional setup; entry, stop and targets were not generated.",
        "formula": "Formula: stop distance = 1.5 × ATR14; R = entry-to-stop distance; targets = 1R, 2R, 3R, 4R, 5R. Fees, spread, slippage and tick size are excluded.",
        "timestamp": "Data time: {time} UTC | Source: {exchange} Spot, completed {interval} candles.",
        "score_warning": "The strength label measures indicator alignment, not probability of success. Single-venue technical data only; no fundamentals or order book. Levels are scenarios; the bot places no orders and losses remain possible.",
        "unavailable": "Could not retrieve enough fresh, completed {interval} candles for {symbol} on {exchange} Spot; no signal or levels were generated.",
    },
    "es": {
        "title": "Vista técnica de {exchange} Spot | {symbol}",
        "categories": {"strong_bull": "Sesgo alcista fuerte", "moderate_bull": "Sesgo alcista moderado", "weak_bull": "Sesgo alcista débil", "neutral": "Neutral / mixto", "weak_bear": "Sesgo bajista débil", "moderate_bear": "Sesgo bajista moderado", "strong_bear": "Sesgo bajista fuerte"},
        "close": "Última vela horaria cerrada",
        "score": "Puntuación de alineación técnica: {score} (−5 a +5). Factores: cierre/EMA20, EMA20/EMA50, RSI, MACD/señal y MACD/0.",
        "indicators": "Cierre: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/señal: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "Precio de compra de referencia (último cierre; no es una orden): {price} {quote}",
        "entry_bear": "Precio de referencia (no es una señal de venta en corto Spot): {price} {quote}",
        "stop_bull": "Stop-loss de referencia: {price} {quote} (1,5 × ATR14; no se coloca ninguna orden)",
        "stop_bear": "Invalidación del escenario alcista: {price} {quote} (1,5 × ATR14; no es una orden)",
        "targets_bull": "Cinco escenarios de venta escalonada (1R–5R; no son pronósticos ni garantías):",
        "targets_bear": "Niveles de seguimiento bajista (no son instrucciones de corto/take-profit Spot):",
        "neutral_levels": "No hay una configuración direccional suficiente; no se generaron entrada, stop ni objetivos.",
        "formula": "Fórmula: distancia del stop = 1,5 × ATR14; R = distancia entrada-stop; objetivos = 1R, 2R, 3R, 4R y 5R. Sin comisiones, spread, deslizamiento ni tick.",
        "timestamp": "Hora de datos: {time} UTC | Fuente: {exchange} Spot, velas cerradas de {interval}.",
        "score_warning": "La fuerza mide la alineación de indicadores, no la probabilidad de éxito. Solo datos técnicos de una plataforma; sin fundamentales ni libro de órdenes. Los niveles son escenarios; el bot no envía órdenes y existe riesgo de pérdida.",
        "unavailable": "No se obtuvieron suficientes velas recientes y cerradas de {interval} para {symbol} en {exchange} Spot; no se generaron señales ni niveles.",
    },
    "de": {
        "title": "Technische Übersicht {exchange} Spot | {symbol}",
        "categories": {"strong_bull": "Starke Aufwärtstendenz", "moderate_bull": "Moderate Aufwärtstendenz", "weak_bull": "Schwache Aufwärtstendenz", "neutral": "Neutral / uneinheitlich", "weak_bear": "Schwache Abwärtstendenz", "moderate_bear": "Moderate Abwärtstendenz", "strong_bear": "Starke Abwärtstendenz"},
        "close": "Letzte abgeschlossene Stundenkerze",
        "score": "Indikator-Ausrichtung: {score} (−5 bis +5). Faktoren: Schluss/EMA20, EMA20/EMA50, RSI-Schwelle, MACD/Signal und MACD/0.",
        "indicators": "Schluss: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/Signal: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "Referenz-Kaufpreis (letzter Schluss; kein Orderpreis): {price} {quote}",
        "entry_bear": "Referenzpreis (kein Spot-Leerverkaufssignal): {price} {quote}",
        "stop_bull": "Referenz-Stop-Loss: {price} {quote} (1,5 × ATR14; keine Order wird platziert)",
        "stop_bear": "Aufwärts-Szenario ungültig ab: {price} {quote} (1,5 × ATR14; keine Order)",
        "targets_bull": "Fünf gestaffelte Verkaufsszenarien (1R–5R; keine Prognose oder Garantie):",
        "targets_bear": "Abwärts-Beobachtungsniveaus (keine Spot-Short-/Take-Profit-Anweisung):",
        "neutral_levels": "Kein ausreichend gerichtetes Setup; Einstieg, Stop und Ziele wurden nicht berechnet.",
        "formula": "Formel: Stop-Abstand = 1,5 × ATR14; R = Abstand Einstieg-Stop; Ziele = 1R, 2R, 3R, 4R, 5R. Gebühren, Spread, Slippage und Tickgröße fehlen.",
        "timestamp": "Datenzeit: {time} UTC | Quelle: {exchange} Spot, abgeschlossene {interval}-Kerzen.",
        "score_warning": "Die Stärke misst Indikator-Ausrichtung, nicht die Erfolgswahrscheinlichkeit. Nur technische Daten einer Börse; keine Fundamentaldaten oder Orderbuchdaten. Niveaus sind Szenarien; der Bot sendet keine Orders, Verluste bleiben möglich.",
        "unavailable": "Für {symbol} auf {exchange} Spot konnten nicht genügend aktuelle, abgeschlossene {interval}-Kerzen abgerufen werden; keine Signale oder Niveaus erstellt.",
    },
    "ru": {
        "title": "Технический обзор {exchange} Spot | {symbol}",
        "categories": {"strong_bull": "Сильный восходящий уклон", "moderate_bull": "Умеренный восходящий уклон", "weak_bull": "Слабый восходящий уклон", "neutral": "Нейтрально / смешанно", "weak_bear": "Слабый нисходящий уклон", "moderate_bear": "Умеренный нисходящий уклон", "strong_bear": "Сильный нисходящий уклон"},
        "close": "Последняя закрытая часовая свеча",
        "score": "Оценка согласованности индикаторов: {score} (от −5 до +5). Факторы: закрытие/EMA20, EMA20/EMA50, RSI, MACD/сигнал и MACD/0.",
        "indicators": "Закрытие: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/сигнал: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "Ориентир покупки (последнее закрытие; не цена ордера): {price} {quote}",
        "entry_bear": "Ориентир цены (не сигнал на короткую Spot-позицию): {price} {quote}",
        "stop_bull": "Ориентир стоп-лосса: {price} {quote} (1,5 × ATR14; ордер не выставляется)",
        "stop_bear": "Отмена восходящего сценария выше: {price} {quote} (1,5 × ATR14; не ордер)",
        "targets_bull": "Пять ступенчатых сценариев продажи (1R–5R; не прогноз и не гарантия):",
        "targets_bear": "Уровни наблюдения вниз (не инструкция для шорта/тейк-профита Spot):",
        "neutral_levels": "Нет достаточно выраженного направления; вход, стоп и цели не рассчитаны.",
        "formula": "Формула: расстояние стопа = 1,5 × ATR14; R = расстояние вход-стоп; цели = 1R, 2R, 3R, 4R, 5R. Комиссии, спред, проскальзывание и шаг цены не учтены.",
        "timestamp": "Время данных: {time} UTC | Источник: {exchange} Spot, закрытые свечи {interval}.",
        "score_warning": "Сила показывает согласованность индикаторов, а не вероятность успеха. Только технические данные одной биржи; без фундаментальных и биржевых стаканных данных. Уровни — сценарии; бот не отправляет ордера, убытки возможны.",
        "unavailable": "Не удалось получить достаточно свежих закрытых свечей {interval} для {symbol} на {exchange} Spot; сигналы и уровни не созданы.",
    },
    "ar": {
        "title": "التحليل الفني لـ {exchange} Spot | {symbol}",
        "categories": {"strong_bull": "ميل صعودي قوي", "moderate_bull": "ميل صعودي متوسط", "weak_bull": "ميل صعودي ضعيف", "neutral": "محايد / مختلط", "weak_bear": "ميل هبوطي ضعيف", "moderate_bear": "ميل هبوطي متوسط", "strong_bear": "ميل هبوطي قوي"},
        "close": "آخر شمعة ساعة مكتملة",
        "score": "درجة توافق المؤشرات: {score} (من −5 إلى +5). العوامل: الإغلاق/EMA20 وEMA20/EMA50 وRSI وMACD/الإشارة وMACD/0.",
        "indicators": "الإغلاق: {close} {quote} | EMA20/50: {ema20}/{ema50} | RSI14: {rsi} | MACD/الإشارة: {macd}/{macd_signal} | ATR14: {atr}",
        "entry_bull": "سعر شراء مرجعي (آخر إغلاق؛ ليس سعر أمر): {price} {quote}",
        "entry_bear": "سعر مرجعي (ليس إشارة بيع على المكشوف في Spot): {price} {quote}",
        "stop_bull": "مرجع وقف الخسارة: {price} {quote} (1.5 × ATR14؛ لا يتم وضع أمر)",
        "stop_bear": "إبطال السيناريو الصاعد فوق: {price} {quote} (1.5 × ATR14؛ ليس أمراً)",
        "targets_bull": "خمسة مستويات بيع تدريجية افتراضية (1R–5R؛ ليست توقعات أو ضمانات):",
        "targets_bear": "مستويات مراقبة هبوطية (ليست تعليمات بيع على المكشوف/جني ربح في Spot):",
        "neutral_levels": "لا يوجد اتجاه واضح بما يكفي؛ لم يتم إنشاء دخول أو وقف أو أهداف.",
        "formula": "المعادلة: مسافة الوقف = 1.5 × ATR14؛ R = مسافة الدخول إلى الوقف؛ الأهداف = 1R و2R و3R و4R و5R. لا تشمل الرسوم أو السبريد أو الانزلاق أو خطوة السعر.",
        "timestamp": "وقت البيانات: {time} UTC | المصدر: {exchange} Spot، شموع {interval} مكتملة.",
        "score_warning": "تقيس القوة توافق المؤشرات لا احتمال النجاح. بيانات فنية من منصة واحدة فقط؛ دون أساسيات أو دفتر أوامر. المستويات سيناريوهات؛ البوت لا يرسل أوامر والخسارة ممكنة.",
        "unavailable": "تعذر جلب عدد كافٍ من شموع {interval} الحديثة والمكتملة لـ {symbol} على {exchange} Spot؛ لم تُنشأ إشارة أو مستويات.",
    },
}

SIGNAL_GROUP_TEXT = {
    "tr": {
        "title": "{exchange} Spot | {symbol}",
        "summary": "Zaman aralıkları (uyum özeti): {summary}",
        "row": "{interval} | {category} | puan {score}/5",
        "indicators": "Kapanış {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "Alış referansı: {price} {quote} (son kapanış; emir değildir)",
        "entry_bear": "Referans fiyat: {price} {quote} (Spot kısa satış sinyali değildir)",
        "stop_bull": "Stop-loss senaryosu: {price} {quote}",
        "stop_bear": "Yukarı yön geçersizleşme seviyesi: {price} {quote}",
        "targets_bull": "Beş satış senaryosu (1R–5R): {targets}",
        "targets_bear": "Aşağı yön izleme seviyeleri (Spot satış talimatı değildir): {targets}",
        "neutral": "Yönlü kurulum net değil; alış/stop/hedef seviyesi üretilmedi.",
        "time": "Mum kapanışı: {time} UTC",
        "unavailable": "{interval} | güncel ve yeterli mum verisi yok; sinyal üretilmedi.",
        "warning": "Puan gösterge uyumudur, başarı olasılığı değildir. Seviyeler senaryodur; ücret/spread/kayma hariçtir. Bot emir göndermez; zarar riski vardır.",
    },
    "en": {
        "title": "{exchange} Spot | {symbol}",
        "summary": "Timeframes (alignment overview): {summary}",
        "row": "{interval} | {category} | score {score}/5",
        "indicators": "Close {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "Reference buy: {price} {quote} (last close; not an order)",
        "entry_bear": "Reference price: {price} {quote} (not a Spot short signal)",
        "stop_bull": "Stop-loss scenario: {price} {quote}",
        "stop_bear": "Upside invalidation: {price} {quote}",
        "targets_bull": "Five staged sell scenarios (1R–5R): {targets}",
        "targets_bear": "Downside watch levels (not Spot sell instructions): {targets}",
        "neutral": "No clear directional setup; no entry/stop/targets generated.",
        "time": "Candle close: {time} UTC",
        "unavailable": "{interval} | fresh/sufficient candles unavailable; no signal generated.",
        "warning": "Score measures indicator alignment, not success probability. Levels are scenarios; fees/spread/slippage excluded. No orders are placed; losses remain possible.",
    },
    "es": {
        "title": "Spot de {exchange} | {symbol}",
        "summary": "Intervalos (resumen de alineación): {summary}",
        "row": "{interval} | {category} | puntuación {score}/5",
        "indicators": "Cierre {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "Compra de referencia: {price} {quote} (último cierre; no es una orden)",
        "entry_bear": "Precio de referencia: {price} {quote} (no es señal de corto Spot)",
        "stop_bull": "Escenario stop-loss: {price} {quote}",
        "stop_bear": "Invalidación alcista: {price} {quote}",
        "targets_bull": "Cinco escenarios de venta (1R–5R): {targets}",
        "targets_bear": "Niveles de seguimiento bajista (no instrucciones Spot): {targets}",
        "neutral": "Sin dirección clara; no se generaron entrada/stop/objetivos.",
        "time": "Cierre de vela: {time} UTC",
        "unavailable": "{interval} | velas recientes/ suficientes no disponibles; sin señal.",
        "warning": "La puntuación mide alineación, no probabilidad de éxito. Escenarios sin comisiones/spread/deslizamiento. No se envían órdenes; hay riesgo de pérdida.",
    },
    "de": {
        "title": "{exchange} Spot | {symbol}",
        "summary": "Zeiträume (Ausrichtungsübersicht): {summary}",
        "row": "{interval} | {category} | Wertung {score}/5",
        "indicators": "Schluss {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "Referenzkauf: {price} {quote} (letzter Schluss; keine Order)",
        "entry_bear": "Referenzpreis: {price} {quote} (kein Spot-Leerverkaufssignal)",
        "stop_bull": "Stop-Loss-Szenario: {price} {quote}",
        "stop_bear": "Aufwärts-Invalidierung: {price} {quote}",
        "targets_bull": "Fünf Verkaufsszenarien (1R–5R): {targets}",
        "targets_bear": "Abwärts-Beobachtungsniveaus (keine Spot-Anweisung): {targets}",
        "neutral": "Keine klare Richtung; Einstieg/Stop/Ziele nicht erstellt.",
        "time": "Kerzenschluss: {time} UTC",
        "unavailable": "{interval} | keine aktuellen/ausreichenden Kerzen; kein Signal.",
        "warning": "Die Wertung zeigt Indikator-Ausrichtung, keine Erfolgswahrscheinlichkeit. Szenarien ohne Gebühren/Spread/Slippage. Keine Orders; Verluste möglich.",
    },
    "ru": {
        "title": "{exchange} Spot | {symbol}",
        "summary": "Таймфреймы (сводка согласованности): {summary}",
        "row": "{interval} | {category} | оценка {score}/5",
        "indicators": "Закрытие {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "Ориентир покупки: {price} {quote} (последнее закрытие; не ордер)",
        "entry_bear": "Ориентир цены: {price} {quote} (не сигнал на Spot-шорт)",
        "stop_bull": "Сценарий стоп-лосса: {price} {quote}",
        "stop_bear": "Отмена восходящего сценария: {price} {quote}",
        "targets_bull": "Пять сценариев продажи (1R–5R): {targets}",
        "targets_bear": "Уровни наблюдения вниз (не инструкция Spot): {targets}",
        "neutral": "Нет ясного направления; вход/стоп/цели не рассчитаны.",
        "time": "Закрытие свечи: {time} UTC",
        "unavailable": "{interval} | свежих/достаточных свечей нет; сигнал не создан.",
        "warning": "Оценка отражает согласованность индикаторов, а не вероятность успеха. Сценарии без комиссий/спреда/проскальзывания. Ордеров нет; убытки возможны.",
    },
    "ar": {
        "title": "{exchange} Spot | {symbol}",
        "summary": "الأطر الزمنية (ملخص التوافق): {summary}",
        "row": "{interval} | {category} | التقييم {score}/5",
        "indicators": "الإغلاق {close} {quote} · EMA20/50 {ema20}/{ema50} · RSI14 {rsi} · MACD {macd}/{macd_signal} · ATR14 {atr}",
        "entry_bull": "سعر شراء مرجعي: {price} {quote} (آخر إغلاق؛ ليس أمراً)",
        "entry_bear": "سعر مرجعي: {price} {quote} (ليس إشارة بيع قصير Spot)",
        "stop_bull": "سيناريو وقف الخسارة: {price} {quote}",
        "stop_bear": "إبطال السيناريو الصاعد: {price} {quote}",
        "targets_bull": "خمسة سيناريوهات بيع (1R–5R): {targets}",
        "targets_bear": "مستويات مراقبة هبوطية (ليست تعليمات Spot): {targets}",
        "neutral": "لا اتجاه واضح؛ لم يتم إنشاء دخول/وقف/أهداف.",
        "time": "إغلاق الشمعة: {time} UTC",
        "unavailable": "{interval} | لا تتوفر شموع حديثة/كافية؛ لم تُنشأ إشارة.",
        "warning": "التقييم يقيس توافق المؤشرات لا احتمال النجاح. السيناريوهات لا تشمل الرسوم أو السبريد أو الانزلاق. لا تُرسل أوامر؛ والخسارة ممكنة.",
    },
}

SIGNAL_SCAN_TEXT = {
    "tr": {
        "title": "{exchange} Spot piyasa taraması",
        "coverage": "İncelenen aktif USDT paritesi: {attempted}/{universe} · Aralıklar: {intervals} · Kısmi veri arızası: {failures}",
        "bull": "Yükseliş yönlü en uyumlu adaylar:",
        "bear": "Düşüş izleme adayları (Spot short talimatı değildir):",
        "empty": "Bu taramada yeterli yön puanına ulaşan aday bulunamadı.",
        "entry": "Alış referansı ({interval}): {price} · Stop-loss senaryosu: {stop}",
        "bear_entry": "Referans fiyat ({interval}): {price} · Yukarı yön geçersizleşme: {stop}",
        "targets": "1R–5R satış senaryoları:",
        "down_targets": "Aşağı izleme seviyeleri (Spot emir talimatı değildir):",
        "turnover": "24s hacim",
        "limited": "Borsa hız sınırı nedeniyle tarama erken durdu; bu sonuç kısmi.",
        "warning": "Sıralama teknik uyum ve hacme dayanır, başarı olasılığı değildir. Yalnızca Spot senaryo; bot emir göndermez.",
    },
    "en": {
        "title": "{exchange} Spot market scan",
        "coverage": "Active USDT pairs analyzed: {attempted}/{universe} · Periods: {intervals} · Candle-data failures: {failures}",
        "bull": "Most aligned bullish candidates:",
        "bear": "Bearish watch list (not Spot short instructions):",
        "empty": "No candidate reached the directional threshold in this scan.",
        "entry": "Reference buy ({interval}): {price} · Stop-loss scenario: {stop}",
        "bear_entry": "Reference price ({interval}): {price} · Upside invalidation: {stop}",
        "targets": "1R–5R sell scenarios:",
        "down_targets": "Downside watch levels (not Spot order instructions):",
        "turnover": "24h turnover",
        "limited": "The scan stopped early due to an exchange rate limit; results are partial.",
        "warning": "Ranked by indicator alignment and turnover, not success probability. Spot scenarios only; no orders are placed.",
    },
    "es": {
        "title": "Escaneo del mercado Spot de {exchange}",
        "coverage": "Pares USDT activos analizados: {attempted}/{universe} · Periodos: {intervals} · Fallos de velas: {failures}",
        "bull": "Candidatos alcistas mejor alineados:",
        "bear": "Seguimiento bajista (no son instrucciones de corto Spot):",
        "empty": "Ningún candidato alcanzó el umbral direccional.",
        "entry": "Compra de referencia ({interval}): {price} · Stop-loss: {stop}",
        "bear_entry": "Precio de referencia ({interval}): {price} · Invalidación alcista: {stop}",
        "targets": "Escenarios de venta 1R–5R:",
        "down_targets": "Niveles bajistas (no son órdenes Spot):",
        "turnover": "Volumen 24 h",
        "limited": "El escaneo se detuvo por límite de la API; resultados parciales.",
        "warning": "Ordenado por alineación técnica y volumen, no por probabilidad de éxito. Solo escenarios Spot; no se envían órdenes.",
    },
    "de": {
        "title": "{exchange} Spot-Marktscan",
        "coverage": "Analysierte aktive USDT-Paare: {attempted}/{universe} · Zeiträume: {intervals} · Kerzenfehler: {failures}",
        "bull": "Am besten ausgerichtete Aufwärtskandidaten:",
        "bear": "Abwärts-Beobachtung (keine Spot-Short-Anweisung):",
        "empty": "Kein Kandidat erreichte die Richtungsschwelle.",
        "entry": "Referenzkauf ({interval}): {price} · Stop-Loss-Szenario: {stop}",
        "bear_entry": "Referenzpreis ({interval}): {price} · Aufwärts-Invalidierung: {stop}",
        "targets": "Verkaufsszenarien 1R–5R:",
        "down_targets": "Abwärts-Beobachtungsniveaus (keine Spot-Orders):",
        "turnover": "24-Std.-Umsatz",
        "limited": "Scan wegen API-Ratenlimit vorzeitig beendet; Ergebnisse sind unvollständig.",
        "warning": "Sortiert nach Indikator-Ausrichtung und Umsatz, nicht nach Erfolgswahrscheinlichkeit. Nur Spot-Szenarien; keine Orders.",
    },
    "ru": {
        "title": "Сканирование рынка Spot: {exchange}",
        "coverage": "Проверено активных пар USDT: {attempted}/{universe} · Периоды: {intervals} · Ошибки свечей: {failures}",
        "bull": "Лучшие согласованные восходящие кандидаты:",
        "bear": "Наблюдение за снижением (не инструкция для Spot-шорта):",
        "empty": "Ни один кандидат не достиг порога направленного сигнала.",
        "entry": "Ориентир покупки ({interval}): {price} · Сценарий стоп-лосса: {stop}",
        "bear_entry": "Ориентир цены ({interval}): {price} · Отмена восходящего сценария: {stop}",
        "targets": "Сценарии продажи 1R–5R:",
        "down_targets": "Уровни наблюдения вниз (не Spot-ордера):",
        "turnover": "Оборот за 24 ч",
        "limited": "Сканирование остановлено из-за лимита API; результаты частичные.",
        "warning": "Ранжирование по согласованности индикаторов и обороту, не по вероятности успеха. Только Spot-сценарии; ордера не отправляются.",
    },
    "ar": {
        "title": "مسح سوق Spot لدى {exchange}",
        "coverage": "أزواج USDT النشطة المفحوصة: {attempted}/{universe} · الأطر: {intervals} · أخطاء الشموع: {failures}",
        "bull": "أفضل فرص التوافق الصعودي:",
        "bear": "مراقبة الهبوط (ليست تعليمات بيع قصير في Spot):",
        "empty": "لم يصل أي مرشح إلى عتبة الاتجاه.",
        "entry": "سعر شراء مرجعي ({interval}): {price} · سيناريو وقف الخسارة: {stop}",
        "bear_entry": "سعر مرجعي ({interval}): {price} · إبطال السيناريو الصاعد: {stop}",
        "targets": "سيناريوهات بيع 1R–5R:",
        "down_targets": "مستويات مراقبة هبوطية (ليست أوامر Spot):",
        "turnover": "حجم التداول خلال 24 ساعة",
        "limited": "توقف المسح مبكراً بسبب حد API؛ النتائج جزئية.",
        "warning": "الترتيب حسب توافق المؤشرات والحجم لا احتمال النجاح. سيناريوهات Spot فقط؛ لا تُرسل أوامر.",
    },
}


_AIRDROP_KEYWORDS = re.compile(
    r"\b(?:airdrop(?:s|ped|ing)?|token claim|claim (?:your )?tokens|"
    r"token snapshot|airdrop eligibility|retroactive airdrop|"
    r"testnet rewards?|points? program|airdrop campaign)\b",
    re.IGNORECASE,
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._blocked = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._blocked += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._blocked:
            self._blocked -= 1

    def handle_data(self, data: str) -> None:
        if not self._blocked:
            self.parts.append(data)


def _plain_text(value: str, max_chars: int = 500) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except (ValueError, AssertionError):
        return ""
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()[:max_chars]


def _ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period]) / period
    result[period - 1] = current
    alpha = 2.0 / (period + 1)
    for index in range(period, len(values)):
        current = alpha * values[index] + (1 - alpha) * current
        result[index] = current
    return result


def _rsi(values: list[float], period: int = 14) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return result
    gains = [max(values[i] - values[i - 1], 0.0) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], 0.0) for i in range(1, len(values))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def value(gain: float, loss: float) -> float:
        if loss == 0:
            return 50.0 if gain == 0 else 100.0
        relative_strength = gain / loss
        return 100.0 - (100.0 / (1.0 + relative_strength))

    result[period] = value(avg_gain, avg_loss)
    for index in range(period + 1, len(values)):
        change_index = index - 1
        avg_gain = ((period - 1) * avg_gain + gains[change_index]) / period
        avg_loss = ((period - 1) * avg_loss + losses[change_index]) / period
        result[index] = value(avg_gain, avg_loss)
    return result


def _ema_optional(values: list[float | None], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    valid_indices = [index for index, value in enumerate(values) if value is not None]
    if len(valid_indices) < period:
        return result
    seed_indices = valid_indices[:period]
    if seed_indices != list(range(seed_indices[0], seed_indices[0] + period)):
        return result
    current = sum(float(values[index]) for index in seed_indices) / period
    seed_index = seed_indices[-1]
    result[seed_index] = current
    alpha = 2.0 / (period + 1)
    for index in valid_indices[period:]:
        if values[index] is None:
            continue
        current = alpha * float(values[index]) + (1 - alpha) * current
        result[index] = current
    return result


def _macd(values: list[float]) -> tuple[list[float | None], list[float | None]]:
    fast = _ema(values, 12)
    slow = _ema(values, 26)
    line: list[float | None] = [
        (fast[i] - slow[i]) if fast[i] is not None and slow[i] is not None else None
        for i in range(len(values))
    ]
    signal = _ema_optional(line, 9)
    return line, signal


def fetch_market_candles(
    exchange: str,
    symbol: str,
    limit: int = CANDLE_LIMIT,
    interval: str = CANDLE_INTERVAL,
) -> list[list]:
    exchange = exchange.lower()
    interval = interval.lower()
    if interval not in TIMEFRAME_SPECS:
        raise MarketDataUnavailable("Unsupported candle interval")
    venue_interval = TIMEFRAME_SPECS[interval][exchange] if exchange in {"bitget", "mexc"} else None
    if venue_interval is None:
        raise MarketDataUnavailable("Unsupported exchange")
    if exchange == "bitget":
        query = urllib.parse.urlencode(
            {"symbol": symbol, "granularity": venue_interval, "limit": min(limit, 1000)}
        )
        url = f"{BITGET_CANDLES_URL}?{query}"
    else:
        query = urllib.parse.urlencode(
            {"symbol": symbol, "interval": venue_interval, "limit": min(limit, 500)}
        )
        url = f"{MEXC_CANDLES_URL}?{query}"

    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read(500_000)
    except urllib.error.HTTPError as exc:
        if exc.code in (418, 429):
            raise MarketRateLimited(f"{exchange} requested a scan pause (HTTP {exc.code})") from None
        raise MarketDataUnavailable(f"{exchange} candle request failed (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MarketDataUnavailable(f"{exchange} candle request failed") from exc

    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataUnavailable(f"{exchange} returned invalid candle data") from exc
    if exchange == "bitget":
        if not isinstance(payload, dict) or str(payload.get("code")) != "00000":
            raise MarketDataUnavailable("Bitget returned no candle data")
        rows = payload.get("data") or []
    else:
        if not isinstance(payload, list):
            raise MarketDataUnavailable("MEXC returned no candle data")
        rows = payload
    if not isinstance(rows, list) or not rows:
        raise MarketDataUnavailable(f"{exchange} returned no candles for this pair")
    return rows


def fetch_bitget_candles(symbol: str, limit: int = CANDLE_LIMIT) -> list[list]:
    """Backward-compatible wrapper for the Bitget-only market-data command."""
    return fetch_market_candles("bitget", symbol, limit)


_SCAN_EXCLUDED_BASES = {
    "USDT", "USDC", "DAI", "USDE", "USDS", "FDUSD", "TUSD", "PYUSD",
    "USDD", "EURI", "USDY", "SUSDE", "BUSD", "USDP", "FRAX", "GUSD",
    "USTC", "EURT", "XAUT", "PAXG", "GOLD", "SILVER", "XAG", "OIL",
    "WTI", "BRENT", "SPX", "NDX", "VIX", "DJI", "DXY",
}
_SCAN_LEVERAGED_SUFFIXES = ("3L", "3S", "5L", "5S", "UP", "DOWN", "BULL", "BEAR")


def fetch_market_tickers(exchange: str) -> list[dict]:
    """Fetch the public all-pairs Spot ticker snapshot for one venue."""
    exchange = exchange.lower()
    if exchange == "bitget":
        url = BITGET_TICKERS_URL
    elif exchange == "mexc":
        url = MEXC_TICKERS_URL
    else:
        raise MarketDataUnavailable("Unsupported exchange")

    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read(4_000_000)
    except urllib.error.HTTPError as exc:
        if exc.code in (418, 429):
            raise MarketRateLimited(f"{exchange} requested a scan pause (HTTP {exc.code})") from None
        raise MarketDataUnavailable(f"{exchange} ticker request failed (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MarketDataUnavailable(f"{exchange} ticker request failed") from exc

    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MarketDataUnavailable(f"{exchange} returned invalid ticker data") from exc

    if exchange == "bitget":
        if not isinstance(payload, dict) or str(payload.get("code")) != "00000":
            raise MarketDataUnavailable("Bitget returned no ticker data")
        rows = payload.get("data") or []
    else:
        rows = payload
    if not isinstance(rows, list):
        raise MarketDataUnavailable(f"{exchange} returned no ticker list")
    return [row for row in rows if isinstance(row, dict)]


def _ticker_turnover(exchange: str, ticker: dict) -> tuple[float, float] | None:
    """Return (last price, approximate USDT turnover) from a venue ticker."""
    try:
        last = float(ticker.get("lastPr") if exchange == "bitget" else ticker.get("lastPrice"))
        quote_volume = ticker.get("usdtVolume") if exchange == "bitget" else ticker.get("quoteVolume")
        turnover = float(quote_volume or 0)
        if turnover <= 0:
            base_volume = float(ticker.get("baseVolume" if exchange == "bitget" else "volume") or 0)
            turnover = base_volume * last
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(value) for value in (last, turnover)) or last <= 0 or turnover <= 0:
        return None
    return last, turnover


def build_scan_universe(
    exchange: str, tickers: list[dict], max_symbols: int | None = None
) -> list[dict[str, float | str]]:
    """Build the liquid, active USDT Spot universe from the venue's live tickers."""
    exchange = exchange.lower()
    universe: dict[str, dict[str, float | str]] = {}
    for ticker in tickers:
        symbol = str(ticker.get("symbol", "")).upper()
        if not re.fullmatch(r"[A-Z0-9]{1,30}USDT", symbol):
            continue
        base = symbol[:-4]
        if base in _SCAN_EXCLUDED_BASES or base.endswith(_SCAN_LEVERAGED_SUFFIXES):
            continue
        market = _ticker_turnover(exchange, ticker)
        if market is None:
            continue
        last, turnover = market
        universe[symbol] = {"symbol": symbol, "last": last, "turnover": turnover}

    ordered = sorted(universe.values(), key=lambda item: (-float(item["turnover"]), str(item["symbol"])))
    return ordered[:max_symbols] if max_symbols is not None else ordered


class _ScanRateGate:
    """Space public candle requests to stay well below documented API limits."""

    def __init__(self, interval_seconds: float):
        self.interval_seconds = max(0.0, interval_seconds)
        self._next_request = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next_request - now
            if delay > 0:
                time.sleep(delay)
            self._next_request = max(self._next_request, time.monotonic()) + self.interval_seconds


def scan_market(
    exchange: str,
    intervals: tuple[str, ...] | list[str] = TIMEFRAME_ORDER,
    max_symbols: int | None = None,
    workers: int = SCAN_WORKERS,
    request_interval_seconds: float = SCAN_REQUEST_INTERVAL_SECONDS,
) -> dict:
    """Analyze every eligible USDT Spot pair (or a test/caller-specified cap)."""
    exchange = exchange.lower()
    intervals = tuple(interval.lower() for interval in intervals)
    if exchange not in {"bitget", "mexc"} or not intervals or any(
        interval not in TIMEFRAME_SPECS for interval in intervals
    ):
        raise MarketDataUnavailable("Unsupported scan request")

    tickers = fetch_market_tickers(exchange)
    universe = build_scan_universe(exchange, tickers)
    universe_count = len(universe)
    selected = universe[:max_symbols] if max_symbols is not None else universe
    if not selected:
        raise MarketDataUnavailable(f"{exchange} has no eligible USDT Spot pairs")

    stop_event = threading.Event()
    gate = _ScanRateGate(request_interval_seconds)

    def scan_pair(item: dict[str, float | str]):
        symbol = str(item["symbol"])
        values: dict[str, MarketSignal | None] = {}
        requests = 0
        failures = 0
        for interval in intervals:
            if stop_event.is_set():
                values[interval] = None
                continue
            gate.wait()
            if stop_event.is_set():
                values[interval] = None
                continue
            requests += 1
            try:
                rows = fetch_market_candles(exchange, symbol, interval=interval)
                values[interval] = analyze_candles(
                    rows, symbol, exchange=exchange, interval=interval
                )
            except MarketRateLimited:
                stop_event.set()
                values[interval] = None
                failures += 1
            except (MarketDataUnavailable, ValueError, OSError, TimeoutError, ConnectionError):
                values[interval] = None
                failures += 1
        return symbol, values, requests, failures

    signals: dict[str, dict[str, MarketSignal | None]] = {}
    attempted_symbols = 0
    failed_periods = 0
    max_workers = max(1, min(int(workers), len(selected)))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(scan_pair, item): item for item in selected}
        for future in as_completed(futures):
            try:
                symbol, values, requests, failures = future.result()
            except Exception:
                symbol = str(futures[future]["symbol"])
                signals[symbol] = {interval: None for interval in intervals}
                attempted_symbols += 1
                failed_periods += len(intervals)
                continue
            signals[symbol] = values
            attempted_symbols += bool(requests)
            failed_periods += failures

    return {
        "exchange": exchange,
        "universe_count": universe_count,
        "selected_count": len(selected),
        "attempted_symbols": attempted_symbols,
        "failed_periods": failed_periods,
        "rate_limited": stop_event.is_set(),
        "intervals": intervals,
        "signals": signals,
        "turnover": {str(item["symbol"]): float(item["turnover"]) for item in selected},
    }


def _sign(value: float) -> int:
    return 1 if value > 0 else -1 if value < 0 else 0


def _classify_score(score: int) -> str:
    if score >= 4:
        return "strong_bull"
    if score == 3:
        return "moderate_bull"
    if score == 2:
        return "weak_bull"
    if score <= -4:
        return "strong_bear"
    if score == -3:
        return "moderate_bear"
    if score == -2:
        return "weak_bear"
    return "neutral"


def analyze_candles(
    rows: list[list],
    symbol: str,
    now_ms: int | None = None,
    exchange: str = "bitget",
    interval: str = CANDLE_INTERVAL,
) -> MarketSignal:
    interval = interval.lower()
    if interval not in TIMEFRAME_SPECS:
        raise MarketDataUnavailable("Unsupported candle interval")
    interval_ms = TIMEFRAME_SPECS[interval]["duration_ms"]
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    candles: dict[int, tuple[float, float, float]] = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        try:
            open_ms = int(row[0])
            high, low, close = float(row[2]), float(row[3]), float(row[4])
        except (TypeError, ValueError, OverflowError):
            continue
        if (
            open_ms >= 0
            and all(math.isfinite(value) for value in (high, low, close))
            and high >= close >= low > 0
        ):
            candles[open_ms] = (high, low, close)

    closed = sorted(
        (
            (open_ms, high, low, close)
            for open_ms, (high, low, close) in candles.items()
            if open_ms + interval_ms <= now_ms
        ),
        key=lambda item: item[0],
    )
    if len(closed) < 60:
        raise MarketDataUnavailable("Too few completed candles")
    if any(closed[i][0] - closed[i - 1][0] > 3 * interval_ms for i in range(1, len(closed))):
        raise MarketDataUnavailable("Candle history contains a large gap")

    candle_open_ms, _, _, close = closed[-1]
    if now_ms - (candle_open_ms + interval_ms) > 2 * interval_ms:
        raise MarketDataUnavailable("Latest completed candle is stale")

    closes = [candle[3] for candle in closed]
    ema20 = _ema(closes, 20)[-1]
    ema50 = _ema(closes, 50)[-1]
    rsi14 = _rsi(closes, 14)[-1]
    macd_line, macd_signals = _macd(closes)
    macd_value = macd_line[-1]
    signal_value = macd_signals[-1]
    if None in (ema20, ema50, rsi14, macd_value, signal_value):
        raise MarketDataUnavailable("Indicators could not be calculated")

    true_ranges = [closed[0][1] - closed[0][2]]
    for index in range(1, len(closed)):
        _, high, low, _ = closed[index]
        prior_close = closed[index - 1][3]
        true_ranges.append(max(high - low, abs(high - prior_close), abs(low - prior_close)))
    if len(true_ranges) < 14:
        raise MarketDataUnavailable("ATR history is insufficient")
    atr14 = sum(true_ranges[:14]) / 14
    for true_range in true_ranges[14:]:
        atr14 = (13 * atr14 + true_range) / 14
    if not math.isfinite(atr14) or atr14 <= 0:
        raise MarketDataUnavailable("ATR could not be calculated")

    score = (
        _sign(close - float(ema20))
        + _sign(float(ema20) - float(ema50))
        + (1 if float(rsi14) >= 55 else -1 if float(rsi14) <= 45 else 0)
        + _sign(float(macd_value) - float(signal_value))
        + _sign(float(macd_value))
    )
    label = _classify_score(score)

    direction = 1 if score >= 2 else -1 if score <= -2 else 0
    stop_loss: float | None = None
    targets: tuple[float, ...] = ()
    if direction:
        risk_unit = 1.5 * atr14
        candidate_stop = close - direction * risk_unit
        if candidate_stop <= 0 or not math.isfinite(candidate_stop):
            raise MarketDataUnavailable("ATR risk levels are invalid for this price")
        stop_loss = candidate_stop
        targets = tuple(close + direction * risk_unit * multiple for multiple in range(1, 6))

    return MarketSignal(
        exchange=exchange.lower(),
        symbol=symbol,
        label=label,
        score=score,
        close=close,
        ema20=float(ema20),
        ema50=float(ema50),
        rsi14=float(rsi14),
        macd=float(macd_value),
        macd_signal=float(signal_value),
        atr14=atr14,
        stop_loss=stop_loss,
        targets=targets,
        candle_open_ms=candle_open_ms,
        interval=interval,
    )


def _format_number(value: float | None, language: str, places: int = 6) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    decimals = places
    if 0 < abs(value) < 1:
        decimals = max(decimals, min(16, math.ceil(-math.log10(abs(value))) + 2))
    rendered = f"{value:,.{decimals}f}".rstrip("0").rstrip(".")
    if language in {"tr", "de", "es", "ru"}:
        rendered = rendered.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return rendered


def _format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def render_signal(signal: MarketSignal, language: str) -> str:
    phrases = SIGNAL_CARD_TEXT.get(language, SIGNAL_CARD_TEXT["tr"])
    category = phrases["categories"].get(signal.label, phrases["categories"]["neutral"])
    quote = next(
        (asset for asset in ("USDT", "USDC", "BTC", "ETH", "EUR") if signal.symbol.endswith(asset)),
        "",
    )
    quote_suffix = f" {quote}" if quote else ""
    interval_ms = TIMEFRAME_SPECS[signal.interval]["duration_ms"]
    candle_time = datetime.fromtimestamp(
        (signal.candle_open_ms + interval_ms) / 1000, tz=timezone.utc
    )
    values = {
        "exchange": "MEXC" if signal.exchange == "mexc" else "Bitget" if signal.exchange == "bitget" else signal.exchange,
        "symbol": signal.symbol,
        "interval": signal.interval,
        "score": f"{signal.score:+d}",
        "close": _format_number(signal.close, language),
        "ema20": _format_number(signal.ema20, language),
        "ema50": _format_number(signal.ema50, language),
        "rsi": _format_number(signal.rsi14, language, 2),
        "macd": _format_number(signal.macd, language),
        "macd_signal": _format_number(signal.macd_signal, language),
        "atr": _format_number(signal.atr14, language),
        "price": _format_number(signal.close, language),
        "quote": quote,
        "time": candle_time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    lines = [
        phrases["title"].format(**values),
        category,
        phrases["score"].format(**values),
        phrases["indicators"].format(**values),
        phrases["timestamp"].format(**values),
    ]

    bullish = signal.label.endswith("_bull")
    bearish = signal.label.endswith("_bear")
    if bullish:
        lines.extend(
            (
                phrases["entry_bull"].format(**values),
                phrases["stop_bull"].format(price=_format_number(signal.stop_loss, language), quote=quote_suffix),
                phrases["targets_bull"],
            )
        )
        lines.extend(
            f"{index}R: {_format_number(target, language)}{quote_suffix}"
            for index, target in enumerate(signal.targets, start=1)
        )
    elif bearish:
        lines.extend(
            (
                phrases["entry_bear"].format(**values),
                phrases["stop_bear"].format(price=_format_number(signal.stop_loss, language), quote=quote_suffix),
                phrases["targets_bear"],
            )
        )
        lines.extend(
            f"{index}R: {_format_number(target, language)}{quote_suffix}"
            for index, target in enumerate(signal.targets, start=1)
        )
    else:
        lines.append(phrases["neutral_levels"])

    lines.extend((phrases["formula"], phrases["score_warning"]))
    return "\n".join(lines)


def render_signal_group(
    symbol: str,
    exchange: str,
    intervals: tuple[str, ...] | list[str],
    signals: dict[str, MarketSignal | None],
    language: str,
) -> str:
    """Render an ordered multi-timeframe Spot view with one compact section per interval."""
    phrases = SIGNAL_GROUP_TEXT.get(language, SIGNAL_GROUP_TEXT["tr"])
    categories = SIGNAL_CARD_TEXT.get(language, SIGNAL_CARD_TEXT["tr"])["categories"]
    exchange_name = "MEXC" if exchange == "mexc" else "Bitget"
    quote = next(
        (asset for asset in ("USDT", "USDC", "BTC", "ETH", "EUR") if symbol.endswith(asset)),
        "",
    )
    quote_suffix = f" {quote}" if quote else ""
    summary = []
    for interval in intervals:
        signal = signals.get(interval)
        if signal is None:
            summary.append(f"{interval}: —")
        else:
            summary.append(f"{interval}: {categories.get(signal.label, categories['neutral'])}")

    lines = [
        phrases["title"].format(exchange=exchange_name, symbol=symbol),
        phrases["summary"].format(summary=" · ".join(summary)),
    ]
    for interval in intervals:
        signal = signals.get(interval)
        lines.append("──────────")
        if signal is None:
            lines.append(phrases["unavailable"].format(interval=interval))
            continue

        category = categories.get(signal.label, categories["neutral"])
        lines.append(
            phrases["row"].format(interval=interval, category=category, score=f"{signal.score:+d}")
        )
        lines.append(
            phrases["indicators"].format(
                close=_format_number(signal.close, language),
                quote=quote,
                ema20=_format_number(signal.ema20, language),
                ema50=_format_number(signal.ema50, language),
                rsi=_format_number(signal.rsi14, language, 2),
                macd=_format_number(signal.macd, language),
                macd_signal=_format_number(signal.macd_signal, language),
                atr=_format_number(signal.atr14, language),
            )
        )
        bullish = signal.label.endswith("_bull")
        bearish = signal.label.endswith("_bear")
        if bullish or bearish:
            candle_time = datetime.fromtimestamp(
                (signal.candle_open_ms + TIMEFRAME_SPECS[interval]["duration_ms"]) / 1000,
                tz=timezone.utc,
            ).strftime("%Y-%m-%d %H:%M")
            lines.append(phrases["time"].format(time=candle_time))
            if bullish:
                lines.append(
                    phrases["entry_bull"].format(
                        price=_format_number(signal.close, language), quote=quote
                    )
                )
                lines.append(
                    phrases["stop_bull"].format(
                        price=_format_number(signal.stop_loss, language), quote=quote_suffix
                    )
                )
                target_phrase = phrases["targets_bull"]
            else:
                lines.append(
                    phrases["entry_bear"].format(
                        price=_format_number(signal.close, language), quote=quote
                    )
                )
                lines.append(
                    phrases["stop_bear"].format(
                        price=_format_number(signal.stop_loss, language), quote=quote_suffix
                    )
                )
                target_phrase = phrases["targets_bear"]
            targets = " · ".join(
                f"T{index}: {_format_number(target, language)}{quote_suffix}"
                for index, target in enumerate(signal.targets, start=1)
            )
            lines.append(target_phrase.format(targets=targets))
        else:
            lines.append(phrases["neutral"])

    lines.extend(("──────────", phrases["warning"]))
    return "\n".join(lines)


def render_market_scan(scan: dict, language: str, max_each_direction: int = 10) -> str:
    """Render the strongest multi-timeframe Spot candidates from an exchange scan."""
    language = language if language in SIGNAL_SCAN_TEXT else "tr"
    phrases = SIGNAL_SCAN_TEXT[language]
    categories = SIGNAL_CARD_TEXT[language]["categories"]
    exchange = "MEXC" if scan.get("exchange") == "mexc" else "Bitget"
    intervals = tuple(scan.get("intervals") or TIMEFRAME_ORDER)
    signals = scan.get("signals") or {}
    turnover = scan.get("turnover") or {}
    attempted = int(scan.get("attempted_symbols", 0))
    universe = int(scan.get("universe_count", 0))
    failures = int(scan.get("failed_periods", 0))
    interval_text = "/".join(intervals)

    def side_candidates(direction: str) -> list[tuple[tuple, str, dict, MarketSignal]]:
        sign = 1 if direction == "bull" else -1
        results = []
        for symbol, per_interval in signals.items():
            available = [per_interval.get(interval) for interval in intervals]
            directional = [
                signal for signal in available
                if signal is not None
                and signal.label.endswith("_bull" if sign > 0 else "_bear")
            ]
            if not directional:
                continue
            opposing = sum(
                1 for signal in available
                if signal is not None
                and signal.label.endswith("_bear" if sign > 0 else "_bull")
            )
            anchor = max(directional, key=lambda signal: sign * signal.score)
            total_alignment = sum(sign * signal.score for signal in available if signal is not None)
            rank = (
                len(directional) - opposing,
                len(directional),
                total_alignment,
                float(turnover.get(symbol, 0.0)),
            )
            results.append((rank, symbol, per_interval, anchor))
        return sorted(results, key=lambda item: item[0], reverse=True)[:max_each_direction]

    bullish = side_candidates("bull")
    bearish = side_candidates("bear")
    lines = [
        phrases["title"].format(exchange=exchange),
        phrases["coverage"].format(
            attempted=attempted,
            universe=universe,
            intervals=interval_text,
            failures=failures,
        ),
    ]
    if scan.get("rate_limited"):
        lines.append(phrases["limited"])

    def append_candidates(heading: str, items: list[tuple[tuple, str, dict, MarketSignal]], direction: str) -> None:
        if not items:
            return
        lines.extend(("──────────", heading))
        for _rank, symbol, per_interval, anchor in items:
            alignment = " · ".join(
                f"{interval} {categories.get(per_interval[interval].label, categories['neutral'])}"
                if per_interval.get(interval) is not None else f"{interval} —"
                for interval in intervals
            )
            volume = _format_number(float(turnover.get(symbol, 0.0)), language, 0)
            stop = _format_number(anchor.stop_loss, language)
            lines.append(
                f"• {symbol} | {categories.get(anchor.label, categories['neutral'])} "
                f"({anchor.score:+d}) | " + alignment
            )
            lines.append(
                f"  {phrases['turnover']}: {volume} USDT · "
                f"{(phrases['entry'] if direction == 'bull' else phrases['bear_entry']).format(interval=anchor.interval, price=_format_number(anchor.close, language), stop=stop)}"
            )
            levels = " · ".join(
                f"{index}R: {_format_number(target, language)}"
                for index, target in enumerate(anchor.targets, start=1)
            )
            lines.append(
                f"  {phrases['targets'] if direction == 'bull' else phrases['down_targets']} {levels}"
            )

    append_candidates(phrases["bull"], bullish, "bull")
    append_candidates(phrases["bear"], bearish, "bear")
    if not bullish and not bearish:
        lines.append(phrases["empty"])
    lines.extend(("──────────", phrases["warning"]))
    return "\n".join(line for line in lines if line)


def _parse_pubdate(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _validated_article_url(value: str, expected_host: str) -> str | None:
    try:
        parsed = urllib.parse.urlsplit(value.strip())
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.hostname != expected_host or parsed.username or parsed.password:
        return None
    return urllib.parse.urlunsplit(("https", expected_host, parsed.path, "", ""))


def _fetch_feed(source: dict[str, str]) -> bytes:
    request = urllib.request.Request(
        source["url"],
        headers={
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read(MAX_RSS_BYTES + 1)
    if len(body) > MAX_RSS_BYTES:
        raise NewsUnavailable("RSS feed exceeded the size limit")
    return body


def parse_airdrop_feed(
    body: bytes, source: dict[str, str], now: datetime | None = None
) -> list[AirdropArticle]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise NewsUnavailable("RSS feed could not be parsed") from exc

    candidates = root.findall(".//item")
    if not candidates:
        candidates = [element for element in root.iter() if element.tag.rsplit("}", 1)[-1] == "entry"]

    dated: list[tuple[datetime, str, str, str]] = []
    for item in candidates:
        values: dict[str, str] = {}
        for child in list(item):
            key = child.tag.rsplit("}", 1)[-1].lower()
            text = child.text or ""
            if key == "link" and not text:
                text = child.attrib.get("href", "")
            if key not in values and text:
                values[key] = text.strip()
        title = _plain_text(values.get("title", ""), 220)
        published = _parse_pubdate(values.get("pubdate") or values.get("published") or values.get("updated", ""))
        link = _validated_article_url(values.get("link", ""), source["host"])
        description = _plain_text(values.get("description") or values.get("summary", ""), 1000)
        if published is None or not title or link is None:
            continue
        if published > now + timedelta(minutes=5):
            continue
        dated.append((published, title, link, description))

    if not dated:
        raise NewsUnavailable("RSS feed contained no valid dated articles")
    newest = max(item[0] for item in dated)
    if now - newest > MAX_RSS_AGE:
        raise NewsUnavailable("RSS feed is stale")

    results: list[AirdropArticle] = []
    for published, title, link, description in dated:
        if now - published > MAX_ARTICLE_AGE:
            continue
        if _AIRDROP_KEYWORDS.search(title) or _AIRDROP_KEYWORDS.search(description):
            results.append(AirdropArticle(source["name"], title, link, published))
    return results


def fetch_airdrop_articles(
    now: datetime | None = None, max_articles: int = 5
) -> tuple[list[AirdropArticle], int]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    articles: list[AirdropArticle] = []
    live_sources = 0
    for source in RSS_SOURCES:
        try:
            articles.extend(parse_airdrop_feed(_fetch_feed(source), source, now))
            live_sources += 1
        except (NewsUnavailable, urllib.error.URLError, TimeoutError, OSError, ValueError, ET.ParseError):
            continue

    if live_sources == 0:
        raise NewsUnavailable("No fresh RSS source available")

    articles.sort(key=lambda article: article.published, reverse=True)
    unique: list[AirdropArticle] = []
    seen: set[str] = set()
    for article in articles:
        if article.url in seen:
            continue
        seen.add(article.url)
        unique.append(article)
        if len(unique) >= max_articles:
            break
    return unique, live_sources


def render_airdrop_news(
    articles: list[AirdropArticle], live_sources: int, language: str
) -> str:
    phrases = AIRDROP_TEXT.get(language, AIRDROP_TEXT["tr"])
    lines = [phrases["title"], phrases["source_count"].format(count=live_sources)]
    if articles:
        for article in articles:
            lines.extend(
                (
                    "",
                    f"[{_format_datetime(article.published)}] {article.title}",
                    f"{article.source} — {phrases['article_link']}: {article.url}",
                )
            )
    else:
        lines.extend(("", phrases["empty"]))
    lines.extend(
        (
            "",
            f"{phrases['catalog_link']}: {AIRDROP_CATALOG_URL}",
            "",
            phrases["notice"],
        )
    )
    return "\n".join(lines)


def render_airdrop_unavailable(language: str) -> str:
    phrases = AIRDROP_TEXT.get(language, AIRDROP_TEXT["tr"])
    return "\n\n".join(
        (
            phrases["unavailable"],
            f"{phrases['catalog_link']}: {AIRDROP_CATALOG_URL}",
            phrases["notice"],
        )
    )
