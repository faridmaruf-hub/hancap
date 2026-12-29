# Aplikasi desktop Hancap (Tauri): installer EXE, MSI, dan portable

Polanya sama dengan Si Latat, dengan perbedaan berikut.

- Komponen: Python 3.12 dan pustaka kecil (PyNaCl, Segno, Pillow), dipasang `uv` ke `%LOCALAPPDATA%\Hancap\runtime`.
- Server (`jalankan.py --desktop`) mencetak alamat layarnya (127.0.0.1 + token) di baris pertama stdout, dan berhenti saat
  stdin ditutup. Jadi ia ikut mati bersama jendela, juga bila aplikasi berhenti mendadak. Tidak memakai Job Object.
- Aplikasi mendengar di jaringan (port 8720 dst.), jadi Windows Firewall bertanya sekali untuk `python.exe` di folder runtime.
- `disable_drag_drop_handler()` wajib: tanpa itu file yang diseret ke jendela tidak sampai ke halaman.

## Membuat build
Prasyarat: Rust (MSVC), Visual Studio Build Tools (C++), Node.js, `desktop/.cache/uv.exe`.

```powershell
$env:CARGO_TARGET_DIR = "$env:USERPROFILE\.cargo-build\hancap"
$env:CARGO_BUILD_JOBS = "1"   # untuk komputer ber-RAM kecil
cd desktop
npm.cmd run build:lokal       # installer tanpa tanda tangan, untuk uji
```
`siapkan-sumber.mjs` hanya mengemas berkas yang dilacak Git (cukup `git add`).
Hasil: `%USERPROFILE%\.cargo-build\hancap\release\bundle\`.

Versi dinaikkan di empat berkas: `hancap/__init__.py`, `desktop/package.json`, `desktop/src-tauri/Cargo.toml`,
`desktop/src-tauri/tauri.conf.json` (dijaga uji `test_versi_sama_di_semua_berkas`).

## Rilis & pembaruan otomatis
- Aplikasi memeriksa `latest.json` di rilis GitHub `faridmaruf-hub/hancap` saat dibuka, dan lewat ⓘ → **Periksa pembaruan**.
- Kunci rahasia (`%USERPROFILE%\.tauri\hancap.key`) dan kata sandinya hanya dipegang pemilik; tidak pernah masuk repo atau
  percakapan. Kunci publiknya diisi di `tauri.conf.json` (`plugins.updater.pubkey`) **sebelum** rilis pertama. Versi yang
  dibangun sebelum itu tidak bisa memperbarui diri.
- Rilis: naikkan versi, tulis `desktop/catatan-rilis/<versi>.md`, commit & push, jalankan
  `powershell -ExecutionPolicy Bypass -File desktop\scripts\rilis.ps1` (kata sandi kunci diketik di sana), periksa, lalu
  `node scripts/rilis.mjs --terbitkan`.
