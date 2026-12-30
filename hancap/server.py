"""Dua server HTTP terpisah:
  - LayananHP: terbuka ke jaringan lokal. Hanya halaman perangkat (tanpa rahasia), POST /api terenkripsi, dan
    POST /pasang (pertukaran kunci untuk perangkat yang tidak memindai QR; tetap perlu izin di komputer).
  - LayananPC: hanya 127.0.0.1, untuk jendela aplikasi. Wajib token acak tiap kali dijalankan.
"""
import contextlib
import glob
import hmac
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import segno

from . import NAMA, __version__, bahasa, pembaruan, windows
from .inti import MAKS_PESAN, Ditolak, Gagal, Pusat, nama_aman

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
JENIS = {".html": "text/html", ".png": "image/png", ".js": "text/javascript", ".css": "text/css", ".woff": "font/woff"}
BERKAS_HP = {"/": "hp.html", "/hp.js": "hp.js", "/gaya.css": "gaya.css", "/barlow.woff": "barlow.woff", "/nacl.js": "nacl-fast.min.js",
             "/ikon.png": "ikon.png", "/bahasa.js": "bahasa.js"}
BERKAS_PC = {"/": "pc.html", "/pc.js": "pc.js", "/gaya.css": "gaya.css", "/barlow.woff": "barlow.woff", "/ikon.png": "ikon.png",
             "/bahasa.js": "bahasa.js"}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; connect-src "


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 64

    def __init__(self, alamat, penangan, pusat, maks=80):
        self.pusat = pusat
        self._jatah = threading.BoundedSemaphore(maks)
        super().__init__(alamat, penangan)

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address):
        if not self._jatah.acquire(blocking=False):     # terlalu banyak sambungan sekaligus
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._jatah.release()

    def handle_error(self, request, client_address):
        pass                                            # sambungan putus itu biasa


