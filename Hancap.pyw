"""Klik dua kali untuk membuka aplikasi. Saat pertama kali, pustakanya dipasang ke folder 'pustaka'."""
import ctypes
import os
import subprocess
import sys

DI = os.path.dirname(os.path.abspath(__file__))
PUSTAKA = os.path.join(DI, "pustaka")
DIAM = 0x08000000  # tanpa jendela konsol


def pesan(isi):
    ctypes.windll.user32.MessageBoxW(None, isi, "Hancap", 0x40)


# Selalu python.exe di sebelah pythonw.exe ini: aturan firewall Windows berlaku per lokasi program.
python = os.path.join(os.path.dirname(os.path.realpath(sys.executable)), "python.exe")

if not os.path.isdir(os.path.join(PUSTAKA, "nacl")):
    pesan("Aplikasi akan mengunduh komponennya dulu (sekitar 10 MB). Klik OK, lalu tunggu jendelanya muncul.")
    p = subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", "--target", PUSTAKA,
                        "-r", os.path.join(DI, "requirements.txt")], capture_output=True, text=True, creationflags=DIAM)
    if p.returncode:
        pesan("Komponen gagal dipasang. Periksa internet, lalu coba lagi.\n\n" + p.stderr[-600:])
        sys.exit(1)

catatan = open(os.path.join(DI, "terakhir.log"), "w", encoding="utf-8")
subprocess.Popen([python, os.path.join(DI, "jalankan.py")], cwd=DI, stdout=catatan, stderr=catatan, creationflags=DIAM)
