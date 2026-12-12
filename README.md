# Kripto Asistanı

Türkçe kripto piyasası tarama, analiz ve olay takibi ürünü. Amaç; teknik göstergeleri, proje/fundamental gelişmeleri ve kaynakları açıklanabilir sinyallerle bir araya getirmek, ardından kullanıcıların stratejileri önce sanal portföyde denemesini sağlamaktır.

> **Risk notu:** Kripto varlıklarda zarar olasılığı ortadan kaldırılamaz. Bu proje kâr garantisi veya yatırım tavsiyesi sunmaz. İlk sürüm yalnızca izleme ve sanal işlem içindir; gerçek emir yürütme bu depoda uygulanmamıştır ve varsayılan olarak kapalıdır.

## Ürün hedefi

- Spot piyasalar için piyasa tarama ve teknik analiz.
- Kilit açılımları, airdrop duyuruları, forklar, ağ yükseltmeleri, listelemeler, ortaklıklar ve benzeri olayları kaynak bağlantısı ve zaman damgasıyla takip etme.
- Sinyallerin dayanağını ve geçersizlik koşullarını Türkçe açıklama; sinyalleri kesin al/sat talimatı gibi sunmama.
- Önce paper trading ve geriye dönük ölçüm; sonrasında, ayrı güvenlik incelemesi ve açık kullanıcı onayıyla borsa bağlantısı.
- Abonelik, kullanıcı hesabı ve Telegram bildirimlerini ilerleyen aşamalarda ekleme.

## Başlangıç mimarisi

- `web/`: planlanan Next.js Türkçe paneli.
- `backend/`: FastAPI servisi ve testleri.
- İlerleyen aşamada: PostgreSQL (kullanıcı/olay/işlem kayıtları), Redis (kuyruk ve önbellek), kaynak adaptörleri ve abonelik sağlayıcısı.
- İlk borsa veri adaptörü hedefi Bitget Spot'un herkese açık piyasa verisidir. API anahtarı gerektiren işlemler başlangıç kapsamına dahil değildir.

## Mevcut durum

FastAPI sağlık kontrolüne ek olarak `backend/app/telegram_bot.py` temel Telegram long-polling dinleyicisidir. `/language` komutundan Türkçe, İngilizce, İspanyolca, Almanca, Rusça veya Arapça seçilebilir; bot yanıtları seçilen dilde verilir. Dil tercihi Actions cache'inde sohbet numarasını açık biçimde saklamayan HMAC anahtarıyla tutulur. `/price [coin]` Bitget Spot'tan anlık parite fiyatını; `/market` BTC, ETH ve SOL fiyat/24 saat değişim özetini getirir. Bu herkese açık fiyat verisi API anahtarı gerektirmez ve emir göndermez. `/start`, `/help`, `/status`, `/profit`, `/stop` ve `/cancel_open_order` komutları da desteklenir. GitHub Actions dinleyiciyi Türkiye saatiyle 04:55, 10:55, 16:55 ve 22:55'te (6 saatte bir) yeniden başlatacak şekilde planlanır; yeni çalışma önceki listener'ı devralır. GitHub zamanlanmış işleri yoğunlukta geciktirebilir; her çalışma en fazla 360 dakika sürer ve bu yöntem 7/24 çalışma garantisi vermez. `web/` klasörü şimdilik arayüz geliştirme alanıdır.

## Yerelde çalıştırma

```bash
cd backend
python -m pip install -e ".[test]"
uvicorn app.main:app --reload
```

Sağlık kontrolü: `http://127.0.0.1:8000/health`
OpenAPI: `http://127.0.0.1:8000/docs`

Testler:

```bash
cd backend
python -m pytest
```

## Güvenli geliştirme kuralları

`TRADING_MODE` paper olarak kalır; bu temel sürümde canlı emir gönderen kod yoktur. API anahtarlarını sohbete, kaynak koda, `.env.example` dosyasına veya loglara koymayın. Gerçek zamanlı entegrasyon aşamasında yalnızca gerekli en düşük izinli anahtarlar GitHub Secrets veya uygun bir secret manager üzerinden yönetilecektir. `backend/.env` gibi yerel ayar dosyaları Git'e eklenmez. GitHub Actions'ta dış URL'den indirilen ve sırlarla aynı işte çalıştırılan kod kullanılmaz. Gerçek para özelliği; paper trading sonuçları, testler, emir/limit kontrolleri, durdurma anahtarı ve ayrı kullanıcı onayı olmadan etkinleştirilmeyecektir.

## Yol haritası

1. Güvenli API/UI temelini ve Bitget Spot herkese açık piyasa verisini doğrulamak.
2. Teknik analiz motoru ile veri kalitesi ve gecikme kontrollerini eklemek.
3. Haber/olay kaynaklarını lisans ve kaynak gösterimi gözeterek bağlamak.
4. Sinyal açıklamaları, geçmiş performans ölçümü ve paper trading eklemek.
5. Sürekli çalışan barındırma, Telegram bildirimleri ve kullanıcı hesabı/abonelik katmanını tasarlamak.
6. Bitget hesap bağlantısını önce salt-okunur yapmak; canlı işlem seçeneğini ayrı denetim ve açık onaydan önce kapalı tutmak.

## Uyarı

Bu yazılım deneysel bir üründür. Veriler eksik veya gecikmeli olabilir; gösterilen analizler tek başına finansal karar vermek için yeterli değildir. Kullanım, mevzuat, veri lisansları ve güvenlik incelemesi ayrıca ele alınmalıdır.
