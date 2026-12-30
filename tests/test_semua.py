"""python -m unittest discover tests"""
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

DI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [DI, os.path.join(DI, "pustaka"), os.path.join(DI, "tests")]

from nacl.public import Box, PrivateKey, PublicKey  # noqa: E402
from nacl.secret import SecretBox  # noqa: E402

import kunci_bahasa  # noqa: E402
from hancap import __version__, bahasa, inti, pembaruan, server, windows  # noqa: E402
from hancap.inti import Ditolak, Pusat, _h, bungkus, buka, nama_aman  # noqa: E402


class HP:
    """Tiruan halaman HP, langsung ke Pusat tanpa jaringan."""

    def __init__(self, pusat, kunci=None, perangkat=None):
        self.p, self.kunci = pusat, kunci or pusat.qr.kunci
        self.perangkat = perangkat or secrets.token_hex(16)

    def bungkus(self, op, muatan=b"", **d):
        nonce = secrets.token_bytes(24)
        isi = bungkus({"op": op, "perangkat": self.perangkat, **d}, muatan)
        return _h(b"sid", self.kunci)[:8] + nonce + SecretBox(_h(b"naik", self.kunci)[:32]).encrypt(isi, nonce).ciphertext

    def buka(self, badan, balasan):
        return buka(SecretBox(_h(b"turun", self.kunci)[:32]).decrypt(balasan, _h(b"balas", badan[8:32])[:24]))

    def minta(self, op, muatan=b"", **d):
        b = self.bungkus(op, muatan, **d)
        return self.buka(b, self.p.layani(b, "1.2.3.4"))


def lewat_alamat(pusat, perangkat=None):
    """Tiruan laptop: kunci dibuat bersama komputer, tanpa QR. Mengembalikan (HP, angka)."""
    milik, na = PrivateKey.generate(), secrets.token_bytes(32)
    a = bytes(milik.public_key)
    satu = pusat.pasang({"a": a.hex()})
    nb = bytes.fromhex(pusat.pasang({"id": satu["id"], "na": na.hex()})["nb"])
    b = bytes.fromhex(satu["b"])
    assert _h(b"ikatan", a + b + nb)[:32].hex() == satu["ikatan"]
    catatan = a + b + na + nb
    kunci = _h(b"kunci", Box(milik, PublicKey(b)).shared_key() + catatan)[:32]
    return HP(pusat, kunci, perangkat), "%06d" % (int.from_bytes(_h(b"angka", catatan)[:8], "big") % 1_000_000)


