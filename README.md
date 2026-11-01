# Nöbet

Aynı anda açık Claude Code oturumlarını tek ekranda gösteren pano.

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

Transcript'ler kendiliğinden oluşur; hook yalnızca "seni bekliyor" durumunu
görünür kılmak için gerekir ve kurulumu isteğe bağlıdır.

## 🚀 Quick Start

```bash
git clone <repo> nobet
cd nobet

python -m src              # panoyu üret
python -m src install      # anlık durum için hook'u kur (isteğe bağlı)
```

Pano varsayılan olarak `~/.claude/session-dash.html` dosyasına yazılır.
Günlük kullanım için:

```bash
bin\nobet.cmd                # yerel sunucuyu başlatır, panoyu tarayıcıda açar
```

Pano `http://127.0.0.1:8787` adresinde açılır ve kendini 10 saniyede bir yeniler.
Uzak makine eklemek için kullanılan "+ PC ekle" butonu yalnızca bu modda vardır.

## 🔔 Masaüstü bildirimi

Panoya bakmadan haberdar olmak için sunucu modunda üst çubuktaki
**Bildirimleri aç** butonuna bas ve tarayıcının sorduğu izni ver.

- Bir oturum "izin bekliyor" ya da "seni bekliyor" durumuna **yeni** geçtiğinde
  bir kez bildirim gelir: başlıkta durum ve makine, gövdede oturum başlığı ve
  son görev. Oturum beklemekten çıkıp yeniden beklemeye düşerse tekrar gelir.
- Bildirimleri açtığın anda zaten bekleyen oturumlar için bildirim gelmez.
- Pano ön plandayken bildirim gösterilmez (zaten görüyorsun); oturum yine
  "görüldü" sayılır.
- Bildirime tıklayınca Nöbet sekmesi öne gelir.
- Sekme başlığı da bekleyen sayısını taşır (`(2) Nöbet`), favicon'a nokta eklenir.

Bildirimler yalnızca sunucu modunda çalışır; tarayıcı dosyadan açılan sayfaya
bildirim izni vermez. Pano her 10 saniyede yenilendiği için bildirimi küçük bir
service worker (`/sw.js`) gösterir, böylece sayfa yenilense de bildirim kaybolmaz.
Bildirim, durum değiştikten 10–20 saniye sonra gelir (tarama + sayfa yenileme).
Tarayıcı izni adres başınadır: `--port` ile başka bir port kullanırsan
bildirimleri orada bir kez daha açman gerekir.

## 🌐 Dil

Pano Türkçe ve İngilizce kullanılabilir. Marka adı her iki dilde "Nöbet" kalır.

- **Sunucu modu:** üst çubuktaki **TR | EN** düğmesiyle seçilir; seçim tarayıcıda
  `nobet-lang` çerezinde saklanır. Seçim yoksa tarayıcının dili
  (`Accept-Language`), o da desteklenmiyorsa sistem dili kullanılır.
- **Dosya ve snapshot modu:** `--lang tr|en` ile seçilir. Verilmezse
  `NOBET_LANG` ortam değişkeni, o da yoksa sistem dili (`LC_ALL`, `LC_MESSAGES`,
  `LANG`, ardından işletim sisteminin yerel ayarı) kullanılır.

Sistem dili Türkçe değilse varsayılan İngilizcedir. Komut satırı çıktıları
(`install`, `status`, `uninstall`, `serve`) ve `--help` de aynı kuralla seçilen
dilde yazılır. Çıktı bir dosyaya ya da pipe'a yönlendirildiğinde UTF-8 kodlanır.

## 🖧 Uzak makineler

Oturumların bir kısmı başka makinelerde (SSH ile bağlanılan bir geliştirme
kutusu gibi) koşuyorsa, o makineleri panoya eklersin; oturumları aynı ekranda,
makine etiketiyle görünür.

1. `bin\nobet.cmd` (ya da `python -m src serve --open`) ile panoyu aç.
2. **+ PC ekle** → `~/.ssh/config` içindeki takma adı yaz (liste önerir) →
   **Dene** bağlantıyı, Python sürümünü ve oturum sayısını gösterir → **Ekle**.
3. Uzak makinede "izin bekliyor / seni bekliyor" durumunu da görmek için
   tablonun altındaki **Makineler** bölümünde **Hook kur** butonu (iki adımlı
   onay). Uzak `settings.json` önce zaman damgalı olarak yedeklenir.

Nasıl çalışır:

- **Uzak makineye kurulum yok.** Tarama kodu her döngüde `ssh <takma ad> python3 -`
  ile stdin'den gönderilir; geriye yalnızca küçük bir JSON döner, ham transcript
  kablodan geçmez. Uzakta yalnızca Python 3 gerekir; `python3` / `python`
  ekleme sırasında kendiliğinden bulunur.
- **Kimlik bilgisi saklanmaz.** Kullanıcı, anahtar ve adres `~/.ssh/config`'te
  kalır; kayıt (`~/.claude/nobet-hosts.json`) yalnızca takma adı ve Python
  komutunu tutar. Bağlantı `BatchMode=yes` ile kurulur — parola soran makine
  asılmaz, hata verir.
- **Erişilemeyen makine** filtre çubuğunda ve Makineler bölümünde "erişilemedi"
  olarak görünür ve 60 saniye tekrar denenmez; kapalı bir makine döngüyü yavaşlatmaz. "Oturum yok" ile
  "bakamadım" karışmasın diye eski satırları gösterilmez.
- **Uzak hook** PowerShell gerektirmez: `hooks/session-log.py` uzak makinenin
  senkronize edilmeyen veri dizinine (`~/.local/share/nobet/`,
  Windows'ta `%LOCALAPPDATA%\nobet\`) yazılır.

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
| `python -m src --hours=24` | Tarama penceresini genişletir (varsayılan 12 saat) |
| `python -m src --lang en` | Pano ve komut çıktılarının dili (`tr` / `en`); `serve` için çerez ve tarayıcı dili yoksa varsayılan |
| `python -m src serve` | Yerel sunucu: pano + "PC ekle" + masaüstü bildirimi (`--port`, `--open`, `--verbose`) |
| `python -m src install` | Hook'u `settings.json`'a kurar |
| `python -m src uninstall` | Yalnızca kendi kurduğu girdileri kaldırır |
| `python -m src status` | Kurulum durumunu gösterir |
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
  server.py     yerel sunucu: pano + "PC ekle" API'si (yalnızca 127.0.0.1)
  install.py    settings.json hook kurulumu
  cli.py        komut satırı
  templates/    dashboard.html, row.html, hosts.html, serve.js, nobet-sw.js
                (bildirim) — CSS'i düzenlemek için Python'a dokunma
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
| `permission` / `waiting` | Son hook olayı `Notification` |
| `restarted` | Son hook olayı `SessionEnd`, gerekçe `clear` / `resume` — oturum aynı terminalde devam ediyor |
| `closed` | Son hook olayı `SessionEnd`, başka bir gerekçeyle (`exit`, `logout`, …) |
| `running` | Transcript son 45 saniyede yazılmış |
| `done` | Son hook olayı `Stop` |
| `idle` | Hiçbiri |

Kapanan oturum listenin en altında ve solgun tonda gösterilir. `SessionEnd`
en iyi çabadır: terminal penceresi zorla kapatılırsa hook hiç çalışmaz ve o
oturum eskisi gibi `idle` görünür.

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
- Testler: `unittest`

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
