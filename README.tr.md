[English](README.md) · **Türkçe**

# Nöbet

[![tests](https://github.com/faraday208/nobet/actions/workflows/tests.yml/badge.svg)](https://github.com/faraday208/nobet/actions/workflows/tests.yml)

Aynı anda açık Claude Code oturumlarını tek ekranda gösteren pano.

<img src="docs/screenshots/demo-tr.gif" width="560" alt="Tanıtım: bir oturum izin isteyince üstteki küçük pencere açılıyor, üstüne gelince bütün oturumlar listeleniyor, tıklayınca pano açılıyor, izin verilince pencere yeniden küçülüyor">

*Görüntülerdeki oturumlar uydurmadır; canlandırmadaki video oynatıcı ve terminal çizimdir.*

## 📋 Proje Özeti

Beş altı terminal açıkken hangisinin ne işle meşgul olduğu, hangisinin sana
baktığı karışıyor. Nöbet bu soruyu tek bakışta cevaplar: her oturumun başlığı,
son verdiğin görev, ne kadar süredir sessiz olduğu, bağlam yükü ve kaç alt ajan
çalıştırdığı.

Claude Code'un **kendi ürettiği verilerden** beslenir — ayrı bir ajan çalıştırmaz,
oturumlarını sarmalamaz, **token harcamaz**.

| Kaynak | Ne verir |
|---|---|
| `~/.claude/projects/*/*.jsonl` | Başlık, son görev, çalışma dizini, dal, mod, tool dağılımı, bağlam yükü |
| `~/.claude/session-events.jsonl` | Anlık durum — izin bekliyor mu, durdu mu, kapandı mı (hook yazar) |
| `~/.claude/sessions/*.json` | Açık terminal oturumları — hâlâ açık mı, cevabını alıp çalışmaya başladı mı |

Transcript'ler kendiliğinden oluşur; hook ise anlık durumları (izin bekliyor,
seni bekliyor, bitirdi, kapandı…) görünür kılar ve kurulumu isteğe bağlıdır.
Ayrıntı: [Hook](#-hook).

## 🚀 Quick Start

Python 3.9 ya da üstü gerekir. Linux ve macOS'ta komut genellikle `python3`'tür: bu
sayfada `python` yazan yere `python3` yaz.

```bash
git clone https://github.com/faraday208/nobet.git
cd nobet

python -m src              # panoyu üret
python -m src install      # anlık durum için hook'u kur (isteğe bağlı)
```

Pano varsayılan olarak `~/.claude/session-dash.html` dosyasına yazılır.
Günlük kullanım için:

```bash
bin\nobet.cmd                # yerel sunucuyu başlatır, panoyu tarayıcıda açar
```

Her açılışta kendiliğinden başlaması için [kur](#-windowsa-kurulum).

![Nöbet panosu: üstte bekleyen iki oturum, altında çalışan, biten ve boştaki oturumlar ortak saat ekseninde](docs/screenshots/board-tr.png)

Pano `http://127.0.0.1:8787` adresinde açılır ve kendini 10 saniyede bir yeniler.
Sayfa baştan yüklenmez, yalnız içerik değişir: süzgeç ve kaydırma yerinde kalır,
durumu değişen satır bir kez parlar. Sunucu kapanırsa üstte bilginin kaçta kaldığı
yazar.

- **Çizelge:** her oturum aynı saat ekseninde bir şerittir, sağ kenar "şimdi"dir.
  Çubuklar oturumun ne zaman çalıştığını gösterir; eksen, hareketin sığdığı en dar
  aralığa kendisi daralır.
- **Bekleyenler** en üstte, amber tonlu şerittedir; sunucu modunda bekleme süresi
  saniye saniye ilerler. Bağlamı %80'i geçen oturumun çubuğu kırmızı olur.
- **Sol sütun:** menü, durumlar ve makineler. Bir durum ya da makine adına
  tıklayınca liste süzülür. "+ PC ekle" de buradadır (yalnız sunucu modu).

## 💿 Windows'a kurulum

`bin\kur.cmd` dosyasına çift tıkla (ya da `python -m src setup`). Yönetici izni
istemez; Python 3.9+ kurulu olmalıdır (Microsoft Store sürümü olmaz).

- Program `%LOCALAPPDATA%\Programs\Nobet` altına kopyalanır; repo klasörüne bağlı kalmaz.
- Başlat menüsüne **Nöbet** gelir; tıklayınca pano açılır.
- Windows açılışında masaüstü penceresi açılır, pano arka planda konsolsuz bekler.
  Tarayıcı kendiliğinden açılmaz. **Ayarlar → Windows açılışında başlat** ile ya da
  Görev Yöneticisi'nden kapatılır.
- Pencere ile pano tek programdır: pencereye gelip **Nöbet'i kapat** dersen ikisi de kapanır.
- Güncellemek için `bin\kur.cmd`'yi yeniden çalıştır; açılış seçimin korunur.
- Kaldırmak için Windows Ayarları → Yüklü uygulamalar → Nöbet (ya da
  `python -m src remove`). Ayarların ve uzak makine kaydın silinmez. Hook kurulu
  programın betiğini çağırıyorsa o da kaldırılır.

Klondan açılmış bir Nöbet (`bin\nobet.cmd`, `bin\nobet-overlay.cmd`) çalışıyorsa kurulu
program onu kapatmaz, kapanmasını bekleyip yerine geçer. Hatalar
`%LOCALAPPDATA%\nobet\nobet.log` dosyasına yazılır.

## 🪟 Masaüstü penceresi

Tarayıcıya bakmadan durumu görmek için ekranda her zaman üstte duran, yarı
saydam küçük bir pencere:

![Masaüstü penceresi açılmış hâlde: her oturumun durumu, başlığı, projesi ve süresi](docs/screenshots/window-tr.png)

```bash
bin\nobet-overlay.cmd        # konsolsuz açar
python -m src overlay        # aynısı, konsoldan
```

- Normalde ince bir şerittir: `1 izin bekliyor · 2 çalışıyor · 3 bitirdi`.
- Bir oturum izin istediğinde, seni beklediğinde ya da bitirdiğinde genişler ve
  oturumu 12 saniye gösterir. İzin bekleyen satır cevap verilene ya da ✕ ile
  kapatılana kadar kalır.
- Fare üstüne gelince kapanmamış oturumları listeler (en çok 8 satır). Satıra
  tıklayınca pano o oturumda açılır; sunucu kapalıysa başlatılır.
- Boş yerinden sürüklenir, yerini hatırlar (`%LOCALAPPDATA%\nobet\overlay.json`).
  Klavye odağını almaz.

Pano sunucusu gerekmez; pencere oturumları kendisi tarar, [Ayarlar](#-ayarlar)
dosyasındaki tarama penceresine ve otomatik oturum seçimine uyar. Değişimleri
görmesi için [hook](#-hook) kurulu olmalıdır. Hook günlüğünü izlediği için bu
makinedeki olay bir saniyeden kısa sürede görünür; uzak makineler 10 saniyede bir
taranır.

- Claude Code izin bildirimini yaklaşık 6 saniye gecikmeyle gönderir.
- İzin verdikten sonra satır, onaylanan komut bitince kalkar: cevabın kendisi için
  hook olayı yoktur, transcript ilerleyince anlaşılır.
- "Bitirdi" burada hemen, panoda ise 45 saniyeye kadar gecikmeyle görünür.

Windows için tasarlandı ve orada denendi.

## 🔔 Masaüstü bildirimi

Panoya bakmadan haberdar olmak için sunucu modunda sol sütunun altındaki
**Bildirimleri aç** butonuna bas ve tarayıcının sorduğu izni ver.

- Bir oturum "izin bekliyor" ya da "seni bekliyor" durumuna **yeni** geçtiğinde
  bir kez bildirim gelir: başlıkta durum ve makine, gövdede oturum başlığı ve
  son görev. Oturum beklemekten çıkıp yeniden beklemeye düşerse tekrar gelir.
- Bildirimleri açtığın anda zaten bekleyen oturumlar için bildirim gelmez.
- Pano ön plandayken bildirim gösterilmez (zaten görüyorsun); oturum yine
  "görüldü" sayılır.
- Bildirime tıklayınca Nöbet sekmesi öne gelir.
- Sekme başlığı da bekleyen sayısını taşır (`(2) Nöbet`), favicon amber olur.

Bildirimler yalnızca sunucu modunda çalışır; tarayıcı dosyadan açılan sayfaya
bildirim izni vermez. Bildirimi küçük bir service worker (`/sw.js`) gösterir,
böylece sayfa yenilense de kaybolmaz. Bildirim, durum değiştikten genellikle
10–20 saniye sonra gelir (tarama + sayfa yenileme); tarayıcı uzun süre arka planda
kalan sekmeyi yavaşlatırsa bu süre uzayabilir.
Tarayıcı izni adres başınadır: `--port` ile başka bir port kullanırsan
bildirimleri orada bir kez daha açman gerekir.

## 🌐 Dil

Pano Türkçe ve İngilizce kullanılabilir. Marka adı her iki dilde "Nöbet" kalır.

- **Sunucu modu:** sol sütunun altındaki **TR | EN** düğmesiyle seçilir; seçim tarayıcıda
  `nobet-lang` çerezinde saklanır. Seçim yoksa tarayıcının dili
  (`Accept-Language`), o da desteklenmiyorsa sistem dili kullanılır.
- **Dosya ve snapshot modu:** `--lang tr|en` ile seçilir. Verilmezse
  `NOBET_LANG` ortam değişkeni, o da yoksa sistem dili (`LC_ALL`, `LC_MESSAGES`,
  `LANG`, ardından işletim sisteminin yerel ayarı) kullanılır.

Sistem dili Türkçe değilse varsayılan İngilizcedir. Komut satırı çıktıları
(`install`, `status`, `uninstall`, `serve`) ve `--help` de aynı kuralla seçilen
dilde yazılır. Çıktı bir dosyaya ya da pipe'a yönlendirildiğinde UTF-8 kodlanır.

## 🪝 Hook

Hook, Claude Code'un olaylarını `~/.claude/session-events.jsonl` dosyasına tek
satır olarak yazar. Pano anlık durumları buradan okur. Hook yoksa pano yalnızca
"çalışıyor", "boşta" ve "kapandı" der.

| Panodaki durum | Hangi olaydan |
|---|---|
| izin bekliyor, seni bekliyor | `Notification` |
| bitirdi | `Stop` |
| kapandı, yeniden başladı | `SessionEnd` (kapanışı olay yazılmasa da pano açık oturum listesinden anlar) |
| çalışıyor (bağlam budanırken) | `PreCompact` |
| (ayrı durum yok) | `SessionStart` — oturum başlangıcı günlüğe yazılır, sınıflandırmada kullanılmaz |

`Stop`'tan sonra transcript son 45 saniye içinde yazıldıysa oturum hâlâ
"çalışıyor" görünür; "bitirdi" bu süre dolunca çıkar.

### Kurulum

- **Pano (sunucu modu):** hook eksik makine için çıkan uyarı kutusunda **Hook kur**
  butonu (iki adımlı onay). Uzak makineler için de aynı kutu.
- **Dosya modu:** uyarı kutusu buton yerine kurulum komutunu gösterir.
- **Komut satırı:** `python -m src install`; uzak makinede
  `python -m src install --host <takma ad>`.

### Pano eksiği nasıl söyler

- Uyarı kutusu: "Hook eksik: bekleyen oturumlar görünmeyebilir".
- Panonun başlığı, bekleyen yokken "Seni bekleyen yok" yerine "Bekleyen görünmüyor
  (hook eksik)" der.
- Sol sütunda makinenin yanında "hook yok" / "hook eksik" yazar.
- Ayarlar'daki Makineler tablosunda Hook hücresi: "kurulu", "hook yok" (hiçbiri kurulu değil)
  ya da "eksik" (bazı olaylar kurulu).
- "eksik", Nöbet güncellenip yeni bir olay eklendiğinde çıkar; hook yeniden
  kurulmalı.

### Ne zaman etkili olur

Yeni açılan oturumlar hook'u doğrudan kullanır. Açık oturumlar da genellikle
hemen algılar: Claude Code 2.1.316'da, kurulumdan önce açılmış oturumlar ilk
olaylarını hemen yazdı. Algılamazsa hook bir sonraki açılışta ya da `/hooks`
menüsü bir kez açılınca devreye girer.

### Kurulum ne yapar

- Her çalışmada `settings.json`'ın zaman damgalı yedeği alınır.
- Yalnızca `--nobet-hook` etiketli kendi girdileri eklenir ya da kaldırılır;
  etiketsiz eski kurulumlar tanınır ve yükseltilir.
- Girdiler `async` çalışır, oturumu bekletmez.
- Windows'ta `powershell -ExecutionPolicy Bypass` ile **repodaki**
  `hooks/session-log.ps1` çalışır (hook'u kurulu programın panosundan kurduysan
  program klasöründeki). Repo taşınır ya da silinirse hook çalışmaz; `install`'ı
  yeniden çalıştır.
- Uzak makinede script `~/.local/share/nobet/` (tanımlıysa
  `$XDG_DATA_HOME/nobet/`, Windows'ta `%LOCALAPPDATA%\nobet\`) altına kopyalanır.

`python -m src status` hook'un durumunu **Durum** satırında gösterir (tamam /
kurulu değil / eksik) ve eksikse kurulum komutunu söyler.
`python -m src uninstall` yalnızca kendi girdilerini kaldırır.

## ⚙️ Ayarlar

Sunucu modunda menüdeki **Ayarlar** bağlantısı ya da `http://127.0.0.1:8787/ayarlar`. Değişince
altta Kaydet çubuğu çıkar; kaydedince pano hemen yeni değerlerle taranır.
Kaydedilmemiş değişiklikle sayfadan çıkarsan tarayıcı uyarır. Dosya ve snapshot
modunda ayarlar sayfası yoktur.

| Ayar | Varsayılan | Geçerli | Etki |
|---|---|---|---|
| Otomatik oturumlar | ayrı bölüm | ayrı bölüm / ana listede / gizli | Agent SDK ve `claude -p` oturumlarının panodaki yeri |
| Kabuk ve alt ajan | 30 dk | 5–1440 | Bu süreyi aşan arka plan işi "uzun sürüyor" olur |
| Workflow | 120 dk | 5–1440 | Aynısı, workflow için |
| Bildirim gönderen durumlar | izin bekliyor + seni bekliyor | ikisi de açık/kapalı | Masaüstü bildirimi hangi durumlarda gelsin (bildirimi açıp kapatan düğme panoda kalır) |
| Tarama penceresi | 12 saat | 1–168 | Son kaç saatte açılan oturumlar listelensin |

Ayarlar `~/.claude/nobet-settings.json` dosyasında durur ve **makineye özgüdür**:
başka bir makineye kopyalanmaz, uzak makinelere gitmez (uzağa yalnızca hesaplanan
eşikler gönderilir). Dosya yoksa, bozuksa ya da bir değer geçersizse o ayar
varsayılana döner.

Tarama penceresinde öncelik: komut satırındaki `--hours` > ayar dosyası >
varsayılan. `--hours` verilmişse sayfadaki alan kilitlidir ve nedenini söyler.
Dosya modu (`python -m src`, `--watch`) da ayar dosyasını her turda okur: tarama
penceresi, uzun iş eşikleri ve otomatik oturumların yeri aynen uygulanır.

Makineler tablosu Ayarlar sayfasının altındadır (PC ekle, Hook kur, Kaldır);
makine kaldırmak yalnız buradan yapılır. Buradaki işlemler Kaydet'e bağlı değildir, hemen uygulanır.

## 🖧 Uzak makineler

Oturumların bir kısmı başka makinelerde (SSH ile bağlanılan bir geliştirme
kutusu gibi) koşuyorsa, o makineleri panoya eklersin; oturumları aynı ekranda,
makine etiketiyle görünür.

1. `bin\nobet.cmd` (ya da `python -m src serve --open`) ile panoyu aç.
2. **+ PC ekle** → `~/.ssh/config` içindeki takma adı yaz (liste önerir) →
   **Dene** bağlantıyı, Python sürümünü ve oturum sayısını gösterir → **Ekle**.
3. Uzak makinede anlık durumları da görmek için hook'u kur — bkz.
   [Hook](#-hook).

Nasıl çalışır:

- **Tarama için uzak makineye kurulum gerekmez** (hook ayrı bir adımdır).
  Tarama kodu her döngüde `ssh <takma ad> python3 -` ile stdin'den gönderilir; geriye yalnızca küçük bir JSON döner, ham transcript
  kablodan geçmez. Uzakta yalnızca Python 3 gerekir; `python3` / `python`
  ekleme sırasında kendiliğinden bulunur.
- **Kimlik bilgisi saklanmaz.** Kullanıcı, anahtar ve adres `~/.ssh/config`'te
  kalır; kayıt (`~/.claude/nobet-hosts.json`) yalnızca takma adı ve Python
  komutunu tutar. Bağlantı `BatchMode=yes` ile kurulur — parola soran makine
  asılmaz, hata verir.
- **Erişilemeyen makine** panonun üstünde, sol sütunda ve Ayarlar'da "erişilemedi"
  olarak görünür ve 60 saniye tekrar denenmez; kapalı bir makine döngüyü yavaşlatmaz. "Oturum yok" ile
  "bakamadım" karışmasın diye eski satırları gösterilmez.
- **Uzak hook** PowerShell gerektirmez: `hooks/session-log.py` uzak makinenin
  senkronize edilmeyen veri dizinine (`~/.local/share/nobet/`,
  Windows'ta `%LOCALAPPDATA%\nobet\`) kopyalanır; olay günlüğü her iki
  durumda uzaktaki `~/.claude/session-events.jsonl` dosyasıdır. Kurulum için
  bkz. [Hook](#-hook).

### Sunucunun güvenliği

Sunucu senin SSH anahtarlarınla uzak komut tetiklediği için:

- yalnızca `127.0.0.1`'e bağlanır — ağdan erişilemez,
- her POST, açılışta üretilen token'ı `X-Nobet-Token` başlığında taşır; özel
  başlık başka bir sitenin isteğini CORS preflight'a sokar ve sunucu buna izin
  vermez,
- `Host` / `Origin` başlıkları `127.0.0.1` / `localhost` dışındaysa reddeder
  (DNS rebinding),
- takma ad doğrulanmadan (`-` ile başlayan, boşluk/kabuk karakteri içeren ad
  reddedilir) `ssh`'a hiçbir şey geçmez,
- bildirim betiği `/sw.js` de aynı `Host` denetiminden geçer; token içermez,
  hiçbir isteği önbelleğe almaz ya da araya girmez.

### Komutlar

| Komut | Ne yapar |
|---|---|
| `python -m src` | Panoyu bir kez üretir |
| `python -m src --watch` | 10 saniyede bir yeniden üretir |
| `python -m src --snapshot` | Yenilenmeyen sürüm — paylaşmak için |
| `python -m src --out=yol.html` | Çıktı dosyasını değiştirir |
| `python -m src --hours=24` | Tarama penceresini genişletir (varsayılan 12 saat). Ayar dosyasındaki değerden önce gelir — bkz. [Ayarlar](#-ayarlar) |
| `python -m src --lang en` | Pano ve komut çıktılarının dili (`tr` / `en`); `serve` için çerez ve tarayıcı dili yoksa varsayılan |
| `python -m src serve` | Yerel sunucu: pano + "PC ekle" + masaüstü bildirimi (`--port`, `--open`, `--verbose`) |
| `python -m src overlay` | Her zaman üstte duran küçük pencere — bkz. [Masaüstü penceresi](#-masaüstü-penceresi) |
| `python -m src setup` / `remove` | Programı Windows'a kurar / kaldırır — bkz. [Windows'a kurulum](#-windowsa-kurulum) |
| `python -m src install` | Hook'u `settings.json`'a kurar — bkz. [Hook](#-hook) |
| `python -m src uninstall` | Yalnızca kendi kurduğu girdileri kaldırır |
| `python -m src status` | Kurulum durumunu gösterir (**Durum** satırı: tamam / kurulu değil / eksik) — bkz. [Hook](#-hook) |
| `python -m src install --host devbox` | Aynısı, uzak makinede (`uninstall` / `status` için de geçerli) |

Dosya modu (`python -m src`, `--watch`) da eklenen uzak makineleri tarar;
yalnızca buton ve form yoktur.

## 🏗️ Architecture

```
src/
  scan.py       transcript + hook günlüğü -> durum tablosu (salt okunur)
  remote.py     SSH ile uzak tarama: kodu stdin'den gönderir, JSON alır
  hosts.py      uzak makine kaydı (~/.claude/nobet-hosts.json)
  fsutil.py     atomik dosya yazımı (settings.json, makine kaydı, uzak hook)
  render.py     durum tablosu -> HTML
  i18n.py       Türkçe / İngilizce metinler, dil seçimi, süre ve sayı biçimi
  server.py     yerel sunucu: pano, ayarlar sayfası, "PC ekle" API'si (yalnızca 127.0.0.1)
  overlay.py    masaüstü penceresinin mantığı: anlık durum, hangi değişim gösterilir
  overlay_window.py  pencerenin kendisi (tkinter)
  desktop.py    Windows kurulumu, açılış kaydı ve kurulu programın kendisi
  settings.py   kullanıcı ayarları: varsayılanlar, aralıklar, doğrulama, okuma/yazma
  install.py    settings.json hook kurulumu
  cli.py        komut satırı
  templates/    dashboard.html, settings.html, row.html, hosts.html, nobet-sw.js
                (bildirim); style.css iki sayfaya ortak gömülür; betikler:
                common.js (iki sayfada ortak), board.js (yalnız pano),
                settings.js (yalnız ayarlar) — CSS'i düzenlemek için Python'a dokunma
hooks/
  session-log.ps1   hook'un çağırdığı script (Windows)
  session-log.py    taşınabilir eşi (PowerShell'siz makine, uzak kurulum)
```

Katmanlar tek yönlü: `cli / server → remote → (scan | install)`, ardından
`render`. `scan` diskten okur ve düz sözlükler döner; `remote` aynı sözlükleri
uzak makineden getirir ve tiplerini doğrular; `render` yalnızca o sözlükleri
alır, dosya sistemine bakmaz. Bu ayrım testleri sahte veriyle çalıştırılabilir kılar.

### Durum sınıflandırması

Sıra önemli — aksiyon gerektiren durum her zaman önce gelir:

| Durum | Koşul |
|---|---|
| `permission` / `waiting` | Son hook olayı `Notification` ve oturum o andan sonra çalışmaya başlamamış |
| `restarted` | Son hook olayı `SessionEnd`, gerekçe `clear` / `resume` — oturum aynı terminalde devam ediyor |
| `closed` | Son hook olayı `SessionEnd`, başka bir gerekçeyle (`exit`, `logout`, …); ya da terminal oturumu açık oturum listesinde yok veya süreci ölmüş |
| `running` | Transcript son 45 saniyede yazılmış ya da başlatılan bir arka plan işinin bittiğine dair kayıt yok (transcript en çok 6 saattir sessizse). Bağlam budanırken de (`PreCompact`, en çok 5 dakika) |
| `done` | Son hook olayı `Stop` |
| `idle` | Hiçbiri |

Claude Code turu bitince "waiting for your input" bildirimi gönderir; arka plan
işi sürüyorsa Nöbet bunu "seni bekliyor" saymaz. İzin isteği yine "izin bekliyor"dur.

Arka plan işi kabuk ve alt ajan için 30 dakikayı, workflow için 2 saati geçince
satırda kırmızı "uzun sürüyor" etiketi ve sayfanın üstünde bir not çıkar (not satıra
bağlanır). Nöbet takılmış işi gerçekten uzun süren işten ayıramaz; bu bir ipucudur.
Eşikler [Ayarlar](#-ayarlar) sayfasından değişir (varsayılanlar `src/scan.py`
içindeki `LONG_TASK_SECONDS` sabitindedir).

Kapanan oturum listenin en altında ve solgun tonda gösterilir. `SessionEnd`
en iyi çabadır: süreç zorla öldürülürse hook hiç çalışmaz. Bu yüzden pano Claude
Code'un açık oturum listesine (`~/.claude/sessions/`) de bakar; listede olmayan ya
da süreci ölmüş oturum `closed` olur. Aynı listedeki `status` alanı, cevap ya da
onay verdiğin oturumun tur bitene kadar bekliyor görünmesini önler. Bu dosyaların
biçimi belgeli değildir; okunamazsa yalnız hook olayları kullanılır. Masaüstü
uygulamasından ve SDK'dan açılan oturumlar listede yoksa kapanmış sayılmaz.

### Otomatik oturumlar

Transcript kayıtlarındaki `entrypoint` alanı `sdk` ile başlayan oturumlar (Agent
SDK, `claude -p`; ör. `security-guidance` eklentisinin her commit sonrası açtığı
güvenlik incelemeleri) etkileşime kapalıdır. Bunlar ana listede, özet sayılarında,
bekleyenlerde, bildirimlerde ve uzun iş notlarında yer almaz; tablonun
altındaki kapalı "Otomatik oturumlar" bölümünde durur (dosya ve snapshot modunda
açık gelir). Makineler tablosunda oturum sayısının yanında `+N otomatik` yazar.
`entrypoint` alanı yoksa oturum etkileşimli sayılır. Bu davranış
[Ayarlar](#-ayarlar) sayfasındaki **Otomatik oturumlar** seçimiyle değişir:
ayrı bölüm (varsayılan), ana listede (senin oturumlarınla birlikte listelenir ve
sayılır; satırda kaynak etiketi görünür) ya da gizli (hiçbir yerde yok, Makineler
tablosundaki `+N otomatik` de dahil).

### Neden `PreToolUse` hook'u yok

Her tool çağrısında process başlatmak beş paralel oturumda fark edilir gecikme
yaratır. Hangi tool'un çalıştığı zaten transcript'ten okunuyor, dolayısıyla
hook yalnızca seyrek olaylara (`Notification`, `Stop`, `SessionStart`,
`SessionEnd`, `PreCompact`) bağlanır ve `async: true` ile çalışır — oturumu hiç
bekletmez. Aynı günlüğe `PreCompact` yazan başka bir hook varsa yinelenen satır
zararsızdır: oturum başına son olay kullanılır.

## 🛠️ Tech Stack

- Python 3.9+ — **sıfır bağımlılık**, yalnızca standart kütüphane
- PowerShell (hook script'i, Windows); Python hook'u diğer makinelerde
- OpenSSH istemcisi (uzak makineler için; Windows'ta yerleşik)
- Testler: `unittest`; GitHub Actions her değişiklikte Windows ve Linux'ta, haftada
  bir de macOS'ta koşar. macOS'ta yalnız bu testler koştu, elle denenmedi

## 🧪 Test

```bash
python -m unittest discover -s tests -t .
```

## 📚 Documentation

- [CHANGELOG.md](CHANGELOG.md) — sürüm geçmişi
- Kod içi docstring'ler — her modülün başında ne işe yaradığı ve neden öyle
  tasarlandığı yazar

## 📄 License

MIT — bkz. [LICENSE](LICENSE)
