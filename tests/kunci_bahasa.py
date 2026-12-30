"""Mengumpulkan semua kalimat yang harus ada di kamus. `python tests/kunci_bahasa.py` menampilkan yang kurang dan berlebih."""
import ast
import glob
import json
import os
import re
import sys

DI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = r"'((?:[^'\\]|\\.)*)'"


def _isi(*jalur):
    with open(os.path.join(DI, *jalur), encoding="utf-8") as f:
        return f.read()


def dari_html(html):
    kunci = {re.sub(r"\s+", " ", m[2]).strip() for m in re.finditer(r"<(\w+)\b[^>]*\sdata-t(?=[\s>])[^>]*>(.*?)</\1>", html, re.S)}
    for tag in re.findall(r"<[^>]*\sdata-ta=[^>]*>", html):
        for a in re.search(r'data-ta="([^"]+)"', tag)[1].split():
            kunci.add(re.search(r'\s%s="([^"]+)"' % a, tag)[1])
    return kunci


def dari_js(js):
    return set(re.findall(r"(?:\b_|\bnew Pesan)\(" + JS, js)) | set(re.findall(r"dalamBahasa\([^,]+, " + JS, js))


def dari_python(kode):
    """Teks pada Gagal(...), kabar(...), terjemah(bahasa, ...), dan alasan kiriman yang batal."""
    kunci = set()
    for n in ast.walk(ast.parse(kode)):
        if isinstance(n, ast.Call):
            nama = getattr(n.func, "id", getattr(n.func, "attr", ""))
            for a in {"Gagal": n.args[:1], "kabar": n.args[:2], "terjemah": n.args[1:2], "_gugurkan": n.args[1:2]}.get(nama, []):
                if isinstance(a, ast.Constant):
                    kunci.add(a.value)
            kunci |= {k.value.value for k in n.keywords if k.arg == "pesan" and isinstance(k.value, ast.Constant) and k.value.value}
        elif isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and isinstance(n.value.elts[0], ast.Constant) and len(
                n.value.elts) == 2 and isinstance(n.value.elts[1], ast.Dict) and " " in str(n.value.elts[0].value):
            kunci.add(n.value.elts[0].value)               # hasil clipboard(): (teks, isi)
        elif isinstance(n, ast.Dict):
            kunci |= {v.value for k, v in zip(n.keys, n.values) if getattr(k, "value", "") == "galat" and isinstance(v, ast.Constant)}
    return kunci


def web():
    k = set().union(*(dari_html(_isi("hancap", "web", h)) for h in ("pc.html", "hp.html")),
                    *(dari_js(_isi("hancap", "web", j)) for j in ("pc.js", "hp.js", "bahasa.js")),
                    *(dari_python(_isi("hancap", p)) for p in ("inti.py", "server.py", "pembaruan.py")))
    return k | {"Dibatalkan", "Perangkat"}


def pembuka():
    """Layar pembuka aplikasi desktop: HTML, JS, dan pesan dari Rust yang ditandai /*t*/."""
    return dari_html(_isi("desktop", "ui", "index.html")) | dari_js(_isi("desktop", "ui", "setup.js")) | set(
        re.findall(r'/\*t\*/\s*"([^"]+)"', _isi("desktop", "src-tauri", "src", "lib.rs"))) | {
        "{n} B", "{n} KB", "{n} MB", "{n} GB"}


def kamus_pembuka():
    js = _isi("desktop", "ui", "kamus.js")
    return json.loads(js[js.index("{"):].rstrip().rstrip(";"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    semua = web()
    if "--semua" in sys.argv:
        print("\n".join(sorted(semua)))
    for f in glob.glob(os.path.join(DI, "hancap", "web", "bahasa", "*.json")):
        with open(f, encoding="utf-8") as b:
            d = set(json.load(b))
        print(os.path.basename(f), "kurang:", sorted(semua - d), "berlebih:", sorted(d - semua))