class Dasar(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.p = Pusat(self.folder)
        self.hp = HP(self.p)

    def tearDown(self):
        self.p.bereskan()
        shutil.rmtree(self.folder, ignore_errors=True)

    def sambung(self):
        k, _ = self.hp.minta("halo", nama="HP uji")
        self.assertTrue(k["ok"], k)


class UjiKeamanan(Dasar):
    def test_kunci_salah_ditolak(self):
        for hp in (HP(self.p, secrets.token_bytes(32)),):
            with self.assertRaises(Ditolak):
                hp.minta("halo")
        b = bytearray(self.hp.bungkus("halo"))
        b[-1] ^= 1
        with self.assertRaises(Ditolak):
            self.p.layani(bytes(b), "")

    def test_pesan_tidak_bisa_diulang(self):
        self.sambung()
        b = self.hp.bungkus("teks", teks="rahasia")
        self.p.layani(b, "")
        with self.assertRaises(Ditolak):
            self.p.layani(b, "")
        self.assertEqual(len(self.p.kiriman), 1)

    def test_qr_hanya_untuk_satu_hp(self):
        self.sambung()
        lain = HP(self.p, self.hp.kunci)
        self.assertFalse(lain.minta("halo")[0]["ok"])
        with self.assertRaises(Ditolak):
            lain.minta("tunggu", sejak=0)

    def test_halo_wajib_dan_putus(self):
        with self.assertRaises(Ditolak):
            self.hp.minta("ukur", n=5)
        self.sambung()
        self.p.putus(_h(b"sid", self.hp.kunci)[:8].hex())
        with self.assertRaises(Ditolak):
            self.hp.minta("ukur", n=5)

    def test_qr_kedaluwarsa(self):
        self.p.qr.dibuat -= inti.UMUR_QR + 1
        self.p.rawat()
        with self.assertRaises(Ditolak):
            self.hp.minta("halo")

    def test_hp_tidak_bisa_minta_file_lain(self):
        self.sambung()
        jalur = os.path.join(self.folder, "x.txt")
        open(jalur, "w").close()
        satu = self.p.kirim_file(jalur)
        dua = HP(self.p)
        self.assertTrue(dua.minta("halo")[0]["menunggu_izin"])
        with self.assertRaises(Ditolak):                  # belum diizinkan: tidak bisa apa-apa
            dua.minta("tunggu", sejak=0)
        self.p.izin(self.p.ringkas()["calon"][0]["id"], True)
        self.assertNotIn("menunggu_izin", dua.minta("halo")[0])
        self.assertFalse(dua.minta("baca", id=satu["id"], off=0, n=1)[0]["ok"])
        for op in ("_halo", "layani", "", None, "__class__", "kirim_file"):
            self.assertFalse(self.hp.minta(op)[0]["ok"], op)

    def test_nama_aman(self):
        for a, b in {"..\\..\\Startup\\a.bat": "a.bat", "../../x": "x", "C:\\a:b.txt": "a_b.txt", "con.txt": "_con.txt", "": "file",
                     "...": "file", "foto\u202egpj.exe": "foto_gpj.exe", "a. ": "a", "NUL": "_NUL", "é ñ.pdf": "é ñ.pdf"}.items():
            self.assertEqual(nama_aman(a), b)
        self.assertLessEqual(len(nama_aman("a" * 500 + ".pdf")), 150)


class UjiSambungUlang(Dasar):
    def test_hp_sama_memindai_lagi(self):
        """Tab di HP tertutup: QR tetap ada, tanpa izin ulang, dan kiriman lama ikut."""
        self.sambung()
        self.hp.minta("nama", nama="HP  Farid")
        self.p.kirim_teks("lama")
        baru = HP(self.p, perangkat=self.hp.perangkat)
        k = baru.minta("halo", nama="HP Android")[0]
        self.assertEqual((k["nama"], "menunggu_izin" in k), ("HP Farid", False))
        self.assertEqual(len(self.p.sesi), 1)
        self.assertEqual(baru.minta("tunggu", sejak=0)[0]["kiriman"][0]["teks"], "lama")
        with self.assertRaises(Ditolak):
            self.hp.minta("tunggu", sejak=0)

    def test_hp_kedua_ditolak(self):
        self.sambung()
        dua = HP(self.p)
        dua.minta("halo")
        self.p.kirim_teks("hanya untuk HP pertama")
        self.p.izin(self.p.ringkas()["calon"][0]["id"], False)
        with self.assertRaises(Ditolak):
            dua.minta("halo")
        self.assertEqual(len(self.p.sesi), 1)

    def test_calon_dibatasi_dan_dilupakan(self):
        self.sambung()
        for _ in range(inti.MAKS_CALON):
            HP(self.p).minta("halo")
        self.assertFalse(HP(self.p).minta("halo")[0]["ok"])
        for s in self.p.calon.values():
            s.terakhir -= 60
        self.p.rawat()
        self.assertEqual(self.p.calon, {})

    def test_nama_dari_jaringan(self):
        self.p.cari_nama = lambda ip: "X1234" if ip == "10.0.0.9" else ""
        for sendiri, hasil in ((False, "X1234"), (True, "Punyaku")):
            p = Pusat(self.folder)
            p.cari_nama = self.p.cari_nama
            hp = HP(p)
            b = hp.bungkus("halo", nama="Punyaku", nama_sendiri=sendiri)
            p.layani(b, "", "10.0.0.9")
            for _ in range(50):
                if next(iter(p.sesi.values())).nama == hasil:
                    break
                time.sleep(0.02)
            self.assertEqual(next(iter(p.sesi.values())).nama, hasil)
            p.bereskan()


    def test_minta_nama_bila_jaringan_tidak_tahu(self):
        for jaringan, sendiri, tanya in (("", False, True), ("X1234", False, False), ("", True, False)):
            p = Pusat(self.folder)
            p.cari_nama = lambda ip, n=jaringan: n
            hp = HP(p)
            p.layani(hp.bungkus("halo", nama="HP Android", nama_sendiri=sendiri), "", "10.0.0.9")
            time.sleep(0.1)
            self.assertEqual(hp.minta("tunggu", sejak=0)[0]["tanya_nama"], tanya, (jaringan, sendiri))
            hp.minta("nama", nama="Punyaku")
            self.assertFalse(hp.minta("tunggu", sejak=0)[0]["tanya_nama"])
            p.bereskan()


class UjiNamaRouter(unittest.TestCase):
    def router(self, jawab):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        s.settimeout(3)

        def layani():
            d, a = s.recvfrom(2048)
            s.sendto(jawab(d), a)
        threading.Thread(target=layani, daemon=True).start()
        self.addCleanup(s.close)
        return s.getsockname()[1]

    def test_jawaban_router(self):
        ptr = lambda n: b"\xc0\x0c\0\x0c\0\1\0\0\0\0" + len(n).to_bytes(2, "big") + n  # noqa: E731
        kepala = lambda d, n=1, kode=0: d[:2] + bytes([0x81, 0x80 | kode]) + d[4:6] + n.to_bytes(2, "big") + d[8:]  # noqa: E731
        for jawab, hasil in (
                (lambda d: kepala(d) + ptr(b"\x07HP-Budi\3lan\0"), "HP-Budi.lan"),
                (lambda d: kepala(d, 0, 3), ""),                                       # tidak dikenal
                (lambda d: b"zz" + kepala(d)[2:] + ptr(b"\5palsu\0"), ""),            # nomor lain
                (lambda d: kepala(d) + ptr(b"\xc0\x28"), ""),                         # penunjuk ke dirinya atau rusak
                (lambda d: kepala(d) + b"\xc0", ""), (lambda d: b"", "")):
            self.assertEqual(windows._tanya_router("10.0.0.9", "127.0.0.1", 1, self.router(jawab)), hasil)

    def test_rapikan_dan_urutan(self):
        for n, h in (("X1234", "X1234"), ("HP-Budi.lan", "HP Budi"), ("android-3f2a9c11d0", ""), ("Android", ""), ("Android-Budi", "Android Budi"), ("192", "")):
            self.assertEqual(windows._rapikan(n), h)
        with mock.patch.object(windows, "gerbang", {"0.0.0.0", "10.0.0.1"}), mock.patch.object(
                windows.socket, "gethostbyaddr", side_effect=OSError), mock.patch.object(
                windows, "_tanya_router", return_value="HP-Budi") as t:
            self.assertEqual(windows.nama_perangkat("10.0.0.9"), "HP Budi")
            t.assert_called_once_with("10.0.0.9", "10.0.0.1")
            self.assertEqual(windows.nama_perangkat("10.0.0.1"), "")                   # HP terlihat dari alamat router


class UjiAlamat(Dasar):
    def test_selalu_perlu_izin_dan_angka_sama(self):
        laptop, angka = lewat_alamat(self.p)
        self.assertEqual(self.p.ringkas()["calon"], [])       # belum menyapa: tidak mengganggu layar
        self.assertTrue(laptop.minta("halo", nama="Laptop")[0]["menunggu_izin"])
        with self.assertRaises(Ditolak):
            laptop.minta("tunggu", sejak=0)
        self.assertTrue(laptop.minta("nama", nama="Laptop Uji")[0]["ok"])
        c = self.p.ringkas()["calon"][0]
        self.assertEqual((c["angka"], c["nama"]), (angka, "Laptop Uji"))
        self.p.izin(c["id"], True)
        self.assertNotIn("menunggu_izin", laptop.minta("halo")[0])
        self.assertTrue(laptop.minta("teks", teks="halo")[0]["ok"])

    def test_dimuat_ulang_dan_menyambung_lagi(self):
        laptop, _ = lewat_alamat(self.p)
        laptop.minta("halo")
        lagi, angka = lewat_alamat(self.p, laptop.perangkat)
        lagi.minta("halo")
        self.assertEqual([c["angka"] for c in self.p.ringkas()["calon"]], [angka])
        self.p.izin(self.p.ringkas()["calon"][0]["id"], True)
        self.p.kirim_teks("lama")
        baru, _ = lewat_alamat(self.p, laptop.perangkat)
        self.assertTrue(baru.minta("halo")[0]["menunggu_izin"])   # mengenal perangkatnya tidak menggantikan izin
        self.p.izin(self.p.ringkas()["calon"][0]["id"], True)
        self.assertEqual(len(self.p.sesi), 1)
        self.assertEqual(baru.minta("tunggu", sejak=0)[0]["kiriman"][0]["teks"], "lama")

    def test_penolakan_menahan_permintaan(self):
        laptop, _ = lewat_alamat(self.p)
        laptop.minta("halo")
        self.p.izin(self.p.ringkas()["calon"][0]["id"], False)
        with self.assertRaises(Ditolak):
            laptop.minta("halo")
        with self.assertRaises(inti.Gagal):
            lewat_alamat(self.p)
        self.sambung()                                        # QR tidak ikut tertahan
        self.p._tolak[1] = 0
        lewat_alamat(self.p)

    def test_dibatasi(self):
        for _ in range(inti.MAKS_CALON_ANGKA):
            lewat_alamat(self.p)[0].minta("halo")
        self.assertFalse(lewat_alamat(self.p)[0].minta("halo")[0]["ok"])
        for d in ({}, {"a": "zz"}, {"a": 5}, {"a": "00" * 31}, {"id": "x", "na": "00" * 32}, {"id": [], "na": "00" * 32}):
            with self.assertRaises(inti.Gagal):
                self.p.pasang(d)
        nol = self.p.pasang({"a": "00" * 32})                 # titik lemah: kunci bersamanya bisa ditebak
        with self.assertRaises(inti.Gagal):
            self.p.pasang({"id": nol["id"], "na": "00" * 32})
        self.p.pasangan.clear()
        for _ in range(inti.MAKS_PASANG):
            self.p.pasang({"a": "11" * 32})
        with self.assertRaises(inti.Gagal):
            self.p.pasang({"a": "11" * 32})
        for x in self.p.pasangan.values():
            x["dibuat"] -= 60
        self.p.rawat()
        self.assertEqual(self.p.pasangan, {})


class UjiTujuan(Dasar):
    def setUp(self):
        super().setUp()
        self.sambung()
        self.dua = lewat_alamat(self.p)[0]
        self.dua.minta("halo", nama="Laptop")
        self.p.izin(self.p.ringkas()["calon"][0]["id"], True)
        self.alat = {h["nama"]: h["alat"] for h in self.p.ringkas()["hp"]}

    def daftar(self, hp):
        return [k["teks"] for k in hp.minta("tunggu", sejak=0)[0]["kiriman"]]

    def test_hanya_ke_yang_dipilih(self):
        self.p.kirim_teks("untuk laptop", [self.alat["Laptop"]])
        self.p.kirim_teks("untuk semua", "semua")
        self.assertEqual(self.daftar(self.hp), ["untuk semua"])
        self.assertEqual(self.daftar(self.dua), ["untuk laptop", "untuk semua"])
        for ke in (None, [], ["tidak ada"], [self.alat["Laptop"], "tidak ada"], "lain"):
            with self.assertRaises(inti.Gagal):
                self.p.kirim_teks("x", ke)

    def test_status_per_perangkat(self):
        jalur = os.path.join(self.folder, "a.bin")
        with open(jalur, "wb") as f:
            f.write(b"x" * 1000)
        k = self.p.kirim_file(jalur, ke="semua")
        self.hp.minta("baca", id=k["id"], off=0, n=1000)
        self.hp.minta("beres", id=k["id"])
        self.dua.minta("baca", id=k["id"], off=0, n=400)
        status = lambda: {t["nama"]: (t["status"], t["byte"]) for t in self.p.ringkas()["kiriman"][0]["tujuan"]}  # noqa: E731
        self.assertEqual(status(), {"HP uji": ("selesai", 1000), "Laptop": ("jalan", 400)})
        self.p.putus(next(s.id for s in self.p.sesi.values() if s.nama == "Laptop"))
        self.assertEqual(status(), {"HP uji": ("selesai", 1000), "Laptop": ("batal", 400)})

    def test_pengenal_tetap_dan_rahasia_tidak_bocor(self):
        baru = HP(self.p, perangkat=self.hp.perangkat)
        baru.minta("halo")
        self.assertIn(self.alat["HP uji"], [h["alat"] for h in self.p.ringkas()["hp"]])
        self.assertNotIn(self.hp.perangkat, json.dumps(self.p.ringkas()))


class UjiKiriman(Dasar):
    def test_teks_dua_arah(self):
        self.sambung()
        self.p.kirim_teks("Halo 👋\nbaris")
        k, _ = self.hp.minta("tunggu", sejak=0)
        self.assertEqual(k["kiriman"][0]["teks"], "Halo 👋\nbaris")
        self.hp.minta("teks", teks="balik")
        self.assertEqual(self.p.kiriman[-1]["teks"], "balik")

    def test_file_ke_hp(self):
        self.sambung()
        data = os.urandom(700_001)
        jalur = os.path.join(self.folder, "a.bin")
        with open(jalur, "wb") as f:
            f.write(data)
        k = self.p.kirim_file(jalur)
        hasil = b"".join(self.hp.minta("baca", id=k["id"], off=o, n=100_000)[1] for o in range(0, len(data), 100_000))
        self.assertEqual(hasil, data)
        self.hp.minta("beres", id=k["id"])
        self.assertEqual([t["status"] for t in k["tujuan"].values()], ["selesai"])
        with open(jalur, "ab") as f:
            f.write(b"x")
        self.assertIn("berubah", self.hp.minta("baca", id=k["id"], off=0, n=1)[0]["galat"])

    def unggah(self, nama, data, urut=1, n=1000):
        id_ = self.hp.minta("mulai", nama=nama, ukuran=len(data))[0]["id"]
        for o in list(range(0, len(data), n))[::urut]:
            self.assertTrue(self.hp.minta("tulis", data[o:o + n], id=id_, off=o)[0]["ok"])
        return id_, self.hp.minta("tutup", id=id_)[0]

    def test_file_ke_pc_acak_dan_nama_kembar(self):
        self.sambung()
        data = os.urandom(5500)
        for urut in (1, -1):
            self.assertTrue(self.unggah("foto.jpg", data, urut)[1]["ok"])
        self.assertTrue(self.unggah("kosong.txt", b"")[1]["ok"])
        self.assertEqual(sorted(os.listdir(self.folder)), ["foto (2).jpg", "foto.jpg", "kosong.txt"])
        with open(os.path.join(self.folder, "foto (2).jpg"), "rb") as f:
            self.assertEqual(f.read(), data)

    def test_dua_arah_bergantian(self):
        """Kiriman ke perangkat tidak punya status bersama; jalur lain tidak boleh mengandalkannya."""
        self.sambung()
        self.p.kirim_teks("ke perangkat")
        self.assertTrue(self.unggah("a.txt", b"abc")[1]["ok"])
        self.hp.minta("mulai", nama="b", ukuran=3)
        for k in list(self.p.kiriman):
            self.p.hapus(k["id"])
        self.assertEqual(self.p.kiriman, [])

    def test_file_bercelah_ditolak(self):
        self.sambung()
        id_ = self.hp.minta("mulai", nama="a", ukuran=300)[0]["id"]
        self.hp.minta("tulis", b"x" * 100, id=id_, off=200)
        self.hp.minta("tulis", b"x" * 100, id=id_, off=200)
        self.assertFalse(self.hp.minta("tutup", id=id_)[0]["ok"])
        self.assertFalse(self.hp.minta("tulis", b"x" * 101, id=id_, off=200)[0]["ok"])
        self.hp.minta("batal", id=id_)
        self.assertEqual(os.listdir(self.folder), [])

    def test_ditutup_membersihkan(self):
        self.sambung()
        self.hp.minta("mulai", nama="a", ukuran=300)
        self.p.bereskan()
        self.assertEqual(os.listdir(self.folder), [])
        self.assertFalse(os.path.exists(self.p.sementara))

    def test_kemajuan_tidak_membangunkan_hp(self):
        self.sambung()
        lama = self.p.versi_hp
        self.p._terakhir_kabar = 0
        self.p.kabari(hemat=True)
        self.assertEqual(self.p.versi_hp, lama)


class UjiHTTP(Dasar):
    def setUp(self):
        super().setUp()
        self.s = server.buat_layanan_hp(self.p)
        self.pc = server.LayananPC(self.p)
        for s in (self.s, self.pc):
            threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()

    def tearDown(self):
        for s in (self.s, self.pc):
            s.shutdown()
            s.server_close()
        super().tearDown()

    def minta(self, port, cara, jalur, badan=None, kepala=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        c.request(cara, jalur, badan, kepala or {})
        r = c.getresponse()
        isi = r.read()
        c.close()
        return r.status, isi, r

    def test_layanan_hp(self):
        port = self.s.server_port
        st, isi, r = self.minta(port, "GET", "/")
        self.assertEqual(st, 200)
        self.assertNotIn(self.p.qr.rahasia.encode(), isi)
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
        for j in ("/pc.js", "/../inti.py", "/api/keadaan", "/web/hp.html"):
            self.assertEqual(self.minta(port, "GET", j)[0], 404)
        self.assertEqual(self.minta(port, "POST", "/api", b"x" * 100)[0], 403)
        self.assertEqual(self.minta(port, "POST", "/api", None, {"Content-Length": "99999999"})[0], 413)
        b = self.hp.bungkus("halo")
        st, isi, _ = self.minta(port, "POST", "/api", b)
        self.assertTrue(self.hp.buka(b, isi)[0]["ok"])
        self.assertEqual(self.minta(port, "GET", "/ikon.png")[1][:4], b"\x89PNG")
        st, isi, r = self.minta(port, "POST", "/pasang", json.dumps({"a": "11" * 32}))
        self.assertTrue(json.loads(isi)["ok"])
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))
        for badan, kode in ((b"[]", 400), (b"\xff", 400), (b"{" * 2000, 413)):
            self.assertEqual(self.minta(port, "POST", "/pasang", badan)[0], kode)

    def test_layanan_pc_butuh_token_dan_host(self):
        port, t = self.pc.server_port, self.pc.token
        self.assertEqual(self.pc.server_address[0], "127.0.0.1")
        self.assertEqual(self.minta(port, "GET", "/api/keadaan")[0], 403)
        self.assertEqual(self.minta(port, "GET", "/api/keadaan", None, {"X-Kunci": t, "Host": "jahat.example"})[0], 403)
        self.assertEqual(self.minta(port, "POST", "/api/teks", b"{}", {"X-Kunci": "salah"})[0], 403)
        st, isi, _ = self.minta(port, "GET", "/api/keadaan", None, {"X-Kunci": t})
        self.assertEqual((st, json.loads(isi)["hp"]), (200, []))
        h = {"X-Kunci": t, "X-Nama": "a%20b.txt", "X-Ke": '"semua"'}
        self.assertFalse(json.loads(self.minta(port, "POST", "/api/unggah", b"abc", h)[1])["ok"])
        self.sambung()
        self.assertTrue(json.loads(self.minta(port, "POST", "/api/unggah", b"abc", h)[1])["ok"])
        tanpa = {"X-Kunci": t, "X-Nama": "a"}             # tujuan wajib disebut; tidak diam-diam ke semua
        self.assertFalse(json.loads(self.minta(port, "POST", "/api/unggah", b"abc", tanpa)[1])["ok"])
        self.assertFalse(json.loads(self.minta(port, "POST", "/api/teks", b'{"teks": "x"}', {"X-Kunci": t})[1])["ok"])
        self.assertEqual(len(self.p.kiriman), 1)
        k = self.p.kiriman[0]
        self.assertEqual((k["nama"], self.hp.minta("baca", id=k["id"], off=0, n=9)[1]), ("a b.txt", b"abc"))
        self.minta(port, "POST", "/api/hapus", json.dumps({"id": k["id"]}), {"X-Kunci": t})
        self.assertEqual(os.listdir(self.p.sementara), [])


    def test_wifi(self):
        port, h = self.pc.server_port, {"X-Kunci": self.pc.token}
        self.p.jaringan = [{"ip": "10.9.8.7", "jenis": "kabel", "label": "Kabel LAN"},
                           {"ip": "10.9.8.8", "jenis": "wifi", "label": "Wi-Fi Rumah", "ssid": "Rumah"}]
        minta = lambda ip: json.loads(self.minta(port, "POST", "/api/wifi", json.dumps({"ip": ip}), h)[1])  # noqa: E731
        with mock.patch.object(windows, "wifi_tersimpan", return_value="rahasia-sekali"):
            self.assertFalse(minta("10.9.8.7")["ok"])
            self.assertIn("<svg", minta("10.9.8.8")["svg"])
        with mock.patch.object(windows, "wifi_tersimpan", return_value=None):
            self.assertFalse(minta("10.9.8.8")["ok"])

    def test_ganti_bahasa(self):
        port, h, pesan = self.pc.server_port, {"X-Kunci": self.pc.token}, []
        self.pc.pesan_desktop = pesan.append
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, HANCAP_DATA=d):
            for kode, ok in (("fr", True), ("xx", False), (None, False), ([], False)):
                r = json.loads(self.minta(port, "POST", "/api/bahasa", json.dumps({"kode": kode}), h)[1])
                self.assertEqual(r["ok"], ok, kode)
            self.assertEqual((bahasa.muat(d), pesan), ("fr", ["BAHASA fr"]))
        self.assertIn(b'BAHASA_AWAL = "fr"', self.minta(port, "GET", "/kamus.js")[1])
        self.assertIn(b"BAHASA_AWAL = null", self.minta(self.s.server_port, "GET", "/kamus.js")[1])
        self.assertEqual(self.minta(port, "POST", "/api/bahasa", '{"kode": "id"}')[0], 403)

    def test_pesan_desktop(self):
        """Tray: HP baru memunculkan jendela; tombol Keluar hanya berlaku di aplikasi desktop."""
        port, h, pesan = self.pc.server_port, {"X-Kunci": self.pc.token}, []
        self.assertEqual(self.minta(port, "POST", "/api/keluar", "{}", h)[0], 404)
        self.pc.pesan_desktop = pesan.append
        self.minta(port, "POST", "/api/keluar", "{}", h)
        self.assertEqual(pesan, ["KELUAR"])
        threading.Thread(target=server.pantau_calon, args=(self.p, pesan.append), daemon=True).start()
        self.sambung()
        HP(self.p).minta("halo")
        for _ in range(50):
            if len(pesan) > 1:
                break
            time.sleep(0.02)
        self.assertEqual(pesan, ["KELUAR", "MUNCUL"])


