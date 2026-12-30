# Hancap

Kirim file, teks, dan clipboard antara komputer Windows dan HP atau laptop lain, dua arah, lewat jaringan lokal.
HP cukup memindai kode QR, laptop cukup membuka alamatnya di browser. Tidak perlu akun, dan tidak perlu memasang
aplikasi di perangkat lain.

*Hancap* berarti "cepat" dalam bahasa Banjar.

![Jendela Hancap di komputer dan halamannya di HP](docs/hancap.png)

## Memasang (Windows)
1. Unduh **Hancap_&lt;versi&gt;_x64-setup.exe** dari [rilis terbaru](https://github.com/faridmaruf-hub/hancap/releases/latest), lalu jalankan. Tidak perlu hak admin.
2. Saat pertama dibuka, klik **Pasang sekarang**. Hancap mengunduh komponennya sendiri (sekitar 40 MB).
3. Bila Windows bertanya soal firewall untuk Python, klik **Allow** (Izinkan). Tanpa izin ini perangkat lain tidak bisa tersambung.

## Memakai
1. Sambungkan HP ke Wi-Fi yang sama dengan komputer. Bila komputer memakai Wi-Fi,
   tombol **Masukkan HP ke Wi-Fi ini** menampilkan QR untuk masuk ke jaringannya.
2. Pindai kode QR di jendela Hancap dengan kamera HP.
3. Seret file ke jendela, atau klik **Kirim clipboard** (Ctrl+V), lalu ketuk **Unduh** atau **Salin** di HP.
   Bila ada lebih dari satu perangkat, pilih dulu tujuannya, atau **Semua**.
4. Dari HP ke komputer: pakai kotak di bagian bawah halaman HP. File masuk ke `Downloads\Hancap`,
   dan Windows menampilkan notifikasi bila jendela Hancap sedang tidak dipakai (tidak berlaku untuk versi portable).

### Menyambungkan laptop atau komputer lain
1. Di browser laptop, buka alamat yang tampil di bawah kode QR, misalnya `192.168.1.10:8720`.
2. Laptop dan jendela Hancap menampilkan angka 6 digit. Bila sama, klik **Izinkan** di jendela Hancap.
3. Dari laptop, seret file ke halamannya, tekan Ctrl+V, atau tulis teks.

Nama perangkat diambil dari router. Bila router tidak mengetahuinya, halaman di perangkat meminta Anda mengisinya sekali;
nama itu diingat browser untuk komputer tersebut, dan bisa diganti lewat **Ganti**.

Halaman di HP tertutup? Pindai lagi kode QR yang tampil di jendela Hancap. Kiriman sebelumnya tetap ada.

### Bahasa
Tersedia dalam Bahasa Indonesia, English, Français, العربية, dan 简体中文. Hancap mengikuti bahasa Windows, dan halaman di
perangkat lain mengikuti bahasa browsernya; bila tidak tersedia, yang dipakai bahasa Inggris. Ganti lewat ikon bola dunia.

## Keamanan
- Isi kiriman dienkripsi (NaCl secretbox) dengan kunci acak dari kode QR, atau kunci yang dibuat bersama oleh kedua komputer
  (X25519) bila memakai alamat. Orang yang menyadap Wi-Fi tidak bisa membacanya.
- Satu kode QR berlaku untuk satu HP. HP kedua dan seterusnya harus diizinkan di komputer.
- Perangkat yang memakai alamat selalu harus diizinkan. Angka 6 digit memastikan yang diizinkan adalah perangkat itu.
- Menutup jendela tidak menghentikan Hancap: ikonnya tetap ada di dekat jam. **Keluar** memutus semua perangkat dan menghapus
  riwayat kiriman.
- **Batasnya:** halaman di perangkat dimuat lewat HTTP biasa, karena browser menampilkan peringatan untuk sertifikat buatan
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
