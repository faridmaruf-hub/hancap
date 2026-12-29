; Kait pemasang NSIS Hancap (pola Si Latat). Pemasang hanya menimpa berkas, jadi kode yang dikemas
; dikosongkan dulu: isi folder aplikasi selalu sama dengan installer-nya.
; Tidak tersentuh: runtime\ (Python & pustaka), wifi.dat, log, dan file yang sudah diterima.

!macro NSIS_HOOK_PREINSTALL
  ; Kait ini berjalan SEBELUM pemasang memeriksa apakah Hancap masih terbuka. Periksa dulu
  ; di sini: bila pengguna membatalkan karena aplikasi masih terbuka, jangan sampai kodenya
  ; sudah terhapus.
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  Sleep 1500 ; beri waktu server Python berhenti sendiri setelah aplikasi ditutup
  RMDir /r "$INSTDIR\resources\app"
  RMDir /r "$INSTDIR\resources\bin"
!macroend