class UjiBerita(Dasar):
    def test_kabar_kiriman_masuk(self):
        self.sambung()
        self.hp.minta("nama", nama="HP Uji")
        pesan = []
        threading.Thread(target=server.pantau_masuk, args=(self.p, pesan.append, 0.3), daemon=True).start()
        self.hp.minta("teks", teks="rahasia besar")
        self.tunggu(lambda: len(pesan) == 1)
        self.assertNotIn("rahasia", pesan[0])
        for nama in ("a.txt", "b.txt"):
            self.kirim_dari_hp(nama)
        self.tunggu(lambda: len(pesan) == 2)
        self.kirim_dari_hp("c.txt")
        self.tunggu(lambda: len(pesan) == 3)
        time.sleep(0.5)
        judul = [json.loads(p[7:]) for p in pesan]
        self.assertEqual([j["judul"] for j in judul], ["Teks dari HP Uji", "2 file dari HP Uji", "File dari HP Uji"])
        self.assertEqual(judul[2]["isi"], "c.txt")

    def tunggu(self, syarat):
        for _ in range(100):
            if syarat():
                return
            time.sleep(0.03)
        self.fail("tidak terjadi")

    def kirim_dari_hp(self, nama):
        id_ = self.hp.minta("mulai", nama=nama, ukuran=3)[0]["id"]
        self.hp.minta("tulis", b"abc", id=id_, off=0)
        self.assertTrue(self.hp.minta("tutup", id=id_)[0]["ok"])


