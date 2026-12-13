from datetime import datetime, timedelta, timezone
import math

import pytest

from app import market_intelligence as mi
from app import telegram_bot


BASE_MS = (1_800_000_000_000 // mi.CANDLE_MS) * mi.CANDLE_MS


def make_rows(price_fn, count=100):
    rows = []
    for index in range(count):
        price = price_fn(index)
        rows.append(
            [
                str(BASE_MS + index * mi.CANDLE_MS),
                str(price),
                str(price + 1),
                str(price - 1),
                str(price),
                "10",
                "1000",
                "1000",
            ]
        )
    return rows


def rising_rows():
    return make_rows(lambda i: 100 + i * 0.03 + math.sin(i * 0.35) * 0.7)


def falling_rows():
    return make_rows(lambda i: 120 - i * 0.18 + math.sin(i * 0.7) * 0.7)


def decision_time():
    # The final row is still open; the preceding row is the latest completed candle.
    return BASE_MS + 99 * mi.CANDLE_MS + 30 * 60 * 1000


def make_feed(title, url, published, description=""):
    return (
        "<?xml version='1.0' encoding='UTF-8'?><rss><channel><title>Test</title><item>"
        f"<title><![CDATA[{title}]]></title><link>{url}</link>"
        f"<pubDate>{published}</pubDate><description><![CDATA[{description}]]></description>"
        "</item></channel></rss>"
    ).encode()


def test_analyze_candles_emits_buy_only_on_completed_hour():
    signal = mi.analyze_candles(rising_rows(), "BTCUSDT", decision_time())

    assert signal.label == "buy"
    assert signal.rsi14 == pytest.approx(60.68, abs=0.02)
    assert signal.candle_open_ms == BASE_MS + 98 * mi.CANDLE_MS
    assert signal.close == float(rising_rows()[-2][4])


def test_analyze_candles_emits_bearish_risk_signal():
    signal = mi.analyze_candles(falling_rows(), "ETHUSDT", decision_time())

    assert signal.label == "sell"
    assert signal.ema20 < signal.ema50
    assert signal.rsi14 < 50
    assert signal.macd < signal.macd_signal


def test_misaligned_market_is_wait_not_forced_direction():
    rows = make_rows(lambda i: 100 + math.sin(i * 0.35) * 0.4)
    signal = mi.analyze_candles(rows, "SOLUSDT", decision_time())

    assert signal.label == "wait"


def test_analyze_candles_rejects_stale_or_insufficient_history():
    with pytest.raises(mi.MarketDataUnavailable):
        mi.analyze_candles(rising_rows(), "BTCUSDT", BASE_MS + 110 * mi.CANDLE_MS)
    with pytest.raises(mi.MarketDataUnavailable):
        mi.analyze_candles(rising_rows()[:20], "BTCUSDT", decision_time())


def test_render_signal_uses_selected_language_and_states_risk():
    signal = mi.analyze_candles(rising_rows(), "BTCUSDT", decision_time())
    rendered = mi.render_signal(signal, "de")

    assert "KAUF" in rendered
    assert "Quelle:" in rendered
    assert "keine Orders" in rendered
    assert "2027-01-" in rendered


def test_parse_airdrop_feed_filters_by_topic_and_trusted_article_host():
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    published = (now - timedelta(hours=2)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    source = next(item for item in mi.RSS_SOURCES if item["name"] == "Cointelegraph")
    body = make_feed(
        "Airdrop snapshot opens for eligible testnet users",
        "https://cointelegraph.com/news/sample-airdrop?utm_source=rss",
        published,
    )

    articles = mi.parse_airdrop_feed(body, source, now)

    assert len(articles) == 1
    assert articles[0].url == "https://cointelegraph.com/news/sample-airdrop"
    assert articles[0].source == "Cointelegraph"


def test_parse_airdrop_feed_rejects_untrusted_or_stale_items():
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    old_date = (now - timedelta(days=20)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    source = next(item for item in mi.RSS_SOURCES if item["name"] == "Cointelegraph")
    body = make_feed(
        "Airdrop snapshot opens",
        "https://evil.example/steal",
        old_date,
    )

    with pytest.raises(mi.NewsUnavailable):
        mi.parse_airdrop_feed(body, source, now)


def test_fetch_airdrop_articles_falls_back_and_returns_live_count(monkeypatch):
    now = datetime(2026, 12, 13, 11, 15, tzinfo=timezone.utc)
    published = (now - timedelta(hours=1)).strftime("%a, %d %b %Y %H:%M:%S +0000")

    def fake_fetch(source):
        if source["name"] == "CoinDesk":
            raise OSError("simulated 429")
        return make_feed(
            "New airdrop campaign announces points snapshot",
            f"https://{source['host']}/news/test-airdrop",
            published,
        )

    monkeypatch.setattr(mi, "_fetch_feed", fake_fetch)
    articles, live_count = mi.fetch_airdrop_articles(now=now)

    assert live_count == 2
    assert len(articles) == 2
    assert {article.source for article in articles} == {"Cointelegraph", "CryptoPotato"}


def test_telegram_signal_and_airdrop_commands_are_routed(monkeypatch):
    messages = []
    monkeypatch.setattr(telegram_bot, "get_language", lambda *_args: "tr")
    monkeypatch.setattr(telegram_bot, "send_message", lambda _chat_id, text, *_args: messages.append(text))
    monkeypatch.setattr(telegram_bot, "fetch_bitget_candles", lambda _symbol: rising_rows())
    monkeypatch.setattr(
        telegram_bot,
        "analyze_candles",
        lambda rows, symbol: mi.analyze_candles(rows, symbol, decision_time()),
    )

    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "from": {"language_code": "tr"}, "text": "/signal BTC"}}
    )
    assert len(messages) == 1
    assert "BTCUSDT" in messages[0]
    assert "AL koşulları" in messages[0]

    monkeypatch.setattr(telegram_bot, "fetch_airdrop_articles", lambda: ([], 1))
    telegram_bot.process_update(
        {"message": {"chat": {"id": 123}, "from": {"language_code": "tr"}, "text": "/airdrops"}}
    )
    assert len(messages) == 2
    assert "airdrop" in messages[1].lower()
    assert "Seed phrase" in messages[1]
