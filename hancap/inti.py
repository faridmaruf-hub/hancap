"""Inti: enkripsi, sesi HP, dan daftar kiriman. Tidak tahu apa-apa soal HTTP.

Protokol (satu pesan = satu POST /api):
  permintaan = sid(8) + nonce(24) + kotak(kunci_naik, nonce, isi)
  balasan    =                      kotak(kunci_turun, SHA512("balas"+nonce)[:24], isi)
  isi        = panjang_kepala(4, big-endian) + kepala JSON + muatan biner
Kotak = NaCl secretbox (XSalsa20-Poly1305). Kunci sesi 32 byte hanya ada di kode QR,
di bagian '#...' alamat, yang tidak pernah dikirim browser lewat jaringan.
Nonce balasan diturunkan dari nonce permintaan, jadi balasan tidak bisa ditukar atau diulang.

Perangkat yang tidak bisa memindai QR (laptop) membuat kuncinya bersama komputer lewat POST /pasang:
  1. perangkat -> A (kunci publik X25519)            komputer -> B, ikatan = SHA512("ikatan" A B Nb)
  2. perangkat -> Na (acak)                          komputer -> Nb (acak); perangkat mencocokkan ikatan
  kunci sesi = SHA512("kunci" X25519(A,B) A B Na Nb)[:32]; angka = SHA512("angka" A B Na Nb) mod 1.000.000
Kedua layar menampilkan angka itu dan pengguna mencocokkannya. Ikatan memaksa komputer (atau penyusup di tengah)
memilih Nb sebelum melihat Na, jadi angka yang sama tidak bisa dicari dengan mencoba-coba.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time

from nacl.exceptions import CryptoError
from nacl.public import Box, PrivateKey, PublicKey
from nacl.secret import SecretBox

UMUR_QR = 10 * 60            # detik; QR yang tidak dipakai diganti
UMUR_CALON = 2 * 60          # detik; HP yang tidak kunjung diizinkan dilupakan
MAKS_CALON = 5
MAKS_CALON_ANGKA = 3         # permintaan lewat alamat bisa datang dari siapa pun di jaringan
MAKS_PASANG = 20             # pertukaran kunci yang belum selesai
UMUR_PASANG = 30             # detik
MAKS_POTONG = 1024 * 1024    # muatan terbesar per pesan
MAKS_TEKS = 500_000          # karakter
MAKS_PESAN = MAKS_POTONG + 64 * 1024
TUNGGU = 10                  # detik long-poll; makin pendek, makin cepat halaman HP yang tertutup ketahuan


class Ditolak(Exception):
    """Pesan tidak sah, atau sesinya sudah tidak ada."""


class Gagal(Exception):
    """Permintaan sah tetapi tidak bisa dipenuhi. Teksnya kunci terjemahan; halaman penerima menerjemahkannya."""

    def __init__(self, teks, **isi):
        super().__init__(teks)
        self.isi = isi

    @property
    def balasan(self):
        return {"ok": False, "galat": str(self), "isi": self.isi}


def _h(awalan, isi):
    return hashlib.sha512(awalan + isi).digest()


def bungkus(kepala, muatan=b""):
    k = json.dumps(kepala, ensure_ascii=False).encode()
    return len(k).to_bytes(4, "big") + k + muatan


def buka(isi):
    n = int.from_bytes(isi[:4], "big")
    if len(isi) < 4 or n > len(isi) - 4:
        raise Ditolak("bentuk pesan salah")
    try:
        kepala = json.loads(isi[4:4 + n])
    except ValueError:
        raise Ditolak("bentuk pesan salah") from None
    if not isinstance(kepala, dict):
        raise Ditolak("bentuk pesan salah")
    return kepala, isi[4 + n:]


class Sesi:
    def __init__(self, kunci=None, angka=""):
        self.kunci = kunci or secrets.token_bytes(32)
        self.angka = angka       # terisi bila kuncinya dibuat lewat alamat, bukan QR
        self.sid = _h(b"sid", self.kunci)[:8]
        self.id = self.sid.hex()
        self._naik = SecretBox(_h(b"naik", self.kunci)[:32])
        self._turun = SecretBox(_h(b"turun", self.kunci)[:32])
        self._nonce = set()
        self._gembok = threading.Lock()
        self.dibuat = time.monotonic()
        self.perangkat = None    # rahasia milik perangkat, tidak pernah ditampilkan
        self.nama = ""
        self.ip = ""
        self.tanya_nama = False  # jaringan tidak tahu namanya: halaman perangkat meminta pemiliknya mengisi
        self.terakhir = 0.0
        self.menunggu = 0        # jumlah long-poll yang sedang terbuka

    @property
    def rahasia(self):
        return base64.urlsafe_b64encode(self.kunci).rstrip(b"=").decode()

    @property
    def alat(self):
        """Pengenal tetap untuk layar komputer: tidak berubah saat perangkat yang sama menyambung ulang."""
        return _h(b"alat", self.perangkat.encode())[:8].hex()

    @property
    def aktif(self):
        return self.menunggu > 0 or time.monotonic() - self.terakhir < 8

    def dekripsi(self, badan):
        nonce = bytes(badan[8:32])
        try:
            isi = self._naik.decrypt(bytes(badan[32:]), nonce)
        except (CryptoError, ValueError):
            raise Ditolak("kunci salah") from None
        with self._gembok:
            if nonce in self._nonce:
                raise Ditolak("pesan diulang")
            self._nonce.add(nonce)
        self.terakhir = time.monotonic()
        return buka(isi), nonce

    def enkripsi(self, nonce, isi):
        return self._turun.encrypt(isi, _h(b"balas", nonce)[:24]).ciphertext


_TERLARANG = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]')
_NAMA_ALAT = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)$", re.I)


def nama_aman(nama):
    """Nama file yang aman di Windows; tidak pernah mengandung jalur folder."""
    nama = _TERLARANG.sub("_", str(nama).replace("\\", "/").split("/")[-1]).strip(" .")
    if not nama:
        nama = "file"
    if _NAMA_ALAT.match(nama.split(".")[0].strip()):
        nama = "_" + nama
    if len(nama) > 150:
        dasar, akhiran = os.path.splitext(nama)
        akhiran = akhiran[:20]
        nama = dasar[:150 - len(akhiran)] + akhiran
    return nama.rstrip(" .")


def nama_hp(nama):
    return " ".join(re.sub(r"[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]", " ", str(nama or "")).split())[:40]


def _bilangan(d, kunci, bawah, atas):
    v = d.get(kunci)
    if isinstance(v, bool) or not isinstance(v, int) or not bawah <= v <= atas:
        raise Gagal("Permintaan tidak lengkap.")
    return v


class Pusat:
    """Keadaan aplikasi. Setiap perubahan menaikkan `versi` dan membangunkan penunggu."""

    def __init__(self, folder_terima):
        self.folder_terima = folder_terima
        self.sementara = tempfile.mkdtemp(prefix="hancap-")
        self.kond = threading.Condition(threading.RLock())
        self.versi = 1           # semua perubahan, untuk layar komputer
        self.versi_hp = 1        # tanpa kabar kemajuan, supaya HP tidak dibangunkan terus
        self.sesi = {}           # sid -> Sesi yang sudah tersambung
        self.calon = {}          # sid -> Sesi perangkat baru yang menunggu izin di komputer
        self.pasangan = {}       # id -> pertukaran kunci yang menunggu langkah kedua
        self.baru = {}           # sid -> Sesi hasil pertukaran kunci yang belum menyapa
        self._tolak = [0, 0.0]   # penolakan beruntun lewat alamat, dan sampai kapan permintaan baru ditahan
        self.qr = Sesi()         # selalu ada, supaya HP yang halamannya tertutup bisa memindai lagi
        self.cari_nama = None    # fungsi(ip) -> nama perangkat dari jaringan, diisi server
        self.kiriman = []
        self.jaringan = []       # diisi server
        self.port = 0
        self.komputer = os.environ.get("COMPUTERNAME", "Komputer")
        self.bahasa = "id"       # bahasa layar komputer, diisi server
        self._terakhir_kabar = 0.0
        self.tutup = False

    # --- perubahan keadaan
    def kabari(self, hemat=False):
        with self.kond:
            kini = time.monotonic()
            if hemat and kini - self._terakhir_kabar < 0.3:
                return
            self._terakhir_kabar = kini
            self.versi += 1
            if not hemat:
                self.versi_hp += 1
            self.kond.notify_all()

    def tunggu_versi(self, sejak, batas=TUNGGU, apa="versi"):
        with self.kond:
            self.kond.wait_for(lambda: getattr(self, apa) != sejak or self.tutup, batas)
            return getattr(self, apa)

    def qr_baru(self):
        with self.kond:
            self.qr = Sesi()
            self.kabari()

    def rawat(self):
        """Dipanggil berkala: ganti QR yang kedaluwarsa, lupakan calon yang pergi."""
        with self.kond:
            kini = time.monotonic()
            if kini - self.qr.dibuat > UMUR_QR:
                self.qr_baru()
            for sid, s in list(self.calon.items()):
                if kini - s.terakhir > 15 or kini - s.dibuat > UMUR_QR + UMUR_CALON:
                    del self.calon[sid]
                    self.kabari()
            self._buang_pasangan(kini)

    def _buang_pasangan(self, kini):
        for d, umur in ((self.pasangan, lambda x: x["dibuat"]), (self.baru, lambda x: x.dibuat)):
            for i in [i for i, x in d.items() if kini - umur(x) > UMUR_PASANG]:
                del d[i]

    def izin(self, id_, boleh):
        with self.kond:
            s = self.calon.pop(bytes.fromhex(id_), None)
            if s and boleh:
                self._terima(s)
            if s and s.angka:
                n = 0 if boleh else self._tolak[0] + 1      # permintaan yang ditolak terus makin lama ditahan
                self._tolak = [n, time.monotonic() + min(5 * 2 ** (n - 1), 300) if n else 0.0]
            self.kabari()

    def _terima(self, s):
        lama = next((x for x in self.sesi.values() if x.perangkat == s.perangkat), None)
        if lama:
            self._gantikan(lama, s)
        self.sesi[s.sid] = s

    # --- kunci lewat alamat (lihat docstring modul)
    def pasang(self, d):
        """Satu langkah pertukaran kunci. Belum terlihat di layar komputer sampai perangkatnya menyapa."""
        def ambil(nama):
            try:
                b = bytes.fromhex(d.get(nama))
            except (TypeError, ValueError):
                b = b""
            if len(b) != 32:
                raise Gagal("Permintaan tidak lengkap.")
            return b
        with self.kond:
            kini = time.monotonic()
            self._buang_pasangan(kini)
            if "a" in d:
                if kini < self._tolak[1]:
                    raise Gagal("Permintaan sebelumnya baru saja ditolak. Tunggu sebentar, lalu coba lagi.")
                a = ambil("a")
                if len(self.pasangan) >= MAKS_PASANG:
                    raise Gagal("Terlalu banyak perangkat meminta sambungan. Coba lagi sebentar.")
                rahasia, nb, id_ = PrivateKey.generate(), secrets.token_bytes(32), secrets.token_hex(16)
                b = bytes(rahasia.public_key)
                self.pasangan[id_] = {"a": a, "b": b, "nb": nb, "rahasia": rahasia, "dibuat": kini}
                return {"id": id_, "b": b.hex(), "ikatan": _h(b"ikatan", a + b + nb)[:32].hex()}
            na = ambil("na")
            x = self.pasangan.pop(d.get("id") if isinstance(d.get("id"), str) else "", None)
            if not x:
                raise Gagal("Permintaan sambungan sudah kedaluwarsa. Coba lagi.")
            catatan = x["a"] + x["b"] + na + x["nb"]
            try:
                bersama = Box(x["rahasia"], PublicKey(x["a"])).shared_key()
            except (CryptoError, RuntimeError):
                raise Gagal("Permintaan tidak lengkap.") from None
            s = Sesi(_h(b"kunci", bersama + catatan)[:32],
                     "%06d" % (int.from_bytes(_h(b"angka", catatan)[:8], "big") % 1_000_000))
            if len(self.baru) >= MAKS_PASANG:
                raise Gagal("Terlalu banyak perangkat meminta sambungan. Coba lagi sebentar.")
            self.baru[s.sid] = s
            return {"nb": x["nb"].hex()}

    def putus(self, sid_hex):
        with self.kond:
            s = self.sesi.pop(bytes.fromhex(sid_hex), None)
            if not s:
                return
            for k in self.kiriman:
                if k["arah"] == "ke_pc" and k["sesi"] == s.id and k["status"] == "jalan":
                    self._gugurkan(k, "Sambungan diputus")
                elif k["arah"] == "ke_hp" and k["tujuan"].get(s.id, {}).get("status") in ("siap", "jalan"):
                    k["tujuan"][s.id].update(status="batal", pesan="Sambungan diputus")
            self.kabari()

    def _gantikan(self, lama, baru):
        """Perangkat yang sama menyambung lagi: sesi baru mewarisi kiriman sesi lama."""
        del self.sesi[lama.sid]
        baru.nama, baru.tanya_nama = lama.nama, lama.tanya_nama
        for k in self.kiriman:
            if k["arah"] == "ke_hp":
                k["tujuan"] = {baru.id if i == lama.id else i: t for i, t in k["tujuan"].items()}
                t = k["tujuan"].get(baru.id)
                if t and t["status"] == "jalan":            # halaman lama yang mengunduhnya sudah tidak ada
                    t["status"] = "siap"
            elif k["arah"] == "ke_pc" and k["sesi"] == lama.id:
                k["sesi"] = baru.id

    # --- komputer -> HP
    def _tambah(self, **k):
        k.update(id=secrets.token_hex(6), jam=time.strftime("%H:%M"), pesan="", byte=0, mulai=None, laju=0)
        if k["arah"] == "ke_pc":
            k["dari"] = self.sesi[k["sesi"]].nama if k["sesi"] in self.sesi else ""
        self.kiriman.append(k)
        self.kabari()
        return k

    def _sasaran(self, ke):
        """ke: 'semua' atau daftar Sesi.alat. Hasilnya satu catatan kemajuan per perangkat."""
        with self.kond:
            if not self.sesi:
                raise Gagal("Belum ada perangkat yang tersambung.")
            pilih = [s for s in self.sesi.values() if ke == "semua" or isinstance(ke, list) and s.alat in ke]
            if not pilih or ke != "semua" and len(pilih) != len(set(ke)):
                raise Gagal("Perangkat tujuan tidak tersambung. Pilih tujuan lagi.")
            return {s.id: {"nama": s.nama, "status": "siap", "pesan": "", "byte": 0, "mulai": None, "laju": 0} for s in pilih}

    def kirim_teks(self, teks, ke="semua"):
        if not teks.strip():
            raise Gagal("Teksnya kosong.")
        if len(teks) > MAKS_TEKS:
            raise Gagal("Teks terlalu panjang. Kirim sebagai file.")
        with self.kond:
            return self._tambah(arah="ke_hp", jenis="teks", teks=teks, nama="", ukuran=0,
                                tujuan=self._sasaran(ke))

    def kirim_file(self, jalur, nama=None, milik_kita=False, ke="semua"):
        ukuran = os.path.getsize(jalur)
        with self.kond:
            return self._tambah(arah="ke_hp", jenis="file", nama=nama or os.path.basename(jalur), ukuran=ukuran,
                                jalur=jalur, milik_kita=milik_kita, tujuan=self._sasaran(ke))

    def hapus(self, id_):
        with self.kond:
            k = next((k for k in self.kiriman if k["id"] == id_), None)
            if not k:
                return
            if k["arah"] == "ke_pc" and k["status"] == "jalan":
                self._gugurkan(k, "Dibatalkan")
            self.kiriman.remove(k)
            self._buang_sementara(k)
            self.kabari()

    @staticmethod
    def _buang_sementara(k):
        if k.get("milik_kita"):
            try:
                os.remove(k["jalur"])
            except OSError:
                pass

    # --- pesan dari HP
    def layani(self, badan, ip_lokal, ip_hp=""):
        if not 32 + 16 <= len(badan) <= MAKS_PESAN:
            raise Ditolak("ukuran salah")
        sid = bytes(badan[:8])
        with self.kond:
            s = self.sesi.get(sid) or self.calon.get(sid) or self.baru.get(sid) or (self.qr if self.qr and self.qr.sid == sid else None)
        if not s:
            raise Ditolak("sesi tidak ada")
        (kepala, muatan), nonce = s.dekripsi(badan)
        try:
            op = kepala.get("op")
            if op == "halo":
                balas = self._halo(s, kepala, ip_lokal, ip_hp), b""
            else:
                with self.kond:
                    dikenal = self.sesi.get(sid) is s or op == "nama" and self.calon.get(sid) is s
                    if not dikenal or kepala.get("perangkat") != s.perangkat:
                        raise Ditolak("perangkat lain")
                f = getattr(self, "_op_" + str(op), None) if str(op).isalpha() else None
                if not f:
                    raise Gagal("Permintaan tidak dikenal.")
                balas = f(s, kepala, muatan)
            isi = bungkus({"ok": True, **balas[0]}, balas[1])
        except Gagal as e:
            isi = bungkus(e.balasan)
        except OSError as e:
            isi = bungkus(Gagal("Komputer gagal membaca atau menulis file ({sebab}).", sebab=e.strerror or "I/O").balasan)
        return s.enkripsi(nonce, isi)

    def _halo(self, s, d, ip_lokal, ip_hp):
        perangkat = d.get("perangkat")
        if not isinstance(perangkat, str) or not 16 <= len(perangkat) <= 64:
            raise Gagal("Permintaan tidak lengkap.")
        with self.kond:
            if s.perangkat is None:
                if self.qr is not s and s.sid not in self.baru:
                    raise Ditolak("QR sudah diganti")
                if s.angka:                                 # satu permintaan per perangkat; halaman bisa dimuat ulang
                    self.calon = {i: x for i, x in self.calon.items() if not (x.angka and x.perangkat == perangkat)}
                lama = not s.angka and any(x.perangkat == perangkat for x in self.sesi.values())
                # HP pertama yang memindai QR langsung diterima. Perangkat berikutnya perlu izin, karena QR selalu
                # terlihat di layar; perangkat yang memakai alamat selalu perlu izin.
                langsung = lama or not s.angka and not self.sesi
                if not langsung and (len(self.calon) >= MAKS_CALON or s.angka and sum(
                        1 for x in self.calon.values() if x.angka) >= MAKS_CALON_ANGKA):
                    raise Gagal("Terlalu banyak perangkat menunggu izin di komputer.")
                s.perangkat, s.ip = perangkat, ip_hp
                s.nama = nama_hp(d.get("nama")) or "Perangkat"
                if langsung:
                    self._terima(s)
                else:
                    self.calon[s.sid] = s
                if s.angka:
                    del self.baru[s.sid]
                    self.kabari()
                else:
                    self.qr_baru()
                if not lama and not d.get("nama_sendiri") and self.cari_nama:
                    threading.Thread(target=self._namai, args=(s,), daemon=True).start()
            elif s.perangkat != perangkat:
                raise Gagal("Kode QR ini sudah dipakai perangkat lain. Pindai kode yang sekarang tampil di komputer.")
            if s.sid not in self.sesi:
                return {"komputer": self.komputer, "menunggu_izin": True, "nama": s.nama, "bahasa": self.bahasa}
            jenis = {j["ip"]: j["jenis"] for j in self.jaringan}
            ada_kabel = "kabel" in jenis.values() and jenis.get(ip_lokal) != "kabel"
            return {"komputer": self.komputer, "alamat": ["%s:%d" % (ip, self.port) for ip in jenis],
                    "ada_kabel": ada_kabel, "nama": s.nama}

    def _namai(self, s):
        """Nama perangkat menurut router; dipakai selama pemilik HP belum mengisi nama sendiri."""
        asal, nama = s.nama, nama_hp(self.cari_nama(s.ip))
        with self.kond:
            if s.nama == asal:
                s.nama, s.tanya_nama = nama or asal, not nama
                self.kabari()

    def _op_nama(self, s, d, _):
        nama = nama_hp(d.get("nama"))
        if not nama:
            raise Gagal("Nama perangkat tidak boleh kosong.")
        with self.kond:
            s.nama, s.tanya_nama = nama, False
            self.kabari()
        return {"nama": nama}, b""

    def _op_tunggu(self, s, d, _):
        sejak = _bilangan(d, "sejak", 0, 2**53)
        s.menunggu += 1
        try:
            versi = self.tunggu_versi(sejak, apa="versi_hp")
        finally:
            s.menunggu -= 1
            s.terakhir = time.monotonic()
        with self.kond:
            if self.sesi.get(s.sid) is not s:
                raise Ditolak("diputus")
            daftar = [{x: k[x] for x in ("id", "jenis", "nama", "ukuran", "jam")} | {"teks": k.get("teks", "")}
                      for k in self.kiriman if k["arah"] == "ke_hp" and k["tujuan"].get(s.id, {}).get("status", "batal") != "batal"]
        return {"versi": versi, "kiriman": daftar, "nama": s.nama, "tanya_nama": s.tanya_nama}, b""

    def _op_ukur(self, s, d, _):
        return {}, bytes(_bilangan(d, "n", 1, 512 * 1024))

    def _cari(self, s, d, arah):
        with self.kond:
            for k in self.kiriman:
                if k["id"] == d.get("id") and k["arah"] == arah and k["jenis"] == "file" and (
                        s.id in k["tujuan"] if arah == "ke_hp" else k["sesi"] == s.id):
                    return k
        raise Gagal("Kiriman ini sudah tidak ada di komputer.")

    def _maju(self, k, n, ukuran):
        """k: kiriman dari perangkat, atau catatan satu tujuan pada kiriman ke perangkat."""
        with self.kond:
            kini = time.monotonic()
            k["mulai"] = k["mulai"] or kini
            k["byte"] = min(k["byte"] + n, ukuran)
            k["laju"] = k["byte"] / max(kini - k["mulai"], 0.2)
            if k["status"] in ("siap", "selesai"):
                k["status"] = "jalan"
            self.kabari(hemat=True)

    def _op_baca(self, s, d, _):
        k = self._cari(s, d, "ke_hp")
        t = k["tujuan"].get(s.id)
        if not t:
            raise Ditolak("sesi sudah digantikan")
        off = _bilangan(d, "off", 0, max(k["ukuran"] - 1, 0))
        n = min(_bilangan(d, "n", 1, MAKS_POTONG), k["ukuran"] - off)
        if off == 0:
            with self.kond:
                t["byte"], t["mulai"] = 0, None
        with open(k["jalur"], "rb") as f:
            if os.fstat(f.fileno()).st_size != k["ukuran"]:
                raise Gagal("File di komputer berubah sejak dikirim. Kirim ulang.")
            f.seek(off)
            data = f.read(n)
        self._maju(t, len(data), k["ukuran"])
        return {}, data

    def _op_beres(self, s, d, _):
        """HP sudah menerima file utuh, atau pengguna sudah menyalin teks."""
        with self.kond:
            for k in self.kiriman:
                if k["id"] == d.get("id") and k["arah"] == "ke_hp" and s.id in k["tujuan"]:
                    k["tujuan"][s.id].update(status="selesai", byte=k["ukuran"])
                    self.kabari()
        return {}, b""

    # --- HP -> komputer
    def _op_teks(self, s, d, _):
        teks = d.get("teks")
        if not isinstance(teks, str) or not teks.strip():
            raise Gagal("Teksnya kosong.")
        if len(teks) > MAKS_TEKS:
            raise Gagal("Teks terlalu panjang. Kirim sebagai file.")
        with self.kond:
            self._tambah(arah="ke_pc", jenis="teks", teks=teks, nama="", ukuran=0, sesi=s.id, status="selesai")
        return {}, b""

    def _op_mulai(self, s, d, _):
        ukuran = _bilangan(d, "ukuran", 0, 2**45)
        nama = nama_aman(d.get("nama") or "file")
        os.makedirs(self.folder_terima, exist_ok=True)
        if ukuran > shutil.disk_usage(self.folder_terima).free - 200 * 1024 * 1024:
            raise Gagal("Ruang di komputer tidak cukup untuk file ini.")
        with self.kond:
            if sum(1 for k in self.kiriman if k["arah"] == "ke_pc" and k["status"] == "jalan") >= 20:
                raise Gagal("Terlalu banyak file sekaligus.")
            jalur = os.path.join(self.folder_terima, ".%s.sebagian" % secrets.token_hex(8))
            open(jalur, "xb").close()
            k = self._tambah(arah="ke_pc", jenis="file", nama=nama, ukuran=ukuran, sesi=s.id, status="jalan",
                             jalur=jalur, potong={}, gembok=threading.Lock())
        return {"id": k["id"]}, b""

    def _op_tulis(self, s, d, muatan):
        k = self._cari(s, d, "ke_pc")
        off = _bilangan(d, "off", 0, k["ukuran"])
        if not muatan or len(muatan) > MAKS_POTONG or off + len(muatan) > k["ukuran"]:
            raise Gagal("Potongan file tidak cocok.")
        with k["gembok"]:
            if k["status"] != "jalan":
                raise Gagal(k["pesan"] or "Pengiriman sudah berhenti.")
            if k["potong"].get(off) != len(muatan):       # potongan ulang boleh, tidak dihitung dua kali
                with open(k["jalur"], "r+b") as f:
                    f.seek(off)
                    f.write(muatan)
                k["potong"][off] = len(muatan)
                self._maju(k, len(muatan), k["ukuran"])
        return {}, b""

    def _op_tutup(self, s, d, _):
        k = self._cari(s, d, "ke_pc")
        with k["gembok"]:
            if k["status"] == "selesai":
                return {}, b""
            akhir = 0
            for off in sorted(k["potong"]):               # harus menutup file tanpa celah
                if off != akhir:
                    break
                akhir += k["potong"][off]
            if k["status"] != "jalan" or akhir != k["ukuran"]:
                raise Gagal("File belum lengkap.")
            dasar, akhiran = os.path.splitext(k["nama"])
            for i in range(1, 10000):
                tujuan = os.path.join(self.folder_terima, k["nama"] if i == 1 else "%s (%d)%s" % (dasar, i, akhiran))
                try:
                    os.rename(k["jalur"], tujuan)         # di Windows gagal bila tujuan sudah ada
                    break
                except FileExistsError:
                    continue
            else:
                raise Gagal("Nama file sudah terlalu banyak dipakai.")
            with self.kond:
                k.update(jalur=tujuan, nama=os.path.basename(tujuan), status="selesai", byte=k["ukuran"])
                self.kabari()
        return {}, b""

    def _op_batal(self, s, d, _):
        k = self._cari(s, d, "ke_pc")
        with k["gembok"]:
            if k["status"] == "jalan":
                self._gugurkan(k, "Dibatalkan dari perangkat")
                self.kabari()
        return {}, b""

    def _gugurkan(self, k, pesan):
        k["status"], k["pesan"] = "batal", pesan
        try:
            os.remove(k["jalur"])
        except OSError:
            pass

    # --- untuk layar komputer
    def ringkas(self):
        with self.kond:
            nama = {s.id: s.nama for s in self.sesi.values()}      # nama bisa diganti setelah kiriman dibuat
            for k in self.kiriman:
                if k["arah"] == "ke_pc":
                    k["dari"] = nama.get(k["sesi"], k["dari"])
                else:
                    for i, t in k["tujuan"].items():
                        t["nama"] = nama.get(i, t["nama"])
            umum, maju = ("id", "arah", "jenis", "nama", "ukuran", "jam"), ("status", "pesan", "byte", "laju")
            return {
                "versi": self.versi, "komputer": self.komputer, "folder": self.folder_terima,
                "jaringan": self.jaringan, "port": self.port,
                "hp": [{"id": s.id, "alat": s.alat, "nama": s.nama, "aktif": s.aktif} for s in self.sesi.values()],
                "calon": [{"id": s.id, "nama": s.nama, "angka": s.angka} for s in self.calon.values()],
                "kiriman": [{x: k[x] for x in umum} | {"teks": k.get("teks", "")[:4000]} | (
                    {x: k[x] for x in maju + ("dari",)} if k["arah"] == "ke_pc" else
                    {"tujuan": [{x: t[x] for x in maju + ("nama",)} for t in k["tujuan"].values()]})
                            for k in reversed(self.kiriman)],
            }

    def teks_utuh(self, id_):
        with self.kond:
            return next((k["teks"] for k in self.kiriman if k["id"] == id_ and k["jenis"] == "teks"), None)

    def bereskan(self):
        with self.kond:
            self.tutup = True
            for k in self.kiriman:
                if k["arah"] == "ke_pc" and k["status"] == "jalan":
                    self._gugurkan(k, "Aplikasi ditutup")
            self.sesi.clear()
            self.calon.clear()
            self.pasangan.clear()
            self.baru.clear()
            self.kabari()
        shutil.rmtree(self.sementara, ignore_errors=True)
