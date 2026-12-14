# Kripto Asistanı

Telegram üzerinden Bitget Spot piyasa fiyatlarını, Bitget ve MEXC Spot için ayrı ayrı 1h/4h/1d/1w teknik senaryo kartlarını ve airdrop ile ilgili haber başlıklarını sunan başlangıç ürünü. Amaç, göstergeleri ve kaynakları görünür kılmak; senaryoları kesin al/sat talimatı gibi sunmamak ve gerçek işlem riskini azaltmaya yönelik kontrolleri ileride ayrı aşamalarda ele almaktır.

> **Risk notu:** Kripto varlıklarda zarar olasılığı ortadan kaldırılamaz. Bu proje kâr garantisi veya kişisel yatırım tavsiyesi sunmaz. Bot Bitget/MEXC hesabına bağlanmaz ve gerçek emir göndermez. Güç etiketi başarı olasılığı değildir; haber başlıkları ve katalog linkleri kampanya/uygunluk doğrulaması sağlamaz.

## Kullanılabilir Telegram komutları

Bot şu anda GitHub Actions üzerinde long-polling ile çalışır. Sohbet dilini `/language` ile Türkçe, İngilizce, İspanyolca, Almanca, Rusça veya Arapça seçebilirsiniz. Komut açıklamaları seçilen dile göre verilir; haber başlıkları kaynak yayının özgün dilinde kalır.

| Komut | İşlev |
|---|---|
| `/start`, `/help` | Başlangıç ve komut listesi |
| `/language` | Sohbet dilini seçme/değiştirme |
| `/price [coin]` | Bitget Spot son fiyatı, 24 saat değişimi, yüksek/düşük ve hacim |
| `/market` | BTC, ETH ve SOL için Bitget Spot fiyat/24 saat değişim özeti |
| `/signal [coin] [1h|4h|1d|1w]` | Bitget ve MEXC Spot için dört zaman aralığında ayrı kartlar; ör. `/signal BTC` |
| `/signal [bitget|mexc] [coin] [1h|4h|1d|1w]` | Borsa ve/veya tek zaman aralığı seçilebilir; ör. `/signal mexc ETH 4h` veya `/signal BTC 1w` |
| `/airdrops` | Son 90 günde yayımlanmış airdrop haberleri, yayıncı bağlantıları ve açık uyarılı keşif kataloğu |
| `/status` | Listener, veri özellikleri ve işlem durumunu görüntüleme |
| `/profit`, `/stop`, `/cancel_open_order` | İşlem kaydı/gerçek işlem entegrasyonunun henüz bulunmadığını açıklayan durum yanıtları |

## Teknik sinyal yöntemi ve sınırları

`/signal` komutu iki borsanın herkese açık Spot mum uç noktasını kullanır; API anahtarı veya emir izni gerekmez. Varsayılan `/signal BTC`, Bitget ve MEXC için **1h, 4h, 1d ve 1w** aralıklarının her birini hesaplayıp borsa başına ayrı, sıralı bir kart verir. İsteğe bağlı borsa/zaman aralığıyla `/signal mexc ETH 4h`, `/signal bitget BTC 1d` veya `/signal BTC 1w` kullanılabilir. Kapanmamış mumlar hesap dışıdır. Her aralık kendi EMA20, EMA50, RSI14, MACD(12,26,9) ve ATR14 değerleriyle bağımsız puanlanır. Beş uyum faktörü (kapanış/EMA20, EMA20/EMA50, RSI 55/45 eşiği, MACD/sinyal ve MACD/0) −5 ile +5 puan oluşturur: **+4/+5 güçlü yükseliş, +3 orta yükseliş, +2 zayıf yükseliş; −4/−5 güçlü düşüş, −3 orta düşüş, −2 zayıf düşüş**; diğer puanlar nötrdür. Kartın üstündeki 1h/4h/1d/1w özeti yönlerin zaman aralıkları arasındaki uyumunu görmeyi sağlar; timeframe’ler birleştirilip başarı olasılığına dönüştürülmez. Bu sınıflar yalnızca teknik göstergelerin yön uyumunu anlatır. Yeterli, taze veya kesintisiz mum verisi yoksa ilgili aralık için sinyal yerine veri uyarısı gösterilir.

Yükseliş senaryolarında alış referansı seçilen timeframe’deki son tamamlanmış mum kapanışıdır; stop-loss referansı 1,5 × o aralığın ATR14 değeri aşağısında, beş izleme/satış senaryosu ise 1R, 2R, 3R, 4R ve 5R seviyelerindedir. Bunlar emir değildir; ücret, spread, kayma ve fiyat adımı hesaba katılmaz. Düşüş sınıflarında verilen beş değer aşağı yön izleme seviyesidir; Spot'ta kısa satış veya take-profit talimatı değildir. Nötr sınıfta alış/stop/hedef seviyesi üretilmez. Aynı timeframe’de iki borsa kendi mum verisini kullanır; bir borsanın/aralığın hatası diğer raporları engellemez. Her bölüm son tamamlanmış mum zamanını UTC olarak verir. Hiçbir sinyal gelecekteki fiyatı ya da zararı önleyemez.

