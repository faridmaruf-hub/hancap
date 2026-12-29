# Bangun rilis bertanda tangan. Kata sandi kunci diketik di sini dan hanya hidup di jendela ini.
#   powershell -ExecutionPolicy Bypass -File desktop\scripts\rilis.ps1 [folder desktop lain ...]
# Kunci dibuat dulu bila belum ada, dan kunci publiknya diisikan ke tauri.conf.json.
param([string[]]$Folder = @((Split-Path $PSScriptRoot -Parent)))
$ErrorActionPreference = 'Stop'
$Folder = $Folder -split ','          # -File meneruskan daftar sebagai satu teks
$kunci = "$env:USERPROFILE\.tauri\hancap.key"
if (-not (Test-Path $kunci)) {
  Write-Host "`nKunci tanda tangan belum ada. Buat kata sandi baru (diketik dua kali) dan simpan baik-baik." -ForegroundColor Yellow
  Push-Location $Folder[0]
  npx.cmd tauri signer generate -w $kunci
  Pop-Location
  if (-not (Test-Path $kunci)) { throw 'Kunci tidak jadi dibuat.' }
}
$publik = (Get-Content "$kunci.pub" -Raw).Trim()
$rahasia = Read-Host "`nKata sandi kunci Hancap" -AsSecureString
$env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = [Net.NetworkCredential]::new('', $rahasia).Password
try {
  foreach ($f in $Folder) {
    $conf = Join-Path $f 'src-tauri\tauri.conf.json'
    $isi = [IO.File]::ReadAllText($conf)
    [IO.File]::WriteAllText($conf, ($isi -replace '"pubkey": "[^"]*"', "`"pubkey`": `"$publik`""))
    Push-Location $f
    # Uji kata sandi dulu, supaya salah ketik ketahuan sekarang dan bukan setelah build yang lama.
    Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY -ErrorAction SilentlyContinue   # bentrok dengan -f
    $uji = New-TemporaryFile
    npx.cmd tauri signer sign -f $kunci $uji.FullName | Out-Null
    $kode = $LASTEXITCODE
    Remove-Item $uji.FullName, "$($uji.FullName).sig" -ErrorAction SilentlyContinue
    if ($kode) { Pop-Location; throw 'Kata sandi kunci salah. Jalankan lagi perintah ini.' }
    $env:TAURI_SIGNING_PRIVATE_KEY = $kunci
    node scripts\rilis.mjs
    $kode = $LASTEXITCODE
    Pop-Location
    if ($kode) { throw "Build gagal di $f" }
  }
  Write-Host "`nSELESAI. Belum ada yang diunggah." -ForegroundColor Green
} finally {
  Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY, Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue
}
