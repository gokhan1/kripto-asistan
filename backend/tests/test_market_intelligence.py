from datetime import datetime, timedelta, timezone
import json
import math
from urllib.parse import parse_qs, urlsplit

import pytest

from app import market_intelligence as mi
from app import telegram_bot


BASE_MS = (1_800_000_000_000 // mi.CANDLE_MS) * mi.CANDLE_MS


def make_rows(price_fn, count=100, numeric=False, interval_ms=mi.CANDLE_MS):
    rows = []
    for index in range(count):
        price = price_fn(index)
        timestamp = BASE_MS + index * interval_ms
        row = [
            timestamp if numeric else str(timestamp),
            price if numeric else str(price),
            price + 1 if numeric else str(price + 1),
            price - 1 if numeric else str(price - 1),
            price if numeric else str(price),
            10 if numeric else "10",
            timestamp + interval_ms - 1 if numeric else str(timestamp + interval_ms - 1),
            1000 if numeric else "1000",
        ]
        rows.append(row)
    return rows


def rising_rows(numeric=False):
    return make_rows(lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7, numeric=numeric)


def falling_rows(numeric=False):
    return make_rows(lambda i: 120 - i * 0.18 + math.sin(i * 0.7) * 0.7, numeric=numeric)


def decision_time(interval_ms=mi.CANDLE_MS):
    # The final row is still open; the preceding row is the latest completed candle.
    return BASE_MS + 99 * interval_ms + interval_ms // 2


def make_feed(items):
    xml_items = []
    for title, url, published, description in items:
        xml_items.append(
            "<item>"
            f"<title><![CDATA[{title}]]></title><link>{url}</link>"
            f"<pubDate>{published}</pubDate><description><![CDATA[{description}]]></description>"
            "</item>"
        )
    return (
        "<?xml version='1.0' encoding='UTF-8'?><rss><channel><title>Test</title>"
        + "".join(xml_items)
        + "</channel></rss>"
    ).encode()


def feed_date(moment):
    return moment.strftime("%a, %d %b %Y %H:%M:%S +0000")


def test_score_classes_cover_strong_moderate_weak_and_neutral_directions():
    expected = {
        -5: "strong_bear",
        -4: "strong_bear",
        -3: "moderate_bear",
        -2: "weak_bear",
        -1: "neutral",
        0: "neutral",
        1: "neutral",
        2: "weak_bull",
        3: "moderate_bull",
        4: "strong_bull",
        5: "strong_bull",
    }
    assert {score: mi._classify_score(score) for score in range(-5, 6)} == expected


def test_bitget_rising_candles_use_completed_hour_and_calculate_atr_targets():
    signal = mi.analyze_candles(rising_rows(), "BTCUSDT", decision_time(), exchange="bitget")

    assert signal.exchange == "bitget"
    assert signal.label == "strong_bull"
    assert signal.score == 5
    assert signal.candle_open_ms == BASE_MS + 98 * mi.CANDLE_MS
    assert signal.close == float(rising_rows()[-2][4])
    assert signal.atr14 == pytest.approx(2.0)
    assert signal.stop_loss == pytest.approx(signal.close - 3.0)
    assert signal.targets == pytest.approx(tuple(signal.close + 3.0 * n for n in range(1, 6)))


def test_mexc_numeric_kline_rows_share_the_common_ohlc_parser():
    signal = mi.analyze_candles(
        rising_rows(numeric=True), "BTCUSDT", decision_time(), exchange="mexc"
    )

    assert signal.exchange == "mexc"
    assert signal.label == "strong_bull"
    assert len(signal.targets) == 5


@pytest.mark.parametrize("interval", mi.TIMEFRAME_ORDER)
def test_analyze_candles_uses_the_selected_timeframe_duration(interval):
    duration = mi.TIMEFRAME_SPECS[interval]["duration_ms"]
    rows = make_rows(
        lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7,
        interval_ms=duration,
    )

    signal = mi.analyze_candles(
        rows, "BTCUSDT", decision_time(duration), exchange="bitget", interval=interval
    )

    assert signal.interval == interval
    assert signal.candle_open_ms == BASE_MS + 98 * duration
    assert signal.close == float(rows[-2][4])
    assert len(signal.targets) == 5


def test_number_formatter_preserves_small_spot_pair_precision():
    assert mi._format_number(0.00000012, "en") == "0.00000012"
    assert mi._format_number(0.00000012, "tr") == "0,00000012"


def test_falling_candles_are_bearish_scenarios_not_spot_short_instructions():
    signal = mi.analyze_candles(falling_rows(), "ETHUSDT", decision_time(), exchange="mexc")
    rendered = mi.render_signal(signal, "tr")

    assert signal.label == "strong_bear"
    assert signal.stop_loss > signal.close
    assert len(signal.targets) == 5
    assert all(level < signal.close for level in signal.targets)
    assert "Spot kısa satış sinyali değildir" in rendered
    assert "Aşağı yön izleme seviyeleri" in rendered
    assert "take-profit talimatı değildir" in rendered
    assert "Spot'ta kısa satış/take-profit" in rendered


def test_neutral_signal_has_no_entry_stop_or_target_levels():
    rows = make_rows(lambda _index: 100.0)
    signal = mi.analyze_candles(rows, "SOLUSDT", decision_time())
    rendered = mi.render_signal(signal, "tr")

    assert signal.label == "neutral"
    assert signal.stop_loss is None
    assert signal.targets == ()
    assert "seviyeleri üretilmedi" in rendered
    assert "Alış referansı" not in rendered
    assert "1R:" not in rendered


def test_render_signal_includes_market_time_strength_and_all_five_bull_levels():
    signal = mi.analyze_candles(rising_rows(), "BTCUSDT", decision_time())
    rendered = mi.render_signal(signal, "tr")

    assert "Bitget Spot teknik görünümü" in rendered
    assert "Güçlü yükseliş eğilimi" in rendered
    assert "Teknik uyum puanı: +5" in rendered
    assert "Alış referansı (son kapanış; emir fiyatı değildir)" in rendered
    assert "Stop-loss referansı" in rendered
    assert all(f"{index}R:" in rendered for index in range(1, 6))
    assert "Veri zamanı:" in rendered and "UTC" in rendered
    assert "başarı olasılığı değildir" in rendered
    assert "bot emir göndermez" in rendered


def test_render_signal_supports_each_selected_language():
    signal = mi.analyze_candles(rising_rows(), "BTCUSDT", decision_time(), exchange="mexc")
    expected_exchange_names = {
        "tr": "MEXC Spot",
        "en": "MEXC Spot",
        "es": "MEXC Spot",
        "de": "MEXC Spot",
        "ru": "MEXC Spot",
        "ar": "MEXC Spot",
    }
    for language, exchange_text in expected_exchange_names.items():
        rendered = mi.render_signal(signal, language)
        assert exchange_text in rendered
        assert mi.SIGNAL_CARD_TEXT[language]["categories"][signal.label] in rendered
        assert all(f"{index}R:" in rendered for index in range(1, 6))


@pytest.mark.parametrize("language", ("tr", "en", "es", "de", "ru", "ar"))
def test_group_card_orders_all_timeframes_and_keeps_telegram_message_compact(language):
    signals = {}
    for interval in mi.TIMEFRAME_ORDER:
        duration = mi.TIMEFRAME_SPECS[interval]["duration_ms"]
        rows = make_rows(
            lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7,
            interval_ms=duration,
        )
        signals[interval] = mi.analyze_candles(
            rows, "BTCUSDT", decision_time(duration), exchange="mexc", interval=interval
        )

    rendered = mi.render_signal_group(
        "BTCUSDT", "mexc", mi.TIMEFRAME_ORDER, signals, language
    )

    positions = [rendered.index(f"{interval} |") for interval in mi.TIMEFRAME_ORDER]
    assert positions == sorted(positions)
    expected_title = mi.SIGNAL_GROUP_TEXT[language]["title"].format(
        exchange="MEXC", symbol="BTCUSDT"
    )
    assert expected_title in rendered
    assert all(f"T{index}:" in rendered for index in range(1, 6))
    assert len(rendered) < 4096


def test_analyze_candles_rejects_stale_insufficient_or_invalid_history():
    with pytest.raises(mi.MarketDataUnavailable, match="stale"):
        mi.analyze_candles(rising_rows(), "BTCUSDT", BASE_MS + 103 * mi.CANDLE_MS)
    with pytest.raises(mi.MarketDataUnavailable, match="Too few"):
        mi.analyze_candles(rising_rows()[:20], "BTCUSDT", decision_time())

    invalid_rows = rising_rows()
    for row in invalid_rows:
        row[2], row[3] = "1", "2"  # high < low and close is outside the candle
    with pytest.raises(mi.MarketDataUnavailable, match="Too few"):
        mi.analyze_candles(invalid_rows, "BTCUSDT", decision_time())

    rows_with_bad_entry = rising_rows()
    rows_with_bad_entry.insert(10, None)
    assert mi.analyze_candles(rows_with_bad_entry, "BTCUSDT", decision_time()).label == "strong_bull"


def test_analyze_candles_rejects_large_timestamp_gap():
    rows = rising_rows()
    for row in rows[70:]:
        row[0] = str(int(row[0]) + 5 * mi.CANDLE_MS)
    with pytest.raises(mi.MarketDataUnavailable, match="gap"):
        mi.analyze_candles(rows, "BTCUSDT", decision_time() + 5 * mi.CANDLE_MS)


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


@pytest.mark.parametrize(
    ("exchange", "limit", "expected_limit", "interval_key", "interval"),
    [
        ("bitget", 2000, "1000", "granularity", "1h"),
        ("mexc", 2000, "500", "interval", "60m"),
    ],
)
def test_fetch_market_candles_uses_official_exchange_query_shapes(
    monkeypatch, exchange, limit, expected_limit, interval_key, interval
):
    captured = {}
    payload = {"code": "00000", "data": rising_rows()[:3]} if exchange == "bitget" else rising_rows(numeric=True)[:3]

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(mi.urllib.request, "urlopen", fake_urlopen)
    rows = mi.fetch_market_candles(exchange, "BTCUSDT", limit=limit)
    query = parse_qs(urlsplit(captured["url"]).query)

    assert len(rows) == 3
    assert captured["timeout"] == 12
    assert query["symbol"] == ["BTCUSDT"]
    assert query["limit"] == [expected_limit]
    assert query[interval_key] == [interval]


@pytest.mark.parametrize(
    ("exchange", "timeframe", "parameter", "expected"),
    [
        ("bitget", "1h", "granularity", "1h"),
        ("bitget", "4h", "granularity", "4h"),
        ("bitget", "1d", "granularity", "1day"),
        ("bitget", "1w", "granularity", "1week"),
        ("mexc", "1h", "interval", "60m"),
        ("mexc", "4h", "interval", "4h"),
        ("mexc", "1d", "interval", "1d"),
        ("mexc", "1w", "interval", "1W"),
    ],
)
def test_fetch_market_candles_maps_all_timeframes_to_exchange_enum(
    monkeypatch, exchange, timeframe, parameter, expected
):
    captured = {}
    payload = {"code": "00000", "data": rising_rows()[:2]} if exchange == "bitget" else rising_rows(numeric=True)[:2]

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(mi.urllib.request, "urlopen", fake_urlopen)
    mi.fetch_market_candles(exchange, "BTCUSDT", interval=timeframe)
    query = parse_qs(urlsplit(captured["url"]).query)

    assert query["symbol"] == ["BTCUSDT"]
    assert query[parameter] == [expected]


def test_fetch_market_candles_fails_closed_on_bad_payload_and_exchange(monkeypatch):
    with pytest.raises(mi.MarketDataUnavailable, match="Unsupported"):
        mi.fetch_market_candles("unknown", "BTCUSDT")

    monkeypatch.setattr(
        mi.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(b"not json"),
    )
    with pytest.raises(mi.MarketDataUnavailable, match="invalid candle data"):
        mi.fetch_market_candles("mexc", "BTCUSDT")


def test_parse_airdrop_feed_filters_topic_host_and_tracking_parameters():
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    source = next(item for item in mi.RSS_SOURCES if item["name"] == "Cointelegraph")
    body = make_feed(
        [
            (
                "Airdrop snapshot opens for eligible testnet users",
                "https://cointelegraph.com/news/sample-airdrop?utm_source=rss",
                feed_date(now - timedelta(hours=2)),
                "Participation guide published.",
            )
        ]
    )

    articles = mi.parse_airdrop_feed(body, source, now)

    assert len(articles) == 1
    assert articles[0].url == "https://cointelegraph.com/news/sample-airdrop"
    assert articles[0].source == "Cointelegraph"


def test_airdrop_news_window_is_90_days_but_feed_must_still_be_fresh():
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    source = next(item for item in mi.RSS_SOURCES if item["name"] == "Cointelegraph")
    body = make_feed(
        [
            (
                "Airdrop snapshot still open",
                "https://cointelegraph.com/news/in-range",
                feed_date(now - timedelta(days=89)),
                "",
            ),
            (
                "Airdrop eligibility from old campaign",
                "https://cointelegraph.com/news/out-of-range",
                feed_date(now - timedelta(days=91)),
                "",
            ),
            (
                "General market update",
                "https://cointelegraph.com/news/fresh-feed-marker",
                feed_date(now - timedelta(hours=1)),
                "No campaign keywords.",
            ),
        ]
    )

    articles = mi.parse_airdrop_feed(body, source, now)

    assert [article.url for article in articles] == ["https://cointelegraph.com/news/in-range"]


def test_parse_airdrop_feed_rejects_untrusted_link_and_stale_feed():
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    source = next(item for item in mi.RSS_SOURCES if item["name"] == "Cointelegraph")
    bad_link = make_feed(
        [("Airdrop snapshot opens", "https://evil.example/steal", feed_date(now - timedelta(hours=1)), "")]
    )
    stale = make_feed(
        [("Airdrop snapshot opens", "https://cointelegraph.com/news/old", feed_date(now - timedelta(days=5)), "")]
    )

    with pytest.raises(mi.NewsUnavailable, match="no valid dated articles"):
        mi.parse_airdrop_feed(bad_link, source, now)
    with pytest.raises(mi.NewsUnavailable, match="stale"):
        mi.parse_airdrop_feed(stale, source, now)


def test_fetch_airdrop_articles_falls_back_and_returns_live_count(monkeypatch):
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    published = feed_date(now - timedelta(hours=1))

    def fake_fetch(source):
        if source["name"] == "CoinDesk":
            raise OSError("simulated 429")
        return make_feed(
            [
                (
                    "New airdrop campaign announces points snapshot",
                    f"https://{source['host']}/news/test-airdrop",
                    published,
                    "",
                )
            ]
        )

    monkeypatch.setattr(mi, "_fetch_feed", fake_fetch)
    articles, live_count = mi.fetch_airdrop_articles(now=now)

    assert live_count == 2
    assert len(articles) == 2
    assert {article.source for article in articles} == {"Cointelegraph", "CryptoPotato"}


def test_render_airdrop_news_labels_article_and_aggregator_links():
    article = mi.AirdropArticle(
        source="Cointelegraph",
        title="Airdrop snapshot opens",
        url="https://cointelegraph.com/news/sample",
        published=datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc),
    )
    rendered = mi.render_airdrop_news([article], 2, "tr")

    assert "Haber / katılım bilgisi" in rendered
    assert article.url in rendered
    assert "Katılım keşif kataloğu" in rendered
    assert mi.AIRDROP_CATALOG_URL in rendered
    assert "toplayıcı/yönlendirme olabilir" in rendered
    assert "Seed phrase/özel anahtar" in rendered


