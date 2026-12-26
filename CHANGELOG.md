# Changelog

Bu projenin tüm önemli değişiklikleri bu dosyada tutulur.
Format [Keep a Changelog](https://keepachangelog.com/tr/1.1.0/) standardına,
sürümleme [Semantic Versioning](https://semver.org/lang/tr/) kuralına uyar.

## [Yayımlanmamış]

## [0.2.1] - 2026-12-26

### Düzeltildi
- Kapanan sohbet panoda "seni bekliyor" olarak takılı kalmıyor. Kapanış olayı
  (`SessionEnd`) her zaman yazılmıyor; pano artık Claude Code'un açık oturum listesine
  (`~/.claude/sessions/`) de bakıyor. Uzak makineler dahil, terminal oturumları için
- Cevap ya da izin verdiğin oturum, tur bitene kadar bekliyor görünmek yerine hemen
  "çalışıyor" oluyor

## [0.2.0] - 2026-12-22

### Değişti
- Pano sıfırdan tasarlandı: her oturum ortak saat ekseninde bir şerit, çubuklar
  transcript'in zaman damgalarından gelir (tarama kayıtlarına `pulse` alanı eklendi,
  uzak makineler dahil). Üstte cevap cümlesi ("2 oturum seni bekliyor"); bekleyenler en
  üstte amber tonlu, bekleme süresi saniye saniye ilerler. Mesaj ve araç sayıları,
  oturum kimliği şeridin üstüne gelince görünür. Bağlamı %80'i geçen oturumun çubuğu kırmızı
- Üst çubuğun yerini sol sütun aldı: menü, durum ve makine süzgeçleri, bildirim ve dil.
  Makineler tablosu ve "Kaldır" yalnız Ayarlar'da
- Renkler masaüstü penceresiyle aynı aileden (yumuşak lacivert / açık slate); bekleyen
  oturum varken favicon'un tamamı amber
- Sunucu modunda sayfa baştan yüklenmeden yenilenir: süzgeç, odak ve kaydırma korunur,
  durumu değişen satır bir kez parlar; sunucu yanıt vermezse bilginin saati yazar
- Ayarlar tek panelde, geniş ekranda bölüm adları solda
- Pano ile Ayarlar arasında menü (Pano | Ayarlar); dişli düğmesi kalktı
- Paket klasörü `nobet/` → `src/`; komutlar artık `python -m src`
- `bin/nobet.cmd` yerel sunucuyu başlatıp panoyu tarayıcıda açıyor
- Dosya modu (`python -m src`, `--watch`) da kayıtlı uzak makineleri tarıyor
- Üst çubuktaki yerel **Hook kur** butonu uyarı kutusuna taşındı
- Makineler tablosunda Hook hücresi "hook yok" (hiçbiri kurulu değil) ve
  "eksik" (bazı olaylar kurulu) olarak ayrıldı; iki modda da aynı

### Eklendi
- Otomatik testler (GitHub Actions): her gönderimde Windows ve Linux, haftada bir
  macOS; Python 3.9 ve 3.14
- İngilizce README; Türkçesi `README.tr.md` dosyasına taşındı. İkisine de uydurma
  oturumlarla çekilmiş ekran görüntüleri ve kısa bir canlandırma eklendi
  (`docs/screenshots/`)
- Windows kurulumu (`bin\kur.cmd`, `python -m src setup` / `remove`): program
  kullanıcının kendi klasörüne kopyalanır, Başlat menüsüne ve "Yüklü uygulamalar"a
  eklenir, yönetici izni istemez. Windows açılışında masaüstü penceresi ve pano tek
  süreçte, konsolsuz başlar; Ayarlar'daki **Windows açılışında başlat** ile kapanır.
  Kurulu programda pano yalnız sayfa açıkken taranır
- Masaüstü penceresi (`python -m src overlay`, `bin\nobet-overlay.cmd`): her zaman
  üstte duran, yarı saydam, odağı almayan şerit. Durum sayılarını gösterir; izin
  bekleyen, seni bekleyen ve biten oturumda genişler. Hook günlüğünü izler, yerel
  olay bir saniyeden kısa sürede görünür. Tarama kayıtlarına `event`, `event_at` ve
  `written_at` alanları eklendi (uzak makineler dahil)
- Ayarlar sayfası (`/ayarlar`, sunucu modu; menüde Pano | Ayarlar): otomatik
  oturumların yeri (ayrı bölüm / ana listede / gizli), uzun iş eşikleri (kabuk ve
  alt ajan, workflow), hangi durumların bildirim göndereceği ve tarama penceresi.
  Ayarlar `~/.claude/nobet-settings.json` dosyasında durur (makineye özgü);
  Kaydet çubuğu, Varsayılana dön, kaydedilmemiş değişiklik uyarısı ve sayfanın
  altında Makineler bölümü bulunur. Dosya modu da ayarları okur. Tarama
  penceresinde öncelik `--hours` > ayar dosyası > varsayılan; `--hours` verilince
  alan kilitli görünür
- Otomatik oturumlar ayrı gösterilir: `entrypoint` değeri `sdk` ile başlayan
  (Agent SDK, `claude -p`) etkileşime kapalı oturumlar ana listeden, özetten,
  bekleyenler şeridinden, bildirimlerden ve uzun iş notlarından çıktı; tablonun
  altında kapalı "Otomatik oturumlar" bölümünde durur. Makineler tablosunda
  `7 · +10 otomatik` gösterilir
- Uzun süren arka plan işi uyarısı: kabuk/alt ajan 30 dk, workflow 2 sa eşiğini
  aşınca satırda kırmızı "uzun sürüyor" etiketi ve üstte satıra bağlanan not
  (`LONG_TASK_SECONDS`). Satırlara `id="s-<oturum>"` bağlantı hedefi eklendi
- Uzak makineler: SSH ile bağlanılan makinelerdeki oturumlar aynı panoda,
  makine etiketiyle görünür (`remote` modülü). Uzak makineye kurulum gerekmez —
  tarama kodu `ssh <takma ad> python3 -` ile gönderilir, yalnızca JSON döner
- Yerel sunucu (`python -m src serve`): panoda "+ PC ekle" formu (Dene / Ekle),
  makine şeridi, iki adımlı "Hook kur" ve "Kaldır" butonları. Yalnızca
  `127.0.0.1`'e bağlanır; token, `Host` ve `Origin` denetimi yapar
- Makine kaydı `~/.claude/nobet-hosts.json` (`hosts` modülü); kimlik bilgisi
  tutmaz, `~/.ssh/config` takma adlarını kullanır ve öneri olarak sunar
- Taşınabilir hook `hooks/session-log.py` — PowerShell'siz makinede ps1 ile
  aynı kaydı yazar; `install --host <takma ad>` ile uzaktan kurulur
- `install` / `uninstall` / `status` için `--host` seçeneği
- Erişilemeyen makine 60 saniye geri çekilir; panoda "erişilemedi" görünür
- `SessionEnd` hook'u — kapatılan terminal panoda sonsuza dek "çalışıyor"
  görünmüyor artık
- İki yeni durum: `closed` (kapandı; listenin sonunda, solgun tonda) ve
  `restarted` (`clear` / `resume` — oturum aynı terminalde devam ediyor)
- Hook günlüğüne `reason` alanı — `SessionEnd`'in gerekçesi
- Türkçe ve İngilizce arayüz (`i18n` modülü): sunucu modunda sol sütunda
  **TR | EN** seçici (seçim çerezde saklanır; yoksa tarayıcı dili, o da yoksa
  sistem dili); dosya ve snapshot modu için `--lang tr|en` ve `NOBET_LANG`.
  Pano metinleri, bildirimler, sunucu ve uzak makine hata mesajları, komut
  satırı çıktıları, `--help` ve sunucu günlüğü iki dilde. Türkçe çıktılar
  artık Türkçe harflerle yazılıyor; dosyaya ya da pipe'a yönlendirilen çıktı
  UTF-8 kodlanıyor
- Masaüstü bildirimi (sunucu modu): bir oturum izin ya da cevap beklemeye yeni
  geçtiğinde tarayıcı bildirimi gelir; sol sütundaki **Bildirimleri aç** ile
  açılıp kapanır. Bildirimi `/sw.js` service worker'ı gösterir, sayfa yenilense
  de kaybolmaz; pano ön plandayken gösterilmez. Sekme başlığı bekleyen sayısını
  taşır (`(2) Nöbet`)
- `PreCompact` olayı artık Nöbet hook'unca kurulur; hook kaydına `trigger`
  alanı (`manual` / `auto`) yazılır. Olaylardan biri eksik olan eski kurulum
  "kurulu" sayılmaz; panoda "Hook kur" butonu yeniden görünür
- Hook eksikse pano uyarı kutusu gösterir ("Hook eksik: bekleyen oturumlar
  görünmeyebilir"): hangi makinede hiç kurulu değil, hangisinde eksik olay var.
  Sunucu modunda kutuda **Hook kur** butonu, dosya modunda kurulum komutu çıkar
- Dürüst özet: hook eksikken bekleyen yoksa "Seni bekleyen yok" yerine
  "Bekleyen görünmüyor (hook eksik)" yazar ve uyarı kutusuna bağlanır
- `status` çıktısına **Durum** satırı (tamam / kurulu değil / eksik) ve eksikse
  kurulum komutu; `dash` ve `--watch` hook eksik makine bulursa stderr'e uyarı
  yazar
- README'ye Hook bölümü: hangi olay hangi durumu verir, kurulum, uyarılar,
  kurulum ne yapar

### Düzeltildi
- Arka plan işi bekleyen oturum artık "Seni bekliyor" yerine "Çalışıyor"
  görünür ve satırda "1 arka plan işi" yazar
- Windows'ta ikinci bir Nöbet sunucusu aynı porta sessizce bağlanabiliyordu
  (`SO_REUSEADDR`); artık "port kullanımda" hatası veriyor
- Hook girdisi artık deponun klasör adından bağımsız tanınıyor (`--nobet-hook`
  etiketi); depo başka adla klonlandığında çift kurulum / silinemeyen girdi
  olmuyor
- `settings.json`, makine kaydı ve uzak hook script'i atomik yazılıyor: yarıda kalan yazım dosyayı
  bozmaz, Windows'ta kısa süreli kilitte tekrar denenir, sembolik bağlantı ve
  izinler korunur
- Şablon doldurma tek geçişte yapılıyor; oturum başlığındaki `{{...}}` metni
  artık şablon alanı gibi davranmıyor
- Hook günlüğünün ilk olayı kaybolmuyor: Windows PowerShell 5.1 yeni dosyanın
  başına BOM yazıyordu, tarama ilk satırı okuyamıyordu

### Notlar
- Yeni olayların (`SessionEnd`, `PreCompact`) dinlenmesi ve hook kimliğinin
  güncellenmesi için `python -m src install` bir kez daha çalıştırılmalı;
  uzak makinede `python -m src install --host <takma ad>`

## [0.1.0] - 2026-08-19

### Eklendi
- Açık Claude Code oturumlarını tarayan `scan` modülü — transcript'lerden başlık,
  son görev, çalışma dizini, dal, mod, tool dağılımı ve bağlam yükü çıkarır
- Alt ajan ve workflow transcript'lerinin sayımı
- Durum sınıflandırması: `permission` / `waiting` / `running` / `done` / `idle`
- HTML pano (`render`) — özet şerit, durum şeritli oturum satırları, bağlam
  çubuğu; açık ve koyu tema
- `install` modülü — `Notification`, `Stop`, `SessionStart` hook'larını global
  `settings.json`'a kurar, yedek alır, yalnızca kendi girdilerini kaldırır
- `python -m nobet` komut satırı: `dash`, `install`, `uninstall`, `status`;
  `--watch`, `--snapshot`, `--out`, `--hours` bayrakları
- `bin/nobet.cmd` başlatıcısı
- 38 test (`unittest`)

### Notlar
- `PreToolUse` hook'u bilerek kurulmaz; gerekçe README'de
