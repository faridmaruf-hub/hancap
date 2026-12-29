"""Cek versi baru di rilis GitHub (pola Si Latat). Hanya membaca latest.json; tidak mengirim data apa pun."""
import json
import os
import re
import threading
import time
import urllib.request

from . import __version__

HALAMAN = "https://github.com/faridmaruf-hub/hancap/releases/latest"
# Sama dengan endpoint pembaru aplikasi desktop (tauri.conf.json); bisa diganti untuk uji.
URL = os.environ.get("HANCAP_PEMBARUAN_URL", HALAMAN + "/download/latest.json")
LAYAR_PEMBUKA = os.environ.get("HANCAP_LAYAR_PEMBUKA", "")   # diisi aplikasi desktop, kosong untuk portable
_simpanan = {"t": 0.0, "data": None}
_gembok = threading.Lock()


def angka(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def cek(paksa=False):
    with _gembok:
        if paksa or _simpanan["data"] is None or time.time() - _simpanan["t"] > 3600:
            try:
                minta = urllib.request.Request(URL, headers={"User-Agent": "Hancap"})
                with urllib.request.urlopen(minta, timeout=6) as r:
                    rilis = json.loads(r.read(1_000_000))
                _simpanan.update(t=time.time(), data=(str(rilis["version"]), str(rilis.get("notes", ""))))
            except Exception:  # noqa: BLE001
                return {"sekarang": __version__, "ada": False,
                        "galat": "Belum bisa memeriksa pembaruan. Periksa internet, lalu coba lagi."}
        terbaru, catatan = _simpanan["data"]
    ada = angka(terbaru) > angka(__version__)
    return {"sekarang": __version__, "terbaru": terbaru, "ada": ada, "catatan": catatan if ada else "",
            "perbarui_url": LAYAR_PEMBUKA + "?perbarui=1" if ada and LAYAR_PEMBUKA else None, "halaman": HALAMAN}