def test_telegram_signal_supports_both_venues_and_independent_failures(monkeypatch):
    messages = []
    calls = []
    monkeypatch.setattr(telegram_bot, "get_language", lambda *_args: "tr")
    monkeypatch.setattr(telegram_bot, "send_message", lambda _chat_id, text, *_args: messages.append(text))

    def fake_fetch(exchange, symbol, interval=mi.CANDLE_INTERVAL):
        calls.append((exchange, symbol, interval))
        if exchange == "bitget":
            raise mi.MarketDataUnavailable("simulated venue failure")
        duration = mi.TIMEFRAME_SPECS[interval]["duration_ms"]
        return make_rows(
            lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7,
            numeric=True,
            interval_ms=duration,
        )

    monkeypatch.setattr(telegram_bot, "fetch_market_candles", fake_fetch)
    monkeypatch.setattr(
        telegram_bot,
        "analyze_candles",
        lambda rows, symbol, exchange, interval: mi.analyze_candles(
            rows, symbol, decision_time(mi.TIMEFRAME_SPECS[interval]["duration_ms"]),
            exchange=exchange, interval=interval,
        ),
    )
    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "from": {"language_code": "tr"}, "text": "/signal BTC"}}
    )

    assert sorted(calls) == sorted(
        (exchange, "BTCUSDT", interval)
        for exchange in ("bitget", "mexc")
        for interval in mi.TIMEFRAME_ORDER
    )
    assert len(messages) == 2
    bitget_message = next(message for message in messages if "Bitget Spot |" in message)
    mexc_message = next(message for message in messages if "MEXC Spot |" in message)
    assert "1h: —" in bitget_message and "1w: —" in bitget_message
    assert "Güçlü yükseliş eğilimi" in mexc_message
    assert all(f"{interval} |" in mexc_message for interval in mi.TIMEFRAME_ORDER)


