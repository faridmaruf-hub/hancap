# Hancap

Kirim file, teks, dan clipboard antara komputer Windows dan HP, dua arah, lewat jaringan lokal.
HP cukup memindai kode QR. Tidak perlu akun, dan tidak perlu memasang aplikasi di HP.

*Hancap* berarti "cepat" dalam bahasa Banjar.

![Jendela Hancap di komputer dan halamannya di HP](docs/hancap.png)

## Memasang (Windows)
1. Unduh **Hancap_&lt;versi&gt;_x64-setup.exe** dari [rilis terbaru](https://github.com/faridmaruf-hub/hancap/releases/latest), lalu jalankan. Tidak perlu hak admin.
2. Saat pertama dibuka, klik **Pasang sekarang**. Hancap mengunduh komponennya sendiri (sekitar 40 MB).
3. Bila Windows bertanya soal firewall untuk Python, klik **Allow** (Izinkan). Tanpa izin ini HP tidak bisa tersambung.

## Memakai
1. Sambungkan HP ke Wi-Fi yang sama dengan komputer. Bila komputer memakai Wi-Fi,
   tombol **Masukkan HP ke Wi-Fi ini** menampilkan QR untuk masuk ke jaringannya.
2. Pindai kode QR di jendela Hancap dengan kamera HP.
3. Seret file ke jendela, atau klik **Kirim clipboard** (Ctrl+V), lalu ketuk **Unduh** atau **Salin** di HP.
4. Dari HP ke komputer: pakai kotak di bagian bawah halaman HP. File masuk ke `Downloads\Hancap`,
   dan Windows menampilkan notifikasi bila jendela Hancap sedang tidak dipakai (tidak berlaku untuk versi portable).

Halaman di HP tertutup? Pindai lagi kode QR yang tampil di jendela Hancap. Kiriman sebelumnya tetap ada.

## Keamanan
- Isi kiriman dienkripsi (NaCl secretbox) dengan kunci acak yang hanya ada di kode QR. Orang yang menyadap Wi-Fi tidak
  bisa membacanya.
- Satu kode QR berlaku untuk satu HP. HP kedua dan seterusnya harus diizinkan di komputer.
- Menutup jendela tidak menghentikan Hancap: ikonnya tetap ada di dekat jam. **Keluar** memutus semua HP dan menghapus
  riwayat kiriman.
- **Batasnya:** halaman di HP dimuat lewat HTTP biasa, karena browser HP menampilkan peringatan untuk sertifikat buatan
  sendiri. Penyerang yang mampu *mengubah* lalu lintas jaringan (bukan sekadar menyadap) bisa mengganti halaman itu.
  Untuk rahasia penting, pakai jaringan yang Anda percaya.

## Menjalankan dari kode
```bash
pip install -r requirements.txt
python jalankan.py
python -m unittest discover tests
```
Membuat installer: lihat `docs/APLIKASI-DESKTOP.md`.

Dibuat oleh [Farid Ma'ruf](https://faridmaruf.com). Lisensi MIT. Memakai [TweetNaCl.js](https://github.com/dchest/tweetnacl-js)
(domain publik).
