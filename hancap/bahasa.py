"""Bahasa antarmuka. Kunci terjemahan adalah kalimat Indonesianya sendiri; kamus lain ada di web/bahasa/<kode>.json.

Layar komputer dan halaman perangkat menerjemahkan sendiri (web/bahasa.js), jadi keduanya boleh berbeda bahasa.
Di sini hanya yang tidak lewat halaman: notifikasi, dan bahasa bawaan komputer.
Aturan `pilih` sama dengan pilihBahasa di web/bahasa.js dan pilih_bahasa di desktop/src-tauri/src/lib.rs.
"""
import ctypes
import json
import os
import re

KODE = ("id", "en", "fr", "ar", "zh")
_DI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "bahasa")


def _baca(kode):
    with open(os.path.join(_DI, kode + ".json"), encoding="utf-8") as f:
        return json.load(f)


KAMUS = {k: _baca(k) for k in KODE if k != "id"}


def pilih(daftar):
    """Bahasa pertama yang tersedia dari daftar tag (mis. 'fr-CA'), menurut urutan kesukaan pengguna. Lainnya: Inggris."""
    for tag in daftar:
        bagian = str(tag).lower().replace("_", "-").split("-")
        if bagian[0] == "zh":
            if "hans" in bagian or not {"hant", "tw", "hk", "mo"} & set(bagian):
                return "zh"
        elif bagian[0] in KODE or bagian[0] == "in":     # 'in' = kode lama bahasa Indonesia
            return "id" if bagian[0] == "in" else bagian[0]
    return "en"


def bahasa_windows():
    n, besar = ctypes.c_ulong(), ctypes.c_ulong()
    f = ctypes.windll.kernel32.GetUserPreferredUILanguages
    if not f(8, ctypes.byref(n), None, ctypes.byref(besar)):     # 8 = MUI_LANGUAGE_NAME
        return []
    isi = ctypes.create_unicode_buffer(besar.value)
    if not f(8, ctypes.byref(n), isi, ctypes.byref(besar)):
        return []
    return [t for t in isi[:].split("\0") if t]


def muat(folder):
    """Pilihan pengguna yang tersimpan, atau bahasa Windows."""
    try:
        with open(os.path.join(folder, "bahasa.txt"), encoding="utf-8") as f:
            kode = f.read(8).strip()
        if kode in KODE:
            return kode
    except (OSError, ValueError):
        pass
    return pilih(bahasa_windows())


def simpan(folder, kode):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "bahasa.txt"), "w", encoding="utf-8") as f:
        f.write(kode)


def terjemah(kode, teks, **isi):
    pola = KAMUS.get(kode, {}).get(teks, teks)
    # Tulisan Arab: nama dan angka diisolasi supaya arah bacanya tidak mengacak kalimat.
    bungkus = "\u2068%s\u2069" if kode == "ar" else "%s"
    return re.sub(r"\{(\w+)\}", lambda m: bungkus % isi.get(m[1], m[0]), pola)


def kamus_js(awal):
    """Isi /kamus.js. awal: bahasa layar komputer, atau None supaya halaman mengikuti bahasa browsernya."""
    return ("const KAMUS = %s, BAHASA_AWAL = %s;\n" % (json.dumps(KAMUS, ensure_ascii=False), json.dumps(awal))).encode()
