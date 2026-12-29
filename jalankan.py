"""Jalankan Hancap. --cetak: tanpa jendela, alamat layarnya dicetak (pengembangan). --desktop: dari aplikasi Tauri."""
import os
import sys

DI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [DI, os.path.join(DI, "pustaka")]

from hancap.server import jalankan  # noqa: E402

if __name__ == "__main__":
    mode = "desktop" if "--desktop" in sys.argv else "cetak" if "--cetak" in sys.argv else "jendela"
    jalankan(mode, next((a[9:] for a in sys.argv if a.startswith("--folder=")), None))
