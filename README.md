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
| `/signal` veya `/signal all` | Bitget ve MEXC'deki aktif USDT Spot paritelerini 1h/4h/1d/1w aralıklarında tarar; sonuçlar arka planda hazırlanıp bu sohbete gönderilir |
| `/signal mexc` veya `/signal all bitget 4h` | Tüm uygun coinleri seçili borsa ve/veya aralıkta tarar |
| `/signal BTC` veya `/signal mexc ETH 4h` | Seçilen coinin ayrıntılı teknik kartını gösterir; ör. `/signal BTC 1w` |
| `/airdrops` | Son 90 günde yayımlanmış airdrop haberleri, yayıncı bağlantıları ve açık uyarılı keşif kataloğu |
| `/status` | Listener, veri özellikleri ve işlem durumunu görüntüleme |
| `/profit`, `/stop`, `/cancel_open_order` | İşlem kaydı/gerçek işlem entegrasyonunun henüz bulunmadığını açıklayan durum yanıtları |

## Teknik sinyal yöntemi ve sınırları

`/signal` komutu artık varsayılan olarak Bitget ve MEXC'nin herkese açık Spot ticker/kline uç noktalarından tüm uygun **USDT paritelerini** tarar; borsa API anahtarı veya emir izni gerekmez. Pariteler fiyatı ve 24 saatlik USDT işlem hacmi pozitif olan ticker'lardan seçilir; bilinen stablecoin, kaldıraçlı ve bazı tokenlaştırılmış/emtia/endeks varlıkları elenir. Kapsam tarama anındaki borsa listesine bağlıdır; USDT dışı, hacimsiz veya filtreden çıkarılan pariteler dahil değildir. Tarama dört aralıkta (1h/4h/1d/1w), dört mum isteği/parite ile yürür; API sınırlarına uymak için istekler aralıklı ve sınırlı eşzamanlılıkla yapılır. Bu nedenle geniş borsa listelerinde işlem onlarca dakika sürebilir. Telegram dinleyicisi bu sırada yanıt vermeye devam eder. Sonuçta her borsa için en uyumlu en fazla on yükseliş adayı ve on düşüş izleme adayı listelenir; tarama kapsamı bu kısa listeyle sınırlı değildir. Bir borsa 418/429 hız sınırı döndürürse yeni mum istekleri durdurulur ve kısmi sonuç açıkça işaretlenir.

`/signal BTC`, `/signal mexc ETH 4h` ve `/signal BTC 1w` biçimleri tek coinin ayrıntılı kartını korur. Tek coin kartında seçilen aralık EMA20, EMA50, RSI14, MACD(12,26,9) ve ATR14 değerleriyle bağımsız puanlanır. Beş uyum faktörü (kapanış/EMA20, EMA20/EMA50, RSI 55/45 eşiği, MACD/sinyal ve MACD/0) −5 ile +5 puan oluşturur: **+4/+5 güçlü yükseliş, +3 orta yükseliş, +2 zayıf yükseliş; −4/−5 güçlü düşüş, −3 orta düşüş, −2 zayıf düşüş**; diğer puanlar nötrdür. Sınıflar yalnızca teknik gösterge uyumunu anlatır, başarı olasılığı değildir. Yeterli, taze veya kesintisiz mum verisi yoksa ilgili aralık için sinyal yerine veri uyarısı gösterilir.

Yükseliş senaryolarında alış referansı seçilen timeframe’deki son tamamlanmış mum kapanışıdır; stop-loss referansı 1,5 × o aralığın ATR14 değeri aşağısında, beş izleme/satış senaryosu ise 1R, 2R, 3R, 4R ve 5R seviyelerindedir. Bunlar emir değildir; ücret, spread, kayma ve fiyat adımı hesaba katılmaz. Düşüş sınıflarında verilen beş değer aşağı yön izleme seviyesidir; Spot'ta kısa satış veya take-profit talimatı değildir. Nötr sınıfta alış/stop/hedef seviyesi üretilmez. Aynı timeframe’de iki borsa kendi mum verisini kullanır; bir borsanın/aralığın hatası diğer raporları engellemez. Her bölüm son tamamlanmış mum zamanını UTC olarak verir. Hiçbir sinyal gelecekteki fiyatı ya da zararı önleyemez.

