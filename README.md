# Kripto Asistanı

Telegram üzerinden Bitget Spot piyasa fiyatlarını, basit ve açıklanabilir saatlik teknik sinyalleri ve airdrop ile ilgili haber başlıklarını sunan başlangıç ürünü. Amaç, göstergeleri ve kaynakları görünür kılmak; sinyalleri kesin al/sat talimatı gibi sunmamak ve gerçek işlem riskini azaltmaya yönelik kontrolleri ileride ayrı aşamalarda ele almaktır.

> **Risk notu:** Kripto varlıklarda zarar olasılığı ortadan kaldırılamaz. Bu proje kâr garantisi veya kişisel yatırım tavsiyesi sunmaz. Bot Bitget hesabına bağlanmaz, gerçek emir göndermez ve haber başlıkları airdrop uygunluğunu doğrulamaz.

## Kullanılabilir Telegram komutları

Bot şu anda GitHub Actions üzerinde long-polling ile çalışır. Sohbet dilini `/language` ile Türkçe, İngilizce, İspanyolca, Almanca, Rusça veya Arapça seçebilirsiniz. Komut açıklamaları seçilen dile göre verilir; haber başlıkları kaynak yayının özgün dilinde kalır.

| Komut | İşlev |
|---|---|
| `/start`, `/help` | Başlangıç ve komut listesi |
| `/language` | Sohbet dilini seçme/değiştirme |
| `/price [coin]` | Bitget Spot son fiyatı, 24 saat değişimi, yüksek/düşük ve hacim |
| `/market` | BTC, ETH ve SOL için Bitget Spot fiyat/24 saat değişim özeti |
| `/signal [coin]` | Bitget Spot'tan son tamamlanmış 1 saatlik mumlarla teknik görünüm; ör. `/signal BTC` |
| `/airdrops` | Güncel RSS haber akışlarından airdrop ile ilgili başlıklar ve kaynak bağlantıları |
| `/status` | Listener, veri özellikleri ve işlem durumunu görüntüleme |
| `/profit`, `/stop`, `/cancel_open_order` | İşlem kaydı/gerçek işlem entegrasyonunun henüz bulunmadığını açıklayan durum yanıtları |

## Teknik sinyal yöntemi ve sınırları

`/signal` komutu Bitget'in herkese açık Spot mum uç noktasını kullanır; API anahtarı veya emir izni gerekmez. Sinyal, kapanmamış saatlik mumu dışarıda bırakır ve EMA20, EMA50, RSI14 ve MACD(12,26,9) ile oluşturulur. **AL** görünümü için kapanış > EMA20 > EMA50, RSI 50–70 ve MACD > sinyal koşullarının tamamı; **SAT/risk azaltma** görünümü için kapanış < EMA20 < EMA50, RSI < 50 ve MACD < sinyal koşullarının tamamı aranır. Diğer durumlarda bot **BEKLE** der. Yeterli, taze veya kesintisiz mum verisi yoksa sinyal vermek yerine veri uyarısı gösterir.

Bu yöntem tek borsanın teknik göstergelerine dayalı basit bir filtredir; temel analiz, haber etkisi, emir defteri/likidite, diğer borsalar veya piyasanın tamamı analiz edilmez. “SAT” Spot varlık için kısa pozisyon açmak değil, risk azaltma koşulu anlamına gelir. Gösterilen EMA50 eşikleri yalnızca senaryo geçersizleşme izleme kuralıdır; garantili stop-loss veya emir değildir. Hiçbir sinyal gelecekteki fiyatı ya da zararı önleyemez.

## Airdrop haber akışı ve güvenlik

`/airdrops`, CoinDesk, Cointelegraph ve CryptoPotato RSS akışlarında anahtar sözcük eşleşmesi yaparak son 14 günün en fazla beş başlığını listeler. Kaynağın en yeni öğesi 72 saatten eskiyse o akış atlanır; tüm akışlar erişilemiyor veya eskiyse bot eski haber göstermeden uyarı verir. Bir yayın akışına erişim engellenirse diğer erişilebilir akış kullanılabilir. Her sonuçta yayın tarihi, yayıncı ve haber bağlantısı yer alır. Her istekte mevcut akışlarda eşleşme bulunması garanti değildir; eşleşme yoksa bot bunu açıkça söyler.

Bu çıktı **medya haberi** niteliğindedir; aktif kampanya, token dağıtımı veya kullanıcı uygunluğu doğrulaması değildir. Proje duyurusunu resmî kanaldan bağımsız teyit edin. Seed phrase/özel anahtar paylaşmayın ve “airdrop” gerekçesiyle para yatırma, imza veya cüzdan yetkisi isteyen taleplere dikkat edin. Kaynaklar ve tazelik kuralları [`docs/data-sources.md`](docs/data-sources.md) içinde belgelenmiştir.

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
- `backend/app/market_intelligence.py`: Bitget mum sinyali ve RSS haber süzgeci.
- `backend/tests/`: sağlık kontrolü, sinyal kuralları, veri tazeliği, haber doğrulama ve komut yönlendirme testleri.
- `web/`: ileride geliştirilecek arayüz alanı.

Gerçek işlem kodu bu sürümde yoktur; `TRADING_MODE` paper olarak kalır. API anahtarlarını sohbet mesajlarına, kaynak koda veya loglara koymayın. Gerçek para özelliği; ayrı güvenlik incelemesi, paper trading ve açık kullanıcı onayı olmadan etkinleştirilmeyecektir. İleriki çalışmalar; sinyal performans ölçümü, temel analiz, daha geniş resmî olay kaynakları, haber sınıflandırma, sanal portföy ve ayrı güvenlik incelemesidir.