Kullanıcının verdiği [`bitget-signal-bot`](https://github.com/gokhan1/bitget-signal-bot) deposu incelendi. Oradaki 15 dakikalık giriş mantığı ve 1h/4h/1d üst-zaman trend teyidi vadeli (USDT-FUTURES), fonlama ve kaldıraç bağlamındadır; bu yüzden futures, short/long emir akışı, kaldıraç, pozisyon/likidasyon hesabı, otomatik coin tarama, cooldown ve kendini güncelleme kodu buraya taşınmadı. Depodaki Telegram'dan Python dosyası yükleme ve çalışma ortamından GitHub token'ı okumaya dayalı mekanizmalar da alınmadı. Yalnızca birden fazla zaman aralığını yan yana gösterme fikri, mevcut Spot analizinin kapsamı korunarak uyarlandı. Bu botun güç sınıfları başarı ihtimali değildir; stratejinin kârlılığı için geriye dönük/ileri test yapılmış sayılmaz.

## Airdrop haber akışı ve güvenlik

`/airdrops`, CoinDesk, Cointelegraph ve CryptoPotato RSS akışlarında anahtar sözcük eşleşmesi yaparak son 90 günün en fazla beş başlığını listeler. Kaynağın en yeni öğesi 72 saatten eskiyse o akış atlanır; tüm akışlar erişilemiyor veya eskiyse bot eski haber göstermeden uyarı verir. Bir yayın akışına erişim engellenirse diğer erişilebilir akış kullanılabilir. Her sonuçta yayın tarihi ve yayıncı makalesinin bağlantısı yer alır; bu bağlantı proje katılım portalı veya resmî kampanya teyidi değildir. Ayrıca genel bir Airdrops.io keşif/katalog bağlantısı gösterilir.

Bu çıktı **medya haberi** niteliğindedir; aktif kampanya, token dağıtımı veya kullanıcı uygunluğu doğrulaması değildir. Airdrops.io bir toplayıcıdır ve katılım düğmeleri yönlendirme kullanabilir; katalog bağlantısı resmî, risksiz veya kullanıcıya uygun olduğunu kanıtlamaz. Proje alan adını ve duyuruyu bağımsız biçimde resmî kanallardan doğrulayın. Seed phrase/özel anahtar paylaşmayın ve “airdrop” gerekçesiyle para yatırma, imza veya cüzdan yetkisi isteyen taleplere dikkat edin. Kaynaklar ve tazelik kuralları [`docs/data-sources.md`](docs/data-sources.md) içinde belgelenmiştir.

## Çalıştırma ve zamanlama

`.github/workflows/telegram-bot.yml` botu Türkiye saatiyle 05:05, 11:05, 17:05 ve 23:05'te (altı saatte bir) başlatır; manuel çalıştırma da mümkündür. Her çalışma en fazla 360 dakika sürer ve aynı anda tek listener için concurrency replacement kullanılır. GitHub Actions zamanlanmış işleri yoğunlukta geciktirebilir veya atlayabilir; bu yöntem 7/24 çalışma garantisi değildir.

GitHub Actions Secrets içinde `TELEGRAM_BOT_TOKEN` tanımlanmalıdır. Dil tercihi Actions cache'inde HMAC türetilmiş sohbet anahtarıyla saklanır; sohbet numarası açıkça cache'e yazılmaz. Botun çalışması için ayrıca Bitget API anahtarı gerekmez.

## Yerel geliştirme ve test

```bash
cd backend
python -m pip install -e "[test]"
python -m pytest
```

FastAPI sağlık kontrolü `http://127.0.0.1:8000/health`, OpenAPI şeması `http://127.0.0.1:8000/docs` adresindedir. Telegram botunu yerelde çalıştırmak için `TELEGRAM_BOT_TOKEN` ortam değişkenini güvenli biçimde ayarlayıp `python app/telegram_bot.py` komutunu kullanın.

## Mimari ve güvenli geliştirme

- `backend/app/telegram_bot.py`: Telegram dinleyicisi, dil tercihleri ve komut yönlendirmesi.
- `backend/app/market_intelligence.py`: Bitget/MEXC mum analizleri, ATR senaryo seviyeleri ve RSS haber süzgeci.
- `backend/tests/`: sağlık kontrolü, sinyal kuralları, veri tazeliği, haber doğrulama ve komut yönlendirme testleri.
- `web/`: ileride geliştirilecek arayüz alanı.

Gerçek işlem kodu bu sürümde yoktur; `TRADING_MODE` paper olarak kalır. API anahtarlarını sohbet mesajlarına, kaynak koda veya loglara koymayın. Gerçek para özelliği; ayrı güvenlik incelemesi, paper trading ve açık kullanıcı onayı olmadan etkinleştirilmeyecektir. İleriki çalışmalar; sinyal performans ölçümü, temel analiz, daha geniş resmî olay kaynakları, haber sınıflandırma, sanal portföy ve ayrı güvenlik incelemesidir.