def test_telegram_signal_can_select_one_exchange_and_reject_invalid_parameters(monkeypatch):
    messages = []
    calls = []
    monkeypatch.setattr(telegram_bot, "get_language", lambda *_args: "tr")
    monkeypatch.setattr(telegram_bot, "send_message", lambda _chat_id, text, *_args: messages.append(text))
    monkeypatch.setattr(
        telegram_bot,
        "fetch_market_candles",
        lambda exchange, symbol, interval=mi.CANDLE_INTERVAL: calls.append((exchange, symbol, interval))
        or make_rows(
            lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7,
            numeric=exchange == "mexc",
            interval_ms=mi.TIMEFRAME_SPECS[interval]["duration_ms"],
        ),
    )
    monkeypatch.setattr(
        telegram_bot,
        "analyze_candles",
        lambda rows, symbol, exchange, interval: mi.analyze_candles(
            rows, symbol, decision_time(mi.TIMEFRAME_SPECS[interval]["duration_ms"]),
            exchange=exchange, interval=interval,
        ),
    )

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "text": "/signal mexc ETH 4h"}}
    )
    assert calls == [("mexc", "ETHUSDT", "4h")]
    assert "MEXC Spot | ETHUSDT" in messages[-1]
    assert "4h |" in messages[-1]

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "text": "/signal BTC extra"}}
    )
    assert "Kullanım:" in messages[-1]
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("args", "expected_exchanges", "expected_symbol", "expected_intervals"),
    [
        (["BTC"], ["bitget", "mexc"], "BTCUSDT", mi.TIMEFRAME_ORDER),
        (["mexc", "eth", "4H"], ["mexc"], "ETHUSDT", ("4h",)),
        (["1w", "BTC"], ["bitget", "mexc"], "BTCUSDT", ("1w",)),
    ],
)
def test_parse_signal_request_accepts_supported_options_in_any_order(
    args, expected_exchanges, expected_symbol, expected_intervals
):
    assert telegram_bot.parse_signal_request(args) == (
        expected_exchanges,
        expected_symbol,
        expected_intervals,
    )