class UjiBahasa(unittest.TestCase):
    def test_kamus_lengkap(self):
        """Setiap kalimat ada di setiap bahasa, tanpa sisa, dengan isian {..} dan tag yang sama."""
        tanda = lambda t: sorted(re.findall(r"\{\w+\}|</?\w+>", t))  # noqa: E731
        for nama, kunci, kamus in (("web", kunci_bahasa.web(), bahasa.KAMUS),
                                   ("pembuka", kunci_bahasa.pembuka(), kunci_bahasa.kamus_pembuka())):
            self.assertEqual(set(kamus), set(bahasa.KODE) - {"id"})
            for kode, isi in kamus.items():
                self.assertEqual((kunci - set(isi), set(isi) - kunci), (set(), set()), (nama, kode))
                for k, v in isi.items():
                    self.assertEqual(tanda(k), tanda(v), (kode, k))
                    self.assertTrue(v.strip(), (kode, k))

    def test_pilih(self):
        for daftar, hasil in ((["fr-CA"], "fr"), (["jv-ID", "id-ID"], "id"), (["in"], "id"), (["zh-CN"], "zh"), (["zh"], "zh"),
                              (["zh-Hans-HK"], "zh"), (["zh-TW", "en-US"], "en"), (["zh-Hant"], "en"), (["zh-TW", "fr"], "fr"),
                              (["de-DE"], "en"), ([], "en"), (["ar-EG"], "ar")):
            self.assertEqual(bahasa.pilih(daftar), hasil, daftar)

    def test_simpan_dan_terjemah(self):
        self.assertTrue(bahasa.bahasa_windows())
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(bahasa, "bahasa_windows", return_value=["de-DE"]):
                self.assertEqual(bahasa.muat(d), "en")
                bahasa.simpan(d, "ar")
                self.assertEqual(bahasa.muat(d), "ar")
                bahasa.simpan(d, "xx")
                self.assertEqual(bahasa.muat(d), "en")
        self.assertEqual(bahasa.terjemah("en", "File dari {nama}", nama="{n} A"), "File from {n} A")
        self.assertEqual(bahasa.terjemah("id", "File dari {nama}", nama="A"), "File dari A")


