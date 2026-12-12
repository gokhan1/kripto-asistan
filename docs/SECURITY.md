# Güvenlik ve risk kontrolleri

## İlk sürüm sınırları

- Başlangıç ürünü piyasa verisi, analiz ve sanal işlemdir.
- Bu depoda borsaya emir gönderen kod veya canlı işlem anahtarı bulunmamalıdır.
- Borsa erişimi eklendiğinde ilk kapsam salt-okunur bakiye/piyasa okuması olmalıdır. Para çekme izni hiçbir zaman istenmemelidir.
- Canlı emir özelliği ayrı bir tasarım, tehdit modeli, test paketi ve kullanıcının açık opt-in onayı olmadan etkinleştirilmez.

## Sırlar

- API anahtarı, secret, passphrase, Telegram token'ı veya kullanıcı parolası commit edilmez.
- `.env.example` yalnızca boş veya herkese açık geliştirme ayarlarını içerir.
- GitHub Actions kullanıldığında secret'lar yalnızca ihtiyaç duyan işlere verilir; pull request kaynaklı güvenilmeyen kodla aynı işte çalıştırılmaz.
- Sırların değerleri loglanmaz, hata mesajlarına eklenmez ve test fixture'larında kullanılmaz.

## Otomasyon ve tedarik zinciri

- Workflow adımları sürümlenmiş kaynak kodu kullanmalı; bilinmeyen dış URL'lerden script/paket indirip çalıştırmamalıdır.
- Actions izinleri varsayılan olarak salt-okunur tutulur. Yazma izni yalnızca açıkça gereken iş için sınırlanır.
- Otomatik tetiklenen işler paper mode'da kalır ve tekrar çalıştırmaya dayanıklı olmalıdır.
- Canlı modu açan bir GitHub Actions input'u veya secret varsayılanı eklenmez.

## İşlem korumaları (gelecek aşama)

Paper trading aşamasında dahi pozisyon boyutu, azami günlük zarar, işlem sıklığı ve veri bayatlığı limitleri test edilir. Gerçek emirler düşünülürse borsa tarafında limit emirleri, miktar/fiyat adımına yuvarlama, emir tekrarlarını önleyen idempotency, anlık durdurma anahtarı, işlem öncesi bakiye kontrolü, audit trail ve kullanıcı başına risk sınırları ayrıca tasarlanıp doğrulanmalıdır.
