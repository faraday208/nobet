# session-log.ps1 - Claude Code oturum olaylarini tek bir JSONL'e toplar.
#
# Neden: ayni anda acik 5+ terminalde "hangisi bana bakiyor, hangisi bitti"
# sorusunun cevabi hicbir yerde toplu durmuyor. Transcript dosyalari gecmisi
# verir ama "izin bekliyor" gibi anlik durumu vermez; onu yalnizca hook gorur.
#
# Yalnizca SEYREK olaylara baglanir (Notification / Stop / SessionStart /
# SessionEnd / PreCompact).
# PreToolUse kasitli olarak disarida: her tool cagrisinda process baslatmak
# paralel oturumlarda fark edilir gecikme yaratir, ustelik tool bilgisi zaten
# transcript'te var.
#
# Hook async calisir; cikti uretmez, hicbir seyi bloklamaz.

$ErrorActionPreference = 'SilentlyContinue'

$raw = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($raw)) { exit 0 }

try { $p = $raw | ConvertFrom-Json } catch { exit 0 }

$rec = [ordered]@{
    ts     = (Get-Date).ToString('o')
    event  = $p.hook_event_name
    sid    = $p.session_id
    cwd    = $p.cwd
    msg    = $p.message
    ntype  = $p.notification_type
    src    = $p.source
    reason = $p.reason   # SessionEnd: clear / resume / exit / logout / other
    trigger = $p.trigger # PreCompact: manual / auto
}

try { $line = $rec | ConvertTo-Json -Compress -Depth 3 } catch { exit 0 }

# CLAUDE_HOME test icin degistirilebilir (scan.py ile ayni). $home otomatik
# degiskendir, o yuzden baska ad.
$claudeDir = $env:CLAUDE_HOME
if ([string]::IsNullOrWhiteSpace($claudeDir)) { $claudeDir = Join-Path $env:USERPROFILE '.claude' }
$target = Join-Path $claudeDir 'session-events.jsonl'

# Bes oturum ayni dosyaya yazabilir. Add-Content atomik degil; cakismada
# olayi sessizce dusurmek yerine kisa araliklarla tekrar dene.
for ($i = 0; $i -lt 5; $i++) {
    try {
        Add-Content -Path $target -Value $line -Encoding utf8 -ErrorAction Stop
        break
    } catch {
        Start-Sleep -Milliseconds 40
    }
}

exit 0