class _Dasar(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "Hancap", ""
    timeout = 60
    wbufsize = 64 * 1024
    disable_nagle_algorithm = True

    def log_message(self, *a):
        pass

    def balas(self, kode, isi=b"", tipe="text/plain", tambahan=()):
        self.send_response(kode)
        self.send_header("Content-Type", tipe + ("" if "octet" in tipe or "image" in tipe or "font" in tipe else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(isi)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in tambahan:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(isi)

    def berkas(self, daftar, sambung):
        nama = daftar.get(urlsplit(self.path).path)
        if not nama:
            return self.balas(404)
        with open(os.path.join(WEB, nama), "rb") as f:
            isi = f.read()
        self.balas(200, isi, JENIS[os.path.splitext(nama)[1]], [("Content-Security-Policy", CSP + sambung)])

    def panjang(self, batas):
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            n = -1
        if not 0 <= n <= batas:
            self.close_connection = True
            self.balas(413)
            return None
        return n


class TanganHP(_Dasar):
    def do_GET(self):
        # Halaman boleh menghubungi alamat lain komputer yang sama (kabel/Wi-Fi) untuk mencari yang tercepat.
        if self.path == "/kamus.js":
            return self.balas(200, bahasa.kamus_js(None), "text/javascript")
        self.berkas(BERKAS_HP, "http:")

    def do_POST(self):
        if self.path == "/pasang":
            return self.pasang()
        if self.path != "/api":
            self.close_connection = True
            return self.balas(404)
        n = self.panjang(MAKS_PESAN)
        if n is None:
            return
        cors = [("Access-Control-Allow-Origin", "*")]   # aman: tanpa kunci QR, isinya tidak berguna
        badan = self.rfile.read(n)
        try:
            hasil = self.server.pusat.layani(badan, self.connection.getsockname()[0], self.client_address[0])
        except Ditolak:
            return self.balas(403, b"", tambahan=cors)
        self.balas(200, hasil, "application/octet-stream", cors)

    def pasang(self):
        n = self.panjang(1024)                          # tanpa CORS: situs lain tidak bisa membaca balasannya
        if n is None:
            return
        try:
            d = json.loads(self.rfile.read(n))
            if not isinstance(d, dict):
                raise ValueError
        except ValueError:
            return self.balas(400)
        try:
            hasil = {"ok": True, **self.server.pusat.pasang(d)}
        except Gagal as e:
            hasil = e.balasan
        self.balas(200, json.dumps(hasil).encode(), "application/json")


class TanganPC(_Dasar):
    def sah(self):
        # Host dicek agar situs web lain tidak bisa menyamar lewat DNS rebinding.
        if self.headers.get("Host") != "127.0.0.1:%d" % self.server.server_port:
            return False
        return hmac.compare_digest(self.headers.get("X-Kunci", "").encode("latin-1", "replace"), self.server.token.encode())

    def json(self, d, kode=200):
        self.balas(kode, json.dumps(d, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/kamus.js":
            return self.balas(200, bahasa.kamus_js(self.server.pusat.bahasa), "text/javascript")
        if not u.path.startswith("/api/"):
            return self.berkas(BERKAS_PC, "'self'")
        if not self.sah():
            return self.balas(403)
        if u.path == "/api/tentang":
            return self.json({"versi": __version__})
        if u.path == "/api/pembaruan":
            return self.json(pembaruan.cek(paksa="paksa" in u.query))
        if u.path != "/api/keadaan":
            return self.balas(404)
        s, p = self.server, self.server.pusat
        try:
            sejak = int(parse_qs(u.query).get("sejak", ["0"])[0])
        except ValueError:
            sejak = 0
        s.jendela_terbuka += 1
        try:
            p.tunggu_versi(sejak, 10)
        finally:
            s.jendela_terbuka -= 1
            s.jendela_terakhir = time.monotonic()
        self.json({**p.ringkas(), "qr": s.gambar_qr(), "latar": s.pesan_desktop is not None})

    def do_POST(self):
        u = urlsplit(self.path)
        if not self.sah():
            self.close_connection = True
            return self.balas(403)
        p = self.server.pusat
        try:
            if u.path == "/api/unggah":
                return self.unggah(unquote(self.headers.get("X-Nama", "")), json.loads(self.headers.get("X-Ke", "null")))
            n = self.panjang(4 * 1024 * 1024)
            if n is None:
                return
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self.balas(400)
            hasil = {}
            if u.path == "/api/teks":
                p.kirim_teks(str(d.get("teks", "")), d.get("ke"))
            elif u.path == "/api/clipboard":
                hasil["pesan"], hasil["isi"] = self.clipboard(d.get("ke"))
            elif u.path == "/api/izin":
                p.izin(str(d.get("id", "")), d.get("boleh") is True)
            elif u.path == "/api/keluar" and self.server.pesan_desktop:
                self.server.pesan_desktop("KELUAR")
            elif u.path == "/api/wifi":
                hasil = self.wifi(d)
            elif u.path == "/api/bahasa":
                self.bahasa(d.get("kode"))
            elif u.path == "/api/putus":
                p.putus(str(d.get("id", "")))
            elif u.path == "/api/hapus":
                p.hapus(d.get("id"))
            elif u.path == "/api/teks-utuh":
                hasil["teks"] = p.teks_utuh(d.get("id")) or ""
            elif u.path == "/api/folder":
                os.makedirs(p.folder_terima, exist_ok=True)
                os.startfile(p.folder_terima)
            else:
                return self.balas(404)
            self.json({"ok": True, **hasil})
        except Gagal as e:
            self.json(e.balasan)
        except (OSError, ValueError) as e:
            self.json(Gagal("Gagal: {sebab}", sebab=str(getattr(e, "strerror", None) or e)).balasan)

    def bahasa(self, kode):
        if kode not in bahasa.KODE:
            raise Gagal("Permintaan tidak lengkap.")
        self.server.pusat.bahasa = kode
        if self.server.pesan_desktop:                   # menu tray
            self.server.pesan_desktop("BAHASA " + kode)
        bahasa.simpan(folder_data(), kode)

    def unggah(self, nama, ke):
        """File dari jendela aplikasi disalin ke folder sementara, dihapus saat aplikasi ditutup."""
        n = self.panjang(2**45)
        if n is None:
            return
        p = self.server.pusat
        jalur = os.path.join(p.sementara, secrets.token_hex(8))
        try:
            p._sasaran(ke)
            with open(jalur, "xb") as f:
                sisa = n
                while sisa:
                    b = self.rfile.read(min(sisa, 1024 * 1024))
                    if not b:
                        raise OSError("terputus")
                    f.write(b)
                    sisa -= len(b)
            p.kirim_file(jalur, nama_aman(nama), milik_kita=True, ke=ke)
        except (Gagal, OSError):
            self.close_connection = True
            if os.path.exists(jalur):
                os.remove(jalur)
            raise
        self.json({"ok": True})

    def wifi(self, d):
        """QR untuk masuk Wi-Fi. Hanya dibuat saat pengguna menekan tombolnya, karena isinya memuat kata sandi."""
        j = next((j for j in self.server.pusat.jaringan if j["ip"] == d.get("ip")), None)
        if not j:
            raise Gagal("Jaringan ini sudah tidak tersambung.")
        sandi = windows.wifi_tersimpan(j["ssid"]) if j.get("ssid") else None
        if sandi is None:
            raise Gagal("Windows tidak menyimpan kata sandi Wi-Fi ini.")
        return {"ssid": j["ssid"], "svg": svg_qr(windows.qr_wifi(j["ssid"], sandi))}

    def clipboard(self, ke):
        p = self.server.pusat
        p._sasaran(ke)
        jenis, isi = windows.baca_clipboard()
        if jenis == "teks":
            p.kirim_teks(isi, ke)
            return "Teks dari clipboard dikirim.", {}
        if jenis == "file":
            berkas = [j for j in isi if os.path.isfile(j)]
            if not berkas:
                raise Gagal("Folder belum bisa dikirim. Jadikan ZIP dulu.")
            for j in berkas:
                p.kirim_file(j, ke=ke)
            lewat = len(isi) - len(berkas)
            if lewat:
                return "File dikirim: {n}. Folder dilewati: {m}.", {"n": len(berkas), "m": lewat}
            return "File dikirim: {n}.", {"n": len(berkas)}
        if jenis == "gambar":
            jalur = os.path.join(p.sementara, secrets.token_hex(8))
            isi.save(jalur, "PNG")
            p.kirim_file(jalur, "%s %s.png" % (bahasa.terjemah(p.bahasa, "Gambar"), time.strftime("%Y-%m-%d %H.%M.%S")), milik_kita=True, ke=ke)
            return "Gambar dari clipboard dikirim.", {}
        raise Gagal("Clipboard kosong, atau isinya bukan teks, gambar, atau file.")


def folder_data():
    return os.environ.get("HANCAP_DATA") or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), NAMA)


def svg_qr(isi):
    b = io.BytesIO()
    segno.make(isi, error="m", micro=False).save(b, kind="svg", scale=1, border=2, dark="#10222b", light="#ffffff",
                                                 xmldecl=False, omitsize=True)
    return b.getvalue().decode()


class LayananPC(_Server):
    def __init__(self, pusat):
        super().__init__(("127.0.0.1", 0), TanganPC, pusat)
        self.token = secrets.token_urlsafe(24)
        self.pesan_desktop = None               # mode desktop: kirim perintah ke pembungkus Tauri
        self.jendela_terbuka = 0
        self.jendela_terakhir = None
        self._qr = (None, None)

    def gambar_qr(self):
        p = self.pusat
        with p.kond:
            tanda = (p.qr.id, tuple(j["ip"] for j in p.jaringan))
            if self._qr[0] != tanda:
                hasil = {ip: svg_qr("http://%s:%d/#%s" % (ip, p.port, p.qr.rahasia)) for ip in tanda[1]}
                self._qr = (tanda, hasil)
            return self._qr[1]


def buat_layanan_hp(pusat):
    for port in (8720, 8721, 8722, 8723, 0):      # tetap, supaya riwayat browser HP tetap berlaku
        try:
            s = _Server(("0.0.0.0", port), TanganHP, pusat)
            pusat.port = s.server_port
            pusat.cari_nama = windows.nama_perangkat
            return s
        except OSError:
            continue
    raise OSError("Tidak ada port yang bisa dipakai.")


def pantau_jaringan(pusat):
    lama = None
    while not pusat.tutup:
        kini = windows.alamat_cepat()
        if kini != lama:
            daftar = windows.daftar_jaringan()
            with pusat.kond:
                if daftar != pusat.jaringan:
                    pusat.jaringan = daftar
                    pusat.kabari()
            lama = kini
        pusat.rawat()
        time.sleep(4)


def pantau_calon(pusat, pesan):
    """Jendela bisa sedang tersembunyi di tray. Perangkat baru yang menunggu izin harus terlihat."""
    lihat, versi = set(), 0
    while not pusat.tutup:
        pusat.tunggu_versi(versi, 10)
        r = pusat.ringkas()
        versi, kini = r["versi"], {c["id"] for c in r["calon"]}
        if kini - lihat:
            pesan("MUNCUL")
        lihat = kini


def pantau_masuk(pusat, pesan, jeda=1.2):
    """Kabari pembungkus desktop tentang kiriman dari HP. File yang datang beruntun digabung jadi satu kabar.

    Isi teks tidak disertakan: notifikasi bisa terbaca orang lain di depan layar.
    """
    def kabar(judul, isi, **nilai):
        pesan(berita(bahasa.terjemah(pusat.bahasa, judul, **nilai), bahasa.terjemah(pusat.bahasa, isi)))
    lihat, menunggu, versi = set(), [], 0
    while not pusat.tutup:
        pusat.tunggu_versi(versi, 10)
        with pusat.kond:
            versi = pusat.versi
            nama = {x.id: x.nama for x in pusat.sesi.values()}
            semua = [dict(k, dari=nama.get(k["sesi"]) or k["dari"] or "Perangkat")
                     for k in pusat.kiriman if k["arah"] == "ke_pc"]
        baru = [k for k in semua if k["status"] == "selesai" and k["id"] not in lihat]
        lihat = {k["id"] for k in semua if k["status"] == "selesai"}
        for k in baru:
            if k["jenis"] == "teks":
                kabar("Teks dari {nama}", "Klik untuk membuka Hancap dan menyalinnya.", nama=k["dari"])
            else:
                menunggu.append(k)
        if not menunggu or any(k["status"] == "jalan" for k in semua):
            continue
        batas = time.monotonic() + jeda                 # HP mungkin baru akan mulai mengirim file berikutnya
        while time.monotonic() < batas and pusat.versi == versi:
            time.sleep(0.05)
        if pusat.versi != versi:
            continue
        dari = menunggu[-1]["dari"]
        if len(menunggu) == 1:
            pesan(berita(bahasa.terjemah(pusat.bahasa, "File dari {nama}", nama=dari), menunggu[0]["nama"]))
        else:
            kabar("{n} file dari {nama}", "Tersimpan di folder Hancap di Downloads.", n=len(menunggu), nama=dari)
        menunggu = []


def berita(judul, isi):
    return "BERITA " + json.dumps({"judul": judul, "isi": isi})      # ASCII, satu baris


def buka_jendela(url):
    for b in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
              r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"):
        b = os.path.expandvars(b)
        if os.path.exists(b):
            profil = os.path.join(folder_data(), "jendela")
            subprocess.Popen([b, "--app=" + url, "--user-data-dir=" + profil, "--window-size=980,720", "--no-first-run",
                              "--no-default-browser-check", "--disable-background-mode", "--disable-sync"])
            return
    import webbrowser
    webbrowser.open(url)


def bersihkan_sisa(folder):
    """Buang sisa dari sesi yang mati paksa. Hanya dipanggil saat tidak ada instance lain."""
    for d in glob.glob(os.path.join(glob.escape(tempfile.gettempdir()), "hancap-*")):
        shutil.rmtree(d, ignore_errors=True)
    for f in glob.glob(os.path.join(glob.escape(folder), ".????????????????.sebagian")):
        try:
            os.remove(f)
        except OSError:
            pass


def jalankan(mode="jendela", folder=None):
    """mode: 'jendela' (Edge --app), 'cetak' (pengembangan), 'desktop' (dibungkus Tauri).

    Mode desktop: baris pertama stdout berisi alamat layar; baris berikutnya perintah untuk Tauri (MUNCUL, KELUAR, BERITA,
    BAHASA).
    Aplikasi berhenti saat stdin ditutup.
    """
    folder = folder or os.path.join(windows.folder_unduhan(), NAMA)
    if windows.satu_satunya(NAMA):
        bersihkan_sisa(folder)
        with contextlib.suppress(OSError):              # versi 0.1.0 menyimpan kata sandi Wi-Fi; tidak dipakai lagi
            os.remove(os.path.join(folder_data(), "wifi.dat"))
    elif mode == "jendela":
        return windows.ke_depan(NAMA)
    pusat = Pusat(folder)
    pusat.bahasa = bahasa.muat(folder_data())
    hp, pc = buat_layanan_hp(pusat), LayananPC(pusat)
    for s in (hp, pc):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    threading.Thread(target=pantau_jaringan, args=(pusat,), daemon=True).start()
    url = "http://127.0.0.1:%d/#%s" % (pc.server_port, pc.token)
    if mode == "jendela":
        buka_jendela(url)
    else:
        print(url, flush=True)
    if mode == "desktop":
        pc.pesan_desktop = lambda t: print(t, flush=True)
        threading.Thread(target=pantau_calon, args=(pusat, pc.pesan_desktop), daemon=True).start()
        threading.Thread(target=pantau_masuk, args=(pusat, pc.pesan_desktop), daemon=True).start()
    mulai = time.monotonic()
    try:
        if mode == "desktop":
            sys.stdin.buffer.read()
        while mode == "cetak":
            time.sleep(1)
        while mode == "jendela":                        # berhenti setelah jendela ditutup
            time.sleep(1)
            if not pc.jendela_terbuka and time.monotonic() - (pc.jendela_terakhir or mulai) > (
                    10 if pc.jendela_terakhir else 90):
                break
    except KeyboardInterrupt:
        pass
    finally:
        pusat.bereskan()
