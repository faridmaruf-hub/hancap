"""Hal khusus Windows: daftar jaringan, clipboard, folder Downloads, instance tunggal."""
import ctypes
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
import uuid
from ctypes import wintypes
from xml.etree import ElementTree

TANPA_JENDELA = 0x08000000
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_PS = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$p=@{}; Get-NetConnectionProfile -ErrorAction SilentlyContinue | % { $p[[int]$_.InterfaceIndex]=$_.Name }
$a=@{}; Get-NetAdapter -ErrorAction SilentlyContinue | % { $a[[int]$_.ifIndex]=$_ }
$r=@(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | % { $x=$a[[int]$_.InterfaceIndex]
 [pscustomobject]@{ip=$_.IPAddress;media="$($x.PhysicalMediaType)";fisik=[bool]$x.HardwareInterface;profil="$($p[[int]$_.InterfaceIndex])"} })
ConvertTo-Json -Compress -InputObject $r
"""
# Router: bila HP terlihat datang dari alamat ini, namanya bukan nama HP.
_PS = _PS.replace("$r=@(", "$g=@((Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue).NextHop)\n$r=@(").replace(
    "-InputObject $r", "-InputObject @{alamat=$r;gerbang=$g}")
gerbang = set()
_CGNAT = ipaddress.ip_network("100.64.0.0/10")     # dipakai Tailscale


def alamat_cepat():
    """Alamat IPv4 tanpa keterangan; murah, untuk mendeteksi perubahan jaringan."""
    try:
        return {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        return set()


def _layak(ip):
    a = ipaddress.ip_address(ip)
    return not (a.is_loopback or a.is_link_local or a in _CGNAT)


def susun_jaringan(baris):
    hasil = []
    for b in baris:
        if not _layak(b["ip"]):
            continue
        if b["ip"] == "192.168.137.1":
            jenis, label = "hotspot", "Hotspot komputer ini"
        elif not b["fisik"]:
            continue                                # VPN, mesin virtual
        elif "802.11" in b["media"] or "Wireless" in b["media"]:
            jenis, label = "wifi", "Wi-Fi " + (b["profil"] or "")
        elif b["media"] == "802.3":
            jenis, label = "kabel", "Kabel LAN"
        else:
            continue
        hasil.append({"ip": b["ip"], "jenis": jenis, "label": label.strip()} | ({"ssid": b["profil"]} if jenis == "wifi" else {}))
    hasil.sort(key=lambda j: ("kabel", "wifi", "hotspot").index(j["jenis"]))
    return hasil


def daftar_jaringan():
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS], capture_output=True,
                           timeout=30, creationflags=TANPA_JENDELA)
        d = json.loads(p.stdout.decode("utf-8-sig"))
        gerbang.clear()
        gerbang.update(d["gerbang"])
        hasil = susun_jaringan(d["alamat"])
        for j in hasil:                             # QR Wi-Fi hanya ditawarkan bila bisa dibuat tanpa mengetik
            j["qr_wifi"] = bool(j.get("ssid")) and wifi_tersimpan(j["ssid"]) is not None
        if hasil:
            return hasil
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    return [{"ip": ip, "jenis": "lain", "label": "Jaringan"} for ip in sorted(alamat_cepat()) if _layak(ip)]


def _rapikan(nama):
    """Nama host menjadi nama perangkat. '' bila tidak menerangkan apa-apa ('android-3f2a...', angka)."""
    nama = nama.split(".")[0]
    return "" if nama.isdigit() or re.fullmatch(r"localhost|unknown|android(-[0-9a-f]{8,})?", nama, re.I) else nama.replace("-", " ")


def _baca_ptr(d, nomor):
    """Nama pertama pada jawaban DNS balik. ValueError/IndexError bila paketnya bukan jawaban yang dimaksud."""
    def nama(i):
        label, akhir, lompat = [], None, 0
        while d[i]:
            if d[i] >= 0xC0:                        # penunjuk ke nama yang sudah tertulis di paket yang sama
                akhir, lompat = akhir or i + 2, lompat + 1
                if lompat > 20:
                    raise ValueError("penunjuk berputar")
                i = (d[i] & 0x3F) << 8 | d[i + 1]
            else:
                label.append(d[i + 1:i + 1 + d[i]].decode("utf-8", "replace"))
                i += 1 + d[i]
        return ".".join(label), akhir or i + 1

    if len(d) < 12 or d[:2] != nomor or not d[2] & 0x80 or d[3] & 15:
        raise ValueError("bukan jawaban")
    i = nama(12)[1] + 4
    for _ in range(int.from_bytes(d[6:8], "big")):
        i = nama(i)[1]
        jenis, panjang = int.from_bytes(d[i:i + 2], "big"), int.from_bytes(d[i + 8:i + 10], "big")
        if jenis == 12:
            return nama(i + 10)[0]
        i += 10 + panjang
    return ""


def _tanya_router(ip, router, batas=1.5, port=53):
    """DNS balik langsung ke router: komputer yang memakai DNS publik atau VPN tidak pernah menanyakannya ke sana."""
    nomor = os.urandom(2)
    tanya = b"".join(bytes([len(x)]) + x.encode() for x in ip.split(".")[::-1] + ["in-addr", "arpa"])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(batas)
            s.connect((router, port))               # hanya jawaban dari router itu yang diterima
            s.send(nomor + b"\1\0\0\1\0\0\0\0\0\0" + tanya + b"\0\0\x0c\0\1")
            return _baca_ptr(s.recv(2048), nomor)
    except (OSError, ValueError, IndexError):
        return ""


def nama_perangkat(ip):
    """Nama yang dilaporkan HP ke router saat masuk jaringan (lewat DNS balik). '' bila tidak ada."""
    if ip in gerbang or ip in alamat_cepat():
        return ""
    try:
        nama = _rapikan(socket.gethostbyaddr(ip)[0])
    except OSError:
        nama = ""
    for router in () if nama else [r for r in sorted(gerbang) if r and r != "0.0.0.0"]:
        nama = nama or _rapikan(_tanya_router(ip, router))
    return nama


# --- Wi-Fi: nama dan kata sandi untuk QR "masuk jaringan"
def qr_wifi(ssid, sandi):
    aman = lambda t: re.sub(r'([\\;,:"])', r"\\\1", t)  # noqa: E731
    return "WIFI:T:%s;S:%s;%s;" % ("WPA" if sandi else "nopass", aman(ssid), "P:%s;" % aman(sandi) if sandi else "")


def wifi_tersimpan(ssid):
    """Kata sandi Wi-Fi yang sudah disimpan Windows. None bila tidak bisa dibaca; '' bila Wi-Fi terbuka."""
    class Info(ctypes.Structure):
        _fields_ = [("guid", ctypes.c_byte * 16), ("nama", ctypes.c_wchar * 256), ("keadaan", wintypes.DWORD)]

    class Daftar(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("i", wintypes.DWORD), ("info", Info * 1)]
    try:
        w = ctypes.WinDLL("wlanapi")
    except OSError:
        return None
    w.WlanOpenHandle.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.HANDLE)]
    w.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    w.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(Daftar))]
    w.WlanGetProfile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
    w.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    h, versi = wintypes.HANDLE(), wintypes.DWORD()
    if w.WlanOpenHandle(2, None, ctypes.byref(versi), ctypes.byref(h)):
        return None
    try:
        daftar = ctypes.POINTER(Daftar)()
        if w.WlanEnumInterfaces(h, None, ctypes.byref(daftar)):
            return None
        semua = ctypes.cast(ctypes.byref(daftar.contents.info), ctypes.POINTER(Info))
        for i in range(daftar.contents.n):
            xml, bendera, akses = ctypes.c_void_p(), wintypes.DWORD(4), wintypes.DWORD()   # 4 = minta teks asli
            if w.WlanGetProfile(h, ctypes.byref(semua[i].guid), ssid, None, ctypes.byref(xml), ctypes.byref(bendera),
                                ctypes.byref(akses)):
                continue
            isi = ctypes.wstring_at(xml.value)
            w.WlanFreeMemory(xml)
            return _sandi_dari_profil(isi)
        return None
    finally:
        w.WlanCloseHandle(h, None)


def _sandi_dari_profil(xml):
    ambil = lambda t: next((e.text or "" for e in ElementTree.fromstring(xml).iter() if e.tag.split("}")[-1] == t), None)  # noqa: E731
    jenis = (ambil("authentication") or "").lower()
    if jenis == "open" and (ambil("encryption") or "").lower() == "none":
        return ""
    if ambil("protected") != "false" or "psk" not in jenis and "sae" not in jenis:
        return None                                 # masih terkunci, atau Wi-Fi dengan akun (enterprise)
    return ambil("keyMaterial") or None


# --- clipboard
u32.GetClipboardData.restype = wintypes.HANDLE
u32.GetClipboardData.argtypes = [wintypes.UINT]
u32.OpenClipboard.argtypes = [wintypes.HWND]
k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]


def _teks_clipboard():
    for _ in range(10):                             # aplikasi lain bisa sedang memegang clipboard
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return None
    try:
        h = u32.GetClipboardData(13)                # CF_UNICODETEXT
        p = k32.GlobalLock(h) if h else None
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            k32.GlobalUnlock(h)
    finally:
        u32.CloseClipboard()


def baca_clipboard():
    """('file', [jalur]) | ('teks', str) | ('gambar', PIL.Image) | (None, None)"""
    from PIL import ImageGrab
    if u32.IsClipboardFormatAvailable(15):          # CF_HDROP: file disalin di Explorer
        isi = ImageGrab.grabclipboard()
        if isinstance(isi, list):
            return "file", [str(j) for j in isi]
    if u32.IsClipboardFormatAvailable(13):
        teks = _teks_clipboard()
        if teks:
            return "teks", teks.replace("\r\n", "\n")
    try:
        gambar = ImageGrab.grabclipboard()
    except (OSError, NotImplementedError):
        gambar = None
    if gambar is not None and not isinstance(gambar, list):
        return "gambar", gambar
    return None, None


def folder_unduhan():
    guid = (ctypes.c_byte * 16)(*uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
    p = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(p)) == 0:
        jalur = p.value
        ctypes.windll.ole32.CoTaskMemFree(p)
        return jalur
    return os.path.join(os.path.expanduser("~"), "Downloads")


_mutex = None


def satu_satunya(nama):
    """True bila belum ada instance lain di akun Windows ini."""
    global _mutex
    k32.CreateMutexW.restype = wintypes.HANDLE
    ctypes.set_last_error(0)
    _mutex = k32.CreateMutexW(None, False, "Local\\" + nama)
    return ctypes.get_last_error() != 183           # ERROR_ALREADY_EXISTS


def ke_depan(judul):
    h = u32.FindWindowW(None, judul)
    if h:
        u32.ShowWindow(h, 9)
        u32.SetForegroundWindow(h)