class UjiPembaruan(unittest.TestCase):
    def test_versi_sama_di_semua_berkas(self):
        d = os.path.join(DI, "desktop")
        baca = lambda *p: open(os.path.join(d, *p), encoding="utf-8").read()  # noqa: E731, SIM115
        cargo = re.search(r'^version = "([^"]+)"', baca("src-tauri", "Cargo.toml"), re.M).group(1)
        self.assertEqual({json.loads(baca("src-tauri", "tauri.conf.json"))["version"],
                          json.loads(baca("package.json"))["version"], cargo}, {__version__})

    def test_bandingkan_versi(self):
        for terbaru, ada in (("99.0.0", True), (__version__, False), ("0.0.9", False)):
            pembaruan._simpanan.update(t=time.time(), data=(terbaru, "catatan"))
            self.assertEqual(pembaruan.cek()["ada"], ada)


class UjiJaringan(unittest.TestCase):
    def test_sandi_wifi(self):
        x = ('<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1"><authentication>%s</authentication>'
             "<encryption>%s</encryption><protected>%s</protected><keyMaterial>abc</keyMaterial></WLANProfile>")
        for isi, hasil in ((("WPA2PSK", "AES", "false"), "abc"), (("WPA3SAE", "AES", "false"), "abc"), (("open", "none", "false"), ""),
                           (("WPA2PSK", "AES", "true"), None), (("WPA2", "AES", "false"), None)):
            self.assertEqual(windows._sandi_dari_profil(x % isi), hasil)
        self.assertEqual(windows.qr_wifi('a;b"', "x\\y:12345"), 'WIFI:T:WPA;S:a\\;b\\";P:x\\\\y\\:12345;;')

    def test_susun(self):
        b = lambda ip, media, fisik=True, profil="": dict(ip=ip, media=media, fisik=fisik, profil=profil)  # noqa: E731
        h = windows.susun_jaringan([b("127.0.0.1", ""), b("100.117.1.1", "Unspecified", False), b("169.254.1.1", "802.3"),
                                    b("192.168.1.5", "Native 802.11", profil="Rumah"), b("172.20.0.1", "", False),
                                    b("192.168.0.9", "802.3"), b("192.168.137.1", "", False)])
        self.assertEqual([j["label"] for j in h], ["Kabel LAN", "Wi-Fi Rumah", "Hotspot komputer ini"])


if __name__ == "__main__":
    unittest.main()