Kullanıcının verdiği [`bitget-signal-bot`](https://github.com/gokhan1/bitget-signal-bot) deposu incelendi. Oradaki 15 dakikalık giriş mantığı ve 1h/4h/1d üst-zaman trend teyidi vadeli (USDT-FUTURES), fonlama ve kaldıraç bağlamındadır; bu yüzden futures, short/long emir akışı, kaldıraç, pozisyon/likidasyon hesabı, otomatik coin tarama, cooldown ve kendini güncelleme kodu buraya taşınmadı. Depodaki Telegram'dan Python dosyası yükleme ve çalışma ortamından GitHub token'ı okumaya dayalı mekanizmalar da alınmadı. Yalnızca birden fazla zaman aralığını yan yana gösterme fikri, mevcut Spot analizinin kapsamı korunarak uyarlandı. Bu botun güç sınıfları başarı ihtimali değildir; stratejinin kârlılığı için geriye dönük/ileri test yapılmış sayılmaz.

## Airdrop haber akışı ve güvenlik

`/airdrops`, CoinDesk, Cointelegraph ve CryptoPotato RSS akışlarında anahtar sözcük eşleşmesi yaparak son 90 günün en fazla beş başlığını listeler. Kaynağın en yeni öğesi 72 saatten eskiyse o akış atlanır; tüm akışlar erişilemiyor veya eskiyse bot eski haber göstermeden uyarı verir. Bir yayın akışına erişim engellenirse diğer erişilebilir akış kullanılabilir. Her sonuçta yayın tarihi ve yayıncı makalesinin bağlantısı yer alır; bu bağlantı proje katılım portalı veya resmî kampanya teyidi değildir. Ayrıca genel bir Airdrops.io keşif/katalog bağlantısı gösterilir.

Bu çıktı **medya haberi** niteliğindedir; aktif kampanya, token dağıtımı veya kullanıcı uygunluğu doğrulaması değildir. Airdrops.io bir toplayıcıdır ve katılım düğmeleri yönlendirme kullanabilir; katalog bağlantısı resmî, risksiz veya kullanıcıya uygun olduğunu kanıtlamaz. Proje alan adını ve duyuruyu bağımsız biçimde resmî kanallardan doğrulayın. Seed phrase/özel anahtar paylaşmayın ve “airdrop” gerekçesiyle para yatırma, imza veya cüzdan yetkisi isteyen taleplere dikkat edin. Kaynaklar ve tazelik kuralları [`docs/data-sources.md`](docs/data-sources.md) içinde belgelenmiştir.

## Çalıştırma ve zamanlama

`.github/workflows/telegram-bot.yml` botu Türkiye saatiyle 05:05, 11:05, 17:05 ve 23:05'te (altı saatte bir) başlatır; manuel çalıştırma da mümkündür. Her çalışma en fazla 360 dakika sürer ve aynı anda tek listener için concurrency replacement kullanılır. İsteğe bağlı `KRIPTO_ASISTANI_TELEGRAM_CHAT_ID` GitHub Actions Secret'ı ayarlanırsa her workflow başlangıcında Bitget ve MEXC için dört aralıklı piyasa taraması bu sohbete gönderilir; secret yoksa taramalar `/signal` komutuyla istenebilir. Bu secret, başka projelerdeki `TELEGRAM_CHAT_ID` ile çakışmaması için ayrı adlandırılmıştır. GitHub Actions zamanlanmış işleri yoğunlukta geciktirebilir veya atlayabilir; bu yöntem 7/24 çalışma garantisi değildir.

GitHub Actions Secrets içinde `TELEGRAM_BOT_TOKEN` tanımlanmalıdır. Otomatik, altı saatte bir sonuç iletimi istenirse ayrıca `KRIPTO_ASISTANI_TELEGRAM_CHAT_ID` ekleyin (sayısal kişisel/grup sohbet kimliği); bu secret zorunlu değildir. Dil tercihi Actions cache'inde HMAC türetilmiş sohbet anahtarıyla saklanır; sohbet numarası açıkça cache'e yazılmaz. Botun çalışması için Bitget/MEXC API anahtarı gerekmez.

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
