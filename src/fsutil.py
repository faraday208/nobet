"""Dosya yazimi yardimcilari.

``install`` uzak makinede tek betik icinde yuklenir; bu yuzden yalnizca standart
kutuphane kullanir ve baska ic modul import etmez.
"""

import os
import stat
import tempfile
import time

#: Windows'ta bir okuyucu dosyayi kisa sure acik tutabilir; replace buna takilirsa
#: ``RETRIES`` kez ``RETRY_DELAY`` saniye arayla yeniden denenir.
RETRIES = 10
RETRY_DELAY = 0.05


def atomic_write_text(path, text):
    """Metni ``path``'e atomik yazar: yarida kalan yazim eski dosyayi bozmaz.

    Sembolik baglanti korunur (hedef cozulur), gecici dosya ayni dizinde
    benzersiz adla olusur ve mevcut dosyanin izin bitleri aktarilir.
    """
    target = os.path.realpath(path)
    directory = os.path.dirname(target)
    fd, temp = tempfile.mkstemp(prefix=os.path.basename(target) + ".",
                                suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if os.path.exists(target):
            os.chmod(temp, stat.S_IMODE(os.stat(target).st_mode))
        for attempt in range(RETRIES):
            try:
                os.replace(temp, target)
                return
            except PermissionError:
                if attempt == RETRIES - 1:
                    raise
                time.sleep(RETRY_DELAY)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
