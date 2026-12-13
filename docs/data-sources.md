# Veri kaynakları ve güncellik kuralları

## Bitget Spot fiyatları ve mumları

Bitget'in [Classic Spot Market API belgeleri](https://www.bitget.com/docs/catalog/classic-spot-market/classic-spot-market) fiyat ve mum uç noktalarının resmî kaynağıdır. `/price` ve `/market` komutları `GET https://api.bitget.com/api/v2/spot/market/tickers` kullanır. `/signal` komutu `GET https://api.bitget.com/api/v2/spot/market/candles` ile `symbol`, `granularity=1h` ve `limit=120` parametrelerini kullanır; mum yanıtı `[timestamp, open, high, low, close, base volume, USDT volume, quote volume]` dizileridir. Bitget belgelerinde mum uç noktası IP başına saniyede 20 istekle sınırlandırılmıştır.

13 Aralık 2026 11:12 UTC'de salt-okunur canlı istekle BTCUSDT 1 saatlik endpoint'i kontrol edildi: HTTP 200, API kodu `00000`, 100 satır ve artan timestamp sıralaması döndü. En yeni satır henüz kapanmamış saati temsil ediyordu. Bot bu nedenle yalnızca `mum başlangıcı + 1 saat <= şu an` koşulunu sağlayan kapanmış mumları kullanır; en az 60 kapanmış mum, güncel veri ve boşluk kontrolü sağlanmazsa sinyal vermez.

13 Aralık 2026 11:22 UTC'deki canlı uygulama kontrolü en son tamamlanan BTCUSDT mumunun 11:00 UTC'de kapandığını gösterdi; mevcut kural seti bu anlık girdide BEKLE üretti. Bu tek zamanlı gözlem yalnızca entegrasyon kontrolüdür, kalıcı fiyat verisi veya yatırım önerisi değildir.

Sinyal kuralı 1 saatlik kapanış, EMA20/EMA50, RSI14 ve MACD(12,26,9) göstergelerini kullanır. AL için kapanış > EMA20 > EMA50, RSI 50–70 ve MACD > sinyal; SAT/risk azaltma için kapanış < EMA20 < EMA50, RSI < 50 ve MACD < sinyal koşullarının birlikte sağlanması gerekir; diğer durumlar BEKLE'dir. Bu basit, tek-borsa teknik filtresidir; piyasanın tamamını, temel analizi, emir defteri/likiditeyi veya gelecekteki getiriyi temsil etmez ve emir göndermez. AL/SAT etiketi garanti veya kişisel yatırım tavsiyesi değildir.

24 saatlik ticker alanları arasında `lastPr`, `high24h`, `low24h`, `change24h`, `usdtVolume` ve milisaniye Unix `ts` bulunur. `change24h` oran biçimindedir (`0.01` = %1). Veri Bitget Spot tek-venue verisi olarak etiketlenir; diğer borsaların fiyatı ya da piyasa geneli olarak sunulmaz.

## Airdrop haberleri

`/airdrops`, CoinDesk'in [resmî RSS duyurusunda](https://www.coindesk.com/coindesk-news/2021/09/17/coindesk-rss) verdiği akışı (`https://www.coindesk.com/arc/outboundfeeds/rss/`), [Cointelegraph RSS akışını](https://cointelegraph.com/rss) ve doğrudan erişimle doğrulanan [CryptoPotato RSS akışını](https://cryptopotato.com/feed/) tarar. 13 Aralık 2026 11:12 UTC canlı kontrolünde Cointelegraph HTTP 200 ve 30, CryptoPotato HTTP 200 ve 36 öğe döndürdü; en yeni haberleri sırasıyla 10:11 ve 09:58 UTC tarihliydi. CoinDesk aynı kontrolde HTTP 429 verdiği için o istek başarısız sayıldı; eski önbellek kullanılmadı. 11:22 UTC'deki bot işlevi kontrolünde üç akış da güncel kabul edildi.

Bot, tarihli ve son 14 gün içindeki haber başlık/açıklamalarında airdrop, token claim, snapshot, testnet ödülü veya points programı gibi anahtar sözcükler olan makale başlıklarını listeler. Her kaynağın en yeni girdisi 72 saatten eskiyse o akış kullanılmaz; geçerli taze akış kalmazsa eski içerik yerine erişim uyarısı gösterilir. Haber başlıkları yayıncının özgün dilinde kalır; komut açıklamaları ve risk uyarısı seçilen bot dilinde gösterilir.

Canlı 13 Aralık 2026 11:22 UTC kontrolünde üç RSS akışından hiçbiri son 14 günde anahtar sözcük eşleşmesi vermedi; `/airdrops` bu durumda fırsat uydurmak yerine eşleşme olmadığını söyler. Airdrops.io'nun doğrudan RSS akışında 10 öğe görünse de en yenisi 2 Ekim 2026 tarihliydi; 72 saatlik tazelik sınırını geçmediği için kaynak olarak kullanılmaz.

Bu çıktı medya haber süzgecidir; aktif kampanya, token dağıtımı, proje tarafından doğrulanmış duyuru veya kullanıcı uygunluğu değildir. Proje duyurusunu resmî kanaldan bağımsız teyit edin. Seed phrase/özel anahtar paylaşmayın ve “airdrop” gerekçesiyle para yatırma, imza veya cüzdan yetkisi isteyen taleplere dikkat edin.

## Zamanlanmış GitHub Actions

[GitHub Actions `schedule` belgeleri](https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule) cron ile zamanlanmış çalışmaları açıklar. Schedule olayları varsayılan olarak UTC'dir; zamanlanan workflow varsayılan dalda bulunmalıdır ve GitHub yoğunluğunda gecikebilir. Workflow, yoğunluk kaynaklı gecikme riskini azaltmak için saat başından farklı dakikada planlanmıştır; bu, 7/24 çalışma garantisi değildir.
