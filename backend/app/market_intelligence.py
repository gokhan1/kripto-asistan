"""Read-only Bitget Spot signals and source-linked crypto airdrop news."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BITGET_CANDLES_URL = "https://api.bitget.com/api/v2/spot/market/candles"
CANDLE_INTERVAL = "1h"
CANDLE_MS = 60 * 60 * 1000
CANDLE_LIMIT = 120
MAX_CANDLE_AGE_MS = 2 * CANDLE_MS
MAX_RSS_AGE = timedelta(hours=72)
MAX_ARTICLE_AGE = timedelta(days=14)
MAX_RSS_BYTES = 1_500_000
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


class NewsUnavailable(ValueError):
    """Raised when no RSS source can provide a fresh, parseable feed."""


@dataclass(frozen=True)
class MarketSignal:
    symbol: str
    label: str
    close: float
    ema20: float
    ema50: float
    rsi14: float
    macd: float
    macd_signal: float
    candle_open_ms: int
    source: str = "Bitget Spot"
    interval: str = CANDLE_INTERVAL


@dataclass(frozen=True)
class AirdropArticle:
    source: str
    title: str
    url: str
    published: datetime


SIGNAL_TEXT = {
    "tr": {
        "title": "Bitget Spot teknik sinyali",
        "buy": "AL koşulları oluştu (yükseliş eğilimi)",
        "sell": "SAT / riski azalt koşulları oluştu (düşüş eğilimi)",
        "wait": "BEKLE — göstergeler aynı yönde değil",
        "close": "Son kapanmış saatlik mum",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / sinyal: {macd} / {macd_signal}",
        "buy_rule": "Al koşulu: kapanış > EMA20 > EMA50, RSI 50–70 ve MACD > sinyal. Bu teknik görünüm, yükselişin sürmesini garanti etmez.",
        "sell_rule": "Sat koşulu: kapanış < EMA20 < EMA50, RSI < 50 ve MACD < sinyal. Spotta bu, kısa pozisyon değil; elde tutulan varlık için risk azaltma uyarısıdır.",
        "wait_rule": "Bekle: al/sat koşullarının tamamı birlikte oluşmadı; bu nedenle yönlü sinyal verilmedi.",
        "invalidation_buy": "İzleme/bozulma eşiği: saatlik kapanış EMA50 altına inerse yükseliş koşulu geçersiz sayılır.",
        "invalidation_sell": "İzleme/bozulma eşiği: saatlik kapanış EMA50 üzerine çıkarsa düşüş koşulu geçersiz sayılır.",
        "invalidation_wait": "Yönlü kurulum yok; yeni bir tamamlanmış mumda yeniden değerlendirin.",
        "risk": "Bilgilendirme amaçlı, tek borsa ve yalnızca teknik göstergeler. Garanti veya kişisel yatırım tavsiyesi değildir; bot emir göndermez.",
        "unavailable": "{symbol} için yeterli, güncel ve tamamlanmış Bitget Spot mum verisi alınamadı; sinyal üretilmedi.",
    },
    "en": {
        "title": "Bitget Spot technical signal",
        "buy": "BUY conditions met (upward trend setup)",
        "sell": "SELL / reduce-risk conditions met (downward trend setup)",
        "wait": "WAIT — indicators are not aligned",
        "close": "Last completed 1-hour candle",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / signal: {macd} / {macd_signal}",
        "buy_rule": "Buy rule: close > EMA20 > EMA50, RSI 50–70, and MACD > signal. This technical setup does not guarantee continuation.",
        "sell_rule": "Sell rule: close < EMA20 < EMA50, RSI < 50, and MACD < signal. For Spot this means a risk-reduction warning for a holding, not a short position.",
        "wait_rule": "Wait: not all buy or sell conditions are present together, so no directional signal is issued.",
        "invalidation_buy": "Invalidation watch: a 1-hour close below EMA50 invalidates the bullish setup.",
        "invalidation_sell": "Invalidation watch: a 1-hour close above EMA50 invalidates the bearish setup.",
        "invalidation_wait": "No directional setup; reassess after a new completed candle.",
        "risk": "Informational, single-exchange and technical-indicator-only. Not a guarantee or personal investment advice; the bot places no orders.",
        "unavailable": "Could not retrieve enough fresh, completed Bitget Spot candles for {symbol}; no signal was generated.",
    },
    "es": {
        "title": "Señal técnica de Bitget Spot",
        "buy": "Se cumplen las condiciones de COMPRA (sesgo alcista)",
        "sell": "Se cumplen las condiciones de VENTA / reducir riesgo (sesgo bajista)",
        "wait": "ESPERAR — los indicadores no están alineados",
        "close": "Última vela horaria cerrada",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / señal: {macd} / {macd_signal}",
        "buy_rule": "Regla de compra: cierre > EMA20 > EMA50, RSI 50–70 y MACD > señal. Esta configuración no garantiza continuidad.",
        "sell_rule": "Regla de venta: cierre < EMA20 < EMA50, RSI < 50 y MACD < señal. En Spot indica reducir riesgo de una posición, no abrir un corto.",
        "wait_rule": "Esperar: no coinciden todas las condiciones de compra ni de venta; no se emite una señal direccional.",
        "invalidation_buy": "Invalidación: un cierre horario por debajo de EMA50 invalida la configuración alcista.",
        "invalidation_sell": "Invalidación: un cierre horario por encima de EMA50 invalida la configuración bajista.",
        "invalidation_wait": "Sin configuración direccional; reevalúa tras una nueva vela cerrada.",
        "risk": "Informativo, de una sola plataforma y solo técnico. No es garantía ni asesoramiento personal; el bot no envía órdenes.",
        "unavailable": "No se obtuvieron suficientes velas cerradas y recientes de Bitget Spot para {symbol}; no se generó señal.",
    },
    "de": {
        "title": "Technisches Bitget-Spot-Signal",
        "buy": "KAUF-Bedingungen erfüllt (Aufwärtstrend-Setup)",
        "sell": "VERKAUF / Risiko reduzieren erfüllt (Abwärtstrend-Setup)",
        "wait": "WARTEN — Indikatoren sind nicht abgestimmt",
        "close": "Letzte abgeschlossene Stundenkerze",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / Signal: {macd} / {macd_signal}",
        "buy_rule": "Kaufregel: Schlusskurs > EMA20 > EMA50, RSI 50–70 und MACD > Signal. Das Setup garantiert keine Fortsetzung.",
        "sell_rule": "Verkaufsregel: Schlusskurs < EMA20 < EMA50, RSI < 50 und MACD < Signal. Bei Spot ist dies ein Risikohinweis für Bestände, kein Short-Signal.",
        "wait_rule": "Warten: Nicht alle Kauf- oder Verkaufskriterien liegen gleichzeitig vor; kein Richtungssignal.",
        "invalidation_buy": "Ungültig: Ein Stundenschluss unter EMA50 hebt das bullische Setup auf.",
        "invalidation_sell": "Ungültig: Ein Stundenschluss über EMA50 hebt das bärische Setup auf.",
        "invalidation_wait": "Kein Richtungssignal; nach einer neuen abgeschlossenen Kerze erneut prüfen.",
        "risk": "Nur Information, eine Börse und technische Indikatoren. Keine Garantie oder persönliche Anlageberatung; der Bot sendet keine Orders.",
        "unavailable": "Für {symbol} konnten nicht genügend aktuelle, abgeschlossene Bitget-Spot-Kerzen abgerufen werden; kein Signal erstellt.",
    },
    "ru": {
        "title": "Технический сигнал Bitget Spot",
        "buy": "Условия ПОКУПКИ выполнены (восходящий сценарий)",
        "sell": "Условия ПРОДАЖИ / снижения риска выполнены (нисходящий сценарий)",
        "wait": "ОЖИДАНИЕ — индикаторы не согласованы",
        "close": "Последняя закрытая часовая свеча",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / сигнал: {macd} / {macd_signal}",
        "buy_rule": "Правило покупки: закрытие > EMA20 > EMA50, RSI 50–70 и MACD > сигнала. Сценарий не гарантирует продолжения роста.",
        "sell_rule": "Правило продажи: закрытие < EMA20 < EMA50, RSI < 50 и MACD < сигнала. Для Spot это предупреждение о снижении риска, а не короткая позиция.",
        "wait_rule": "Ожидание: условия покупки или продажи совпали не полностью; направленный сигнал не выдан.",
        "invalidation_buy": "Отмена сценария: закрытие часа ниже EMA50 отменяет бычий сценарий.",
        "invalidation_sell": "Отмена сценария: закрытие часа выше EMA50 отменяет медвежий сценарий.",
        "invalidation_wait": "Направленного сценария нет; оцените ситуацию после новой закрытой свечи.",
        "risk": "Информация, одна биржа и только технические индикаторы. Не гарантия и не персональная рекомендация; бот не отправляет ордера.",
        "unavailable": "Не удалось получить достаточно свежих закрытых свечей Bitget Spot для {symbol}; сигнал не сформирован.",
    },
    "ar": {
        "title": "إشارة فنية من Bitget Spot",
        "buy": "تحققت شروط الشراء (اتجاه صاعد محتمل)",
        "sell": "تحققت شروط البيع / خفض المخاطر (اتجاه هابط محتمل)",
        "wait": "انتظار — المؤشرات غير متوافقة",
        "close": "آخر شمعة ساعة مكتملة",
        "indicators": "EMA20 / EMA50: {ema20} / {ema50}\nRSI14: {rsi}\nMACD / الإشارة: {macd} / {macd_signal}",
        "buy_rule": "قاعدة الشراء: الإغلاق > EMA20 > EMA50، وRSI بين 50 و70، وMACD أعلى من الإشارة. لا يضمن هذا استمرار الصعود.",
        "sell_rule": "قاعدة البيع: الإغلاق < EMA20 < EMA50، وRSI < 50، وMACD أدنى من الإشارة. في Spot هو تنبيه لخفض مخاطر الحيازة وليس صفقة بيع على المكشوف.",
        "wait_rule": "انتظار: لم تجتمع جميع شروط الشراء أو البيع؛ لم تصدر إشارة اتجاهية.",
        "invalidation_buy": "إبطال الإعداد: إغلاق ساعة أسفل EMA50 يلغي الإعداد الصاعد.",
        "invalidation_sell": "إبطال الإعداد: إغلاق ساعة أعلى EMA50 يلغي الإعداد الهابط.",
        "invalidation_wait": "لا يوجد إعداد اتجاهي؛ أعد التقييم بعد شمعة مكتملة جديدة.",
        "risk": "معلومات فقط، من منصة واحدة وبمؤشرات فنية فقط. ليست ضماناً أو نصيحة استثمارية شخصية؛ البوت لا يرسل أوامر.",
        "unavailable": "تعذر جلب عدد كافٍ من شموع Bitget Spot المكتملة والحديثة لـ {symbol}؛ لم تُنشأ إشارة.",
    },
}

AIRDROP_TEXT = {
    "tr": {
        "title": "Airdrop ile ilgili son haberler",
        "empty": "Son 14 günde kaynaklarda eşleşen airdrop haberi bulunamadı.",
        "unavailable": "Şu anda güncel haber akışlarına ulaşılamıyor; eski içerik gösterilmedi.",
        "notice": "Bunlar medya haberidir; aktif kampanya veya uygunluk doğrulaması değildir. Yalnızca resmî proje kanallarından teyit edin. Seed phrase/özel anahtar paylaşmayın; para yatırma isteyen airdrop'lara dikkat edin.",
        "source_count": "Canlı kaynak sayısı: {count}. Başlıklar yayıncının özgün dilindedir.",
    },
    "en": {
        "title": "Latest airdrop-related news",
        "empty": "No matching airdrop-related articles were found in the feeds in the last 14 days.",
        "unavailable": "Fresh news feeds are unavailable right now; stale items were not shown.",
        "notice": "These are media reports, not verified active campaigns or eligibility. Confirm only through official project channels. Never share a seed phrase/private key; beware of airdrops requiring deposits.",
        "source_count": "Live sources: {count}. Headlines remain in the publisher's original language.",
    },
    "es": {
        "title": "Últimas noticias relacionadas con airdrops",
        "empty": "No se encontraron noticias coincidentes en los últimos 14 días.",
        "unavailable": "Los feeds recientes no están disponibles; no se muestran noticias antiguas.",
        "notice": "Son noticias de medios, no campañas activas ni elegibilidad verificadas. Confirma solo en canales oficiales del proyecto. Nunca compartas la frase semilla o clave privada; desconfía de airdrops que exijan depósitos.",
        "source_count": "Fuentes activas: {count}. Los titulares conservan el idioma original del editor.",
    },
    "de": {
        "title": "Aktuelle Airdrop-Nachrichten",
        "empty": "In den letzten 14 Tagen wurden keine passenden Meldungen gefunden.",
        "unavailable": "Aktuelle Feeds sind nicht erreichbar; veraltete Meldungen werden nicht angezeigt.",
        "notice": "Dies sind Medienberichte, keine bestätigten aktiven Kampagnen oder Teilnahmebedingungen. Nur über offizielle Projektkanäle prüfen. Niemals Seed-Phrase/Privatschlüssel teilen; Vorsicht bei Airdrops mit Einzahlungspflicht.",
        "source_count": "Aktuelle Quellen: {count}. Überschriften bleiben in der Originalsprache des Verlags.",
    },
    "ru": {
        "title": "Последние новости об airdrop",
        "empty": "За последние 14 дней подходящих новостей в лентах не найдено.",
        "unavailable": "Свежие ленты сейчас недоступны; устаревшие новости не показаны.",
        "notice": "Это сообщения СМИ, а не подтверждённые кампании или право на участие. Проверяйте только официальные каналы проекта. Никогда не сообщайте seed-фразу/закрытый ключ; опасайтесь airdrop с требованием внести депозит.",
        "source_count": "Актуальных источников: {count}. Заголовки приведены на языке издателя.",
    },
    "ar": {
        "title": "أحدث أخبار الإسقاطات المجانية",
        "empty": "لم يتم العثور على أخبار مطابقة خلال آخر 14 يوماً.",
        "unavailable": "مصادر الأخبار الحديثة غير متاحة الآن؛ لم تُعرض أخبار قديمة.",
        "notice": "هذه تقارير إعلامية وليست حملات نشطة أو أهلية مؤكدة. تحقّق فقط عبر القنوات الرسمية للمشروع. لا تشارك عبارة الاسترداد أو المفتاح الخاص؛ واحذر من إسقاطات تطلب إيداعاً.",
        "source_count": "عدد المصادر المتاحة: {count}. العناوين بلغة الناشر الأصلية.",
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


def fetch_bitget_candles(symbol: str, limit: int = CANDLE_LIMIT) -> list[list[str]]:
    query = urllib.parse.urlencode({"symbol": symbol, "granularity": CANDLE_INTERVAL, "limit": limit})
    request = urllib.request.Request(
        f"{BITGET_CANDLES_URL}?{query}",
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read(500_000)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MarketDataUnavailable("Bitget candle request failed") from exc
    payload = json.loads(body.decode("utf-8"))
    if str(payload.get("code")) != "00000":
        raise MarketDataUnavailable("Bitget returned no candle data")
    return payload.get("data") or []


def analyze_candles(
    rows: list[list[str]], symbol: str, now_ms: int | None = None
) -> MarketSignal:
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    candles: dict[int, float] = {}
    for row in rows:
        if len(row) < 5:
            continue
        try:
            open_ms = int(row[0])
            close = float(row[4])
        except (TypeError, ValueError, OverflowError):
            continue
        if close > 0 and math.isfinite(close):
            candles[open_ms] = close

    closed = sorted(
        ((open_ms, close) for open_ms, close in candles.items() if open_ms + CANDLE_MS <= now_ms),
        key=lambda item: item[0],
    )
    if len(closed) < 60:
        raise MarketDataUnavailable("Too few completed candles")
    if any(closed[i][0] - closed[i - 1][0] > 3 * CANDLE_MS for i in range(1, len(closed))):
        raise MarketDataUnavailable("Candle history contains a large gap")

    candle_open_ms, close = closed[-1]
    if now_ms - (candle_open_ms + CANDLE_MS) > MAX_CANDLE_AGE_MS:
        raise MarketDataUnavailable("Latest completed candle is stale")

    closes = [value for _, value in closed]
    ema20 = _ema(closes, 20)[-1]
    ema50 = _ema(closes, 50)[-1]
    rsi14 = _rsi(closes, 14)[-1]
    macd_line, macd_signal = _macd(closes)
    macd_value = macd_line[-1]
    signal_value = macd_signal[-1]
    if None in (ema20, ema50, rsi14, macd_value, signal_value):
        raise MarketDataUnavailable("Indicators could not be calculated")

    if close > ema20 > ema50 and 50 <= rsi14 <= 70 and macd_value > signal_value:
        label = "buy"
    elif close < ema20 < ema50 and rsi14 < 50 and macd_value < signal_value:
        label = "sell"
    else:
        label = "wait"

    return MarketSignal(
        symbol=symbol,
        label=label,
        close=close,
        ema20=float(ema20),
        ema50=float(ema50),
        rsi14=float(rsi14),
        macd=float(macd_value),
        macd_signal=float(signal_value),
        candle_open_ms=candle_open_ms,
    )


def _format_number(value: float, language: str, places: int = 6) -> str:
    rendered = f"{value:,.{places}f}".rstrip("0").rstrip(".")
    if language in {"tr", "de", "es", "ru"}:
        rendered = rendered.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return rendered


def _format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


_PRICE_LABELS = {
    "tr": "Kapanış",
    "en": "Close",
    "es": "Cierre",
    "de": "Schlusskurs",
    "ru": "Закрытие",
    "ar": "الإغلاق",
}
_SOURCE_LABELS = {
    "tr": "Kaynak",
    "en": "Source",
    "es": "Fuente",
    "de": "Quelle",
    "ru": "Источник",
    "ar": "المصدر",
}


def render_signal(signal: MarketSignal, language: str) -> str:
    phrases = SIGNAL_TEXT.get(language, SIGNAL_TEXT["tr"])
    label_key = signal.label if signal.label in {"buy", "sell", "wait"} else "wait"
    candle_time = datetime.fromtimestamp(signal.candle_open_ms / 1000, tz=timezone.utc) + timedelta(hours=1)
    rule_key = f"{label_key}_rule"
    invalidation_key = f"invalidation_{label_key}"
    return "\n".join(
        (
            f"{phrases['title']} | {signal.symbol}",
            f"{phrases[label_key]}",
            f"{phrases['close']}: {_format_datetime(candle_time)}",
            f"{_PRICE_LABELS.get(language, _PRICE_LABELS['tr'])}: {_format_number(signal.close, language)}",
            phrases["indicators"].format(
                ema20=_format_number(signal.ema20, language),
                ema50=_format_number(signal.ema50, language),
                rsi=_format_number(signal.rsi14, language, 2),
                macd=_format_number(signal.macd, language),
                macd_signal=_format_number(signal.macd_signal, language),
            ),
            phrases[rule_key],
            phrases[invalidation_key],
            f"{_SOURCE_LABELS.get(language, _SOURCE_LABELS['tr'])}: {signal.source}; {signal.interval}; {phrases['close'].lower()}.",
            phrases["risk"],
        )
    )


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
                    f"{article.source}: {article.url}",
                )
            )
    else:
        lines.extend(("", phrases["empty"]))
    lines.extend(("", phrases["notice"]))
    return "\n".join(lines)
