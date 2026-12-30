# CLAUDE.md: Hancap

Aplikasi Windows untuk mengirim file, teks, dan clipboard antara komputer dan HP atau laptop lain lewat jaringan lokal. Perangkat lain cukup memakai browser.
Mulai dari `context/00-status-terkini.md`; keputusan di `context/90-keputusan-dan-pertanyaan.md` (catatan lokal, tidak ikut repo). Installer dan rilis:
`docs/APLIKASI-DESKTOP.md`.

## Tujuan
- Produk umum milik Farid, dirilis di GitHub (`faridmaruf-hub/hancap`, publik) dan masuk portofolio.
  **Jangan mengikat rancangan ke satu instansi, komputer, atau jaringan.**
- Dokumen dan komentar kode: Indonesia. UI: Indonesia, Inggris, Prancis, Arab, Mandarin sederhana (lihat Bahasa).

## Menjalankan
- `python jalankan.py` (jendela Edge) atau `Hancap.pyw`. Pengembangan: `python jalankan.py --cetak [--folder=...]` mencetak alamat layar.
- Uji: `python -m unittest discover tests`
- Aplikasi terpasang memakai `jalankan.py --desktop` di dalam pembungkus Tauri (`desktop/`).

## Struktur
- `hancap/inti.py`: enkripsi, sesi, kiriman, protokol (dijelaskan di docstring). Tanpa HTTP.
- `hancap/server.py`: LayananHP (0.0.0.0, port 8720 dst.) dan LayananPC (127.0.0.1, port acak + token).
- `hancap/windows.py`: daftar jaringan, nama HP dari jaringan, QR Wi-Fi, clipboard, instance tunggal.
- `hancap/pembaruan.py`: cek `latest.json` di rilis GitHub.
- `hancap/web/`: `hp.*` (layar HP), `pc.*` (layar komputer), `gaya.css`, huruf judul, TweetNaCl 1.0.3.

- `desktop/src-tauri/src/lib.rs`: pembungkus Tauri (jendela, tray, notifikasi, pembaruan). Server memberi perintah lewat stdout:
  `MUNCUL`, `KELUAR`, `BERITA {json}`, `BAHASA kode`.

## Bahasa
- Kuncinya kalimat Indonesia itu sendiri: `_('Pilih file')` di JS, `data-t`/`data-ta` di HTML, `Gagal("...")` di Python (server
  mengirim kunci + isian, layar yang menerjemahkan). Terjemahan di `hancap/web/bahasa/*.json`; layar pembuka di `desktop/ui/kamus.js`,
  dengan kalimat Rust bertanda `/*t*/`. Mengubah kalimat Indonesia berarti mengubah kuncinya di empat kamus.
- `python tests/kunci_bahasa.py` menampilkan yang kurang; uji otomatis gagal bila ada yang kurang, berlebih, atau isiannya beda.
- `desktop/ui/bahasa.js` adalah salinan dari `hancap/web/` (dibuat `siapkan-sumber.mjs`). Aturan memilih bahasa ada di tiga
  tempat dan harus sama: `bahasa.py`, `bahasa.js`, `lib.rs`.
- Teks yang bisa berubah saat bahasa diganti ditulis lewat `tulis(el, () => _(...))`. CSS memakai `inline-start/end`, bukan kiri/kanan.
- Hindari kalimat yang bergantung pada jamak: "File dikirim: {n}."

## Merilis
1. Naikkan versi di `hancap/__init__.py`, `desktop/package.json` (+lock), `Cargo.toml` (+lock), `tauri.conf.json` (dijaga uji
   otomatis), dan tulis `desktop/catatan-rilis/<versi>.md`.
2. Pemilik menjalankan `desktop/scripts/rilis.ps1` dan mengetik kata sandi kunci. **Jangan pernah meminta, membaca, atau menyimpan
   kunci maupun kata sandinya.** Tanpa kunci yang sama, aplikasi yang sudah terpasang tidak bisa diperbarui.
3. Setelah pemilik menyetujui: dorong `main` dan tag, lalu `node scripts/rilis.mjs --terbitkan` dari `desktop/`.
- Repo ini publik: tidak ada nama jaringan, komputer, instansi, atau data pribadi di kode, dokumen, maupun gambar.

## Jebakan yang pernah terjadi
- Kiriman `ke_hp` tidak punya `status` sendiri; statusnya per perangkat di `k["tujuan"]`. Cek `arah` dulu sebelum membaca `k["status"]`.
- `jalankan.py --cetak` terbuka ke jaringan: perangkat sungguhan yang masih membuka alamatnya bisa ikut meminta sambungan.
- Fokus jendela: jangan pakai `is_focused()` Tauri (false saat WebView memegang fokus); bandingkan dengan `GetForegroundWindow`.
- Menguji aplikasi desktop dari Claude Code: jalankan lewat panel Terminal. Proses yang dimulai langsung dari sesi memakai AppData
  bayangan sehingga `uv` gagal.
- Kiriman mencatat pengirimnya sebagai `Sesi.id`, sedangkan `Pusat.sesi` berkunci `sid`.

## Identitas visual (jawaban Farid 2026-12-29)
- Gesit dan berani; kuning `#ffd21f` dan hitam kehijauan `#10211b`; huruf judul tebal miring (Barlow Black Italic, OFL).
- Unsur Banjar **tidak** ditampilkan secara visual.
- Semua sudut miring 10 derajat, sama dengan miringnya huruf judul: badan tombol, bilah kemajuan, bidang kuning di panel utama.
- Tanda: huruf H dari dua setengah panah berlawanan arah (kirim dua arah).

## Aturan keamanan (jangan dilonggarkan tanpa keputusan Farid)
- Kunci hanya berasal dari dua jalur: `#...` kode QR, atau pertukaran kunci lewat alamat (`POST /pasang`, disetujui Farid
  2026-12-30). Jalur alamat **selalu** perlu izin di komputer dengan angka 6 digit yang dicocokkan, termasuk perangkat pertama.
- Tujuan kiriman tidak pernah melebar sendiri menjadi semua; API layar komputer menolak kiriman tanpa tujuan.
- Satu QR untuk satu HP. QR selalu tampil, jadi HP kedua dan seterusnya harus diizinkan
  di komputer. HP yang sama boleh memindai lagi tanpa izin dan mewarisi daftar kirimannya.
- Semua isi dienkripsi; nonce permintaan tidak boleh berulang; nonce balasan diturunkan dari permintaan.
- Clipboard hanya terkirim bila pengguna menekan tombol atau Ctrl+V di jendela aplikasi.
- Nama file dari HP selalu lewat `nama_aman`; file diterima ke `Downloads\Hancap`.
- LayananPC tidak pernah dibuka ke jaringan.
- QR Wi-Fi memuat kata sandi: hanya tampil bila diminta, hilang sendiri setelah 2 menit, tidak disimpan. Tombolnya hanya ada
  bila Windows menyimpan kata sandinya (komputer memakai Wi-Fi).
- Aplikasi desktop tetap aktif di tray setelah jendela ditutup; **Keluar** (menu tray atau tombol di jendela) menghentikannya.
- Notifikasi Windows untuk kiriman dari HP: `pantau_masuk` (server.py) mengirim `BERITA {json}` ke Tauri. Isi teks tidak pernah ditampilkan.
- Batas yang diketahui: halaman HP dimuat lewat HTTP, jadi penyerang yang bisa mengubah lalu lintas di tengah jalan
  bisa mengganti halamannya. Penyadap pasif tidak bisa membaca isi. HTTPS dengan sertifikat buatan sendiri ditolak
  karena memunculkan peringatan di HP.