def test_parse_signal_request_rejects_ambiguous_or_unsupported_options():
    with pytest.raises(ValueError):
        telegram_bot.parse_signal_request(["BTC", "ETH"])
    with pytest.raises(ValueError):
        telegram_bot.parse_signal_request(["SOL", "2h"])
    with pytest.raises(ValueError):
        telegram_bot.parse_signal_request(["2h"])


def test_telegram_airdrop_and_help_responses_include_new_scope(monkeypatch):
    messages = []
    monkeypatch.setattr(telegram_bot, "get_language", lambda *_args: "tr")
    monkeypatch.setattr(telegram_bot, "send_message", lambda _chat_id, text, *_args: messages.append(text))
    monkeypatch.setattr(telegram_bot, "fetch_airdrop_articles", lambda: ([], 1))

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "text": "/airdrops"}}
    )
    assert "Son 90 günde" in messages[-1]
    assert mi.AIRDROP_CATALOG_URL in messages[-1]
    assert "Seed phrase" in messages[-1]

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "text": "/help"}}
    )
    assert "/signal [bitget|mexc] [coin] [1h|4h|1d|1w]" in messages[-1]
    assert "son 90 gün" in messages[-1]


def test_telegram_airdrop_unavailable_still_includes_cautioned_catalog(monkeypatch):
    messages = []
    monkeypatch.setattr(telegram_bot, "get_language", lambda *_args: "tr")
    monkeypatch.setattr(telegram_bot, "send_message", lambda _chat_id, text, *_args: messages.append(text))
    monkeypatch.setattr(
        telegram_bot,
        "fetch_airdrop_articles",
        lambda: (_ for _ in ()).throw(mi.NewsUnavailable("simulated feed failure")),
    )

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "text": "/airdrops"}}
    )

    assert mi.AIRDROP_CATALOG_URL in messages[-1]
    assert "toplayıcı" in messages[-1].lower()
    assert "Seed phrase" in messages[-1]
