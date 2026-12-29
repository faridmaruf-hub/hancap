'use strict';
const $ = id => document.getElementById(id);
const token = location.hash.slice(1) || sessionStorage.token || '';
if (token) { sessionStorage.token = token; history.replaceState(null, '', '/'); }
const mb = n => n < 1e3 ? n + ' B' : n < 1e6 ? (n / 1e3).toFixed(0) + ' KB' : n < 1e9 ? (n / 1e6).toFixed(1).replace('.', ',') + ' MB' : (n / 1e9).toFixed(2).replace('.', ',') + ' GB';
const lama = d => d < 60 ? Math.max(1, Math.ceil(d)) + ' detik lagi' : d < 3600 ? Math.ceil(d / 60) + ' menit lagi' : (d / 3600).toFixed(1).replace('.', ',') + ' jam lagi';
let k = null, urutan = 0, menyalin = 0, wifi = false;

function kabar(t) {
  $('kabar').textContent = t; $('kabar').hidden = false;
  clearTimeout(kabar.t); kabar.t = setTimeout(() => { $('kabar').hidden = true; }, 4000);
}
async function minta(jalur, isi) {
  const r = await fetch('/api/' + jalur, { method: 'POST', headers: { 'X-Kunci': token }, body: JSON.stringify(isi || {}) });
  const h = await r.json();
  if (!h.ok) throw new Error(h.galat);
  return h;
}
const aksi = (jalur, isi) => minta(jalur, isi).then(h => { if (h.pesan) kabar(h.pesan); return h; }).catch(e => { kabar(e.message); });
function el(tag, kelas, teks) { const e = document.createElement(tag); if (kelas) e.className = kelas; if (teks != null) e.textContent = teks; return e; }

const jaringan = () => k.jaringan[urutan % k.jaringan.length];
const gambarSvg = (img, svg) => { const src = 'data:image/svg+xml;utf8,' + encodeURIComponent(svg); if (img.getAttribute('src') !== src) img.src = src; };
function gambarSisi() {
  const ada = k.hp.length > 0, siap = k.jaringan.length > 0;
  if (!siap) wifi = false;
  $('cari').hidden = siap; $('qr').hidden = !siap || wifi; $('wifi').hidden = !wifi; $('tersambung').hidden = !ada;
  document.body.classList.toggle('ada-hp', ada);
  if (siap) {
    const j = jaringan();
    gambarSvg($('qr-gambar'), k.qr[j.ip] || '');
    $('ajakan').textContent = ada ? 'Halaman di HP tertutup, atau mau menambah HP? Pindai kode ini.' : 'Pindai dengan kamera HP untuk menyambungkan.';
    $('jaringan').textContent = j.jenis === 'wifi' && j.ssid ? 'HP perlu memakai Wi-Fi “' + j.ssid + '”.'
      : j.jenis === 'hotspot' ? 'HP perlu memakai hotspot komputer ini.' : 'HP perlu memakai Wi-Fi dari router yang sama dengan komputer ini.';
    $('langkah-lain').hidden = k.jaringan.length < 2;
  }
  $('calon').replaceChildren(...k.calon.map(c => {
    const d = el('div', 'calon'), b = el('div', 'baris'), ya = el('button', 'utama', 'Izinkan'), tidak = el('button', '', 'Tolak');
    ya.onclick = () => aksi('izin', { id: c.id, boleh: true }); tidak.onclick = () => aksi('izin', { id: c.id, boleh: false });
    b.append(ya, tidak); d.append(el('p', '', c.nama + ' ingin tersambung.'), b); return d;
  }));
  $('hp').replaceChildren(...k.hp.map(h => {
    const d = el('div', 'perangkat'), n = el('span');
    n.append(el('span', 'titik' + (h.aktif ? ' nyala' : '')), h.nama + (h.aktif ? '' : ' (halaman tertutup)'));
    const b = el('button', 'polos', 'Putuskan'); b.onclick = () => aksi('putus', { id: h.id });
    d.append(n, b); return d;
  }));
  for (const id of ['clipboard', 'berkas']) $(id).disabled = !ada;
  $('form').querySelector('button').disabled = !ada;
  $('petunjuk').textContent = !ada ? 'Sambungkan HP dulu dengan kode QR' : menyalin ? 'Menyiapkan file…' : k.hp.length > 1 ? 'Seret file ke sini. Kiriman masuk ke semua HP yang tersambung.' : 'Seret file ke sini';
}

function keterangan(x) {
  if (x.status === 'batal') return ['bahaya', x.pesan || 'Dibatalkan'];
  if (x.arah === 'ke_pc') {
    if (x.jenis === 'teks') return ['redup', 'Dari HP'];
    if (x.status === 'selesai') return ['sip', mb(x.ukuran) + ' · Diterima dari HP'];
  } else {
    if (x.status === 'selesai') return ['sip', x.jenis === 'teks' ? 'Sudah disalin di HP' : mb(x.ukuran) + ' · Sudah diterima HP'];
    if (x.status === 'siap') return ['redup', (x.jenis === 'file' ? mb(x.ukuran) + ' · ' : '') + 'Muncul di HP, menunggu diketuk'];
  }
  return ['redup angka', mb(x.byte) + ' dari ' + mb(x.ukuran) + (x.laju ? ' · ' + mb(Math.round(x.laju)) + '/dtk · ' + lama((x.ukuran - x.byte) / x.laju) : '')];
}
const tampil = new Map();
function gambarDaftar() {
  const ada = new Set(k.kiriman.map(x => x.id));
  for (const [id, u] of tampil) if (!ada.has(id)) { u.li.remove(); tampil.delete(id); }
  for (const x of [...k.kiriman].reverse()) {
    let u = tampil.get(x.id);
    if (!u) {
      const li = el('li', 'item'), kp = el('div', 'kepala'), nama = el('span', 'nama'), info = el('div'), bilah = el('div', 'bilah'), ak = el('div', 'aksi');
      bilah.append(el('i')); kp.append(nama, el('span', 'jam', x.jam)); li.append(kp);
      if (x.jenis === 'teks') li.append(el('div', 'teks', x.teks));
      li.append(info, bilah, ak);
      if (x.jenis === 'teks') {
        const s = el('button', x.arah === 'ke_pc' ? 'utama' : '', 'Salin');
        s.onclick = async () => {
          try { await navigator.clipboard.writeText((await minta('teks-utuh', { id: x.id })).teks); s.textContent = 'Tersalin'; setTimeout(() => { s.textContent = 'Salin'; }, 1800); }
          catch (e) { kabar('Teks belum tersalin. Klik jendela ini, lalu coba lagi.'); }
        };
        ak.append(s);
      }
      const h = el('button', 'polos', 'Hapus dari daftar'); h.onclick = () => aksi('hapus', { id: x.id }); ak.append(h);
      u = { li, nama, info, bilah, h }; tampil.set(x.id, u); $('daftar').prepend(li);
    }
    u.nama.textContent = x.jenis === 'teks' ? (x.arah === 'ke_pc' ? 'Teks dari HP' : 'Teks ke HP') : x.nama;
    const [kelas, t] = keterangan(x); u.info.className = kelas; u.info.textContent = t;
    const jalan = x.status === 'jalan';
    u.bilah.hidden = !jalan; u.bilah.firstChild.style.width = (x.ukuran ? x.byte / x.ukuran * 100 : 0) + '%';
    u.h.textContent = jalan ? 'Batalkan' : 'Hapus dari daftar';
  }
  $('kosong').hidden = k.kiriman.length > 0;
}

async function unggah(files) {
  if (!k || !k.hp.length) return kabar('Belum ada HP yang tersambung.');
  menyalin++; gambarSisi();
  for (const f of files) {
    try {
      const r = await fetch('/api/unggah', { method: 'POST', headers: { 'X-Kunci': token, 'X-Nama': encodeURIComponent(f.name) }, body: f });
      const h = await r.json(); if (!h.ok) throw new Error(h.galat);
    } catch (e) { kabar(f.name + ' tidak bisa dikirim. ' + (e instanceof TypeError ? 'Kalau ini folder, jadikan ZIP dulu.' : e.message)); }
  }
  menyalin--; gambarSisi();
}
$('berkas').onchange = () => { unggah([...$('berkas').files]); $('berkas').value = ''; };
$('clipboard').onclick = () => aksi('clipboard');
$('folder').onclick = () => aksi('folder');

// --- jaringan lain & QR Wi-Fi
$('btn-lain').onclick = () => { urutan++; gambarSisi(); kabar('QR diganti. Pindai lagi dengan HP.'); };
let tutupWifi;
function tampilWifi(h) {
  wifi = true; clearTimeout(tutupWifi);
  $('wifi-siap').hidden = !!h.perlu_isi; $('wifi-isi').hidden = !h.perlu_isi;
  if (h.perlu_isi) { $('wifi-ssid').value = h.ssid || ''; $('wifi-sandi').value = ''; }
  else {
    $('wifi-nama').textContent = h.ssid; $('wifi-ubah').hidden = !h.diisi; gambarSvg($('wifi-gambar'), h.svg);
    tutupWifi = setTimeout(selesaiWifi, 120000);      // jangan biarkan kata sandi Wi-Fi terpajang
  }
  gambarSisi();
  if (h.perlu_isi) $(h.ssid ? 'wifi-sandi' : 'wifi-ssid').focus();
}
function selesaiWifi() { wifi = false; clearTimeout(tutupWifi); $('wifi-gambar').removeAttribute('src'); $('wifi-sandi').value = ''; gambarSisi(); }
$('btn-wifi').onclick = async () => { const h = await aksi('wifi', { ip: jaringan().ip }); if (h) tampilWifi(h); };
$('wifi-ubah').onclick = () => tampilWifi({ perlu_isi: true, ssid: $('wifi-nama').textContent });
$('wifi-lanjut').onclick = $('wifi-batal').onclick = selesaiWifi;
$('wifi-isi').onsubmit = async e => {
  e.preventDefault();
  const h = await aksi('wifi', { ip: jaringan().ip, ssid: $('wifi-ssid').value, sandi: $('wifi-sandi').value });
  if (h) tampilWifi(h);
};

// --- dialog Tentang dan pembaruan (pola Si Latat)
const ambil = jalur => fetch('/api/' + jalur, { headers: { 'X-Kunci': token } }).then(r => r.json());
$('btn-tentang').onclick = () => {
  $('tentang').showModal(); $('tentang').focus();
  if ($('tentang-versi').textContent === '…') ambil('tentang').then(r => { $('tentang-versi').textContent = r.versi; }).catch(() => {});
};
$('tentang-tutup').onclick = () => $('tentang').close();
$('tentang').addEventListener('click', e => { if (e.target === $('tentang')) $('tentang').close(); });
function tampilPembaruan(r) {
  $('pb-titik').hidden = !r.ada;
  $('btn-tentang').title = r.ada ? 'Hancap ' + r.terbaru + ' tersedia' : 'Tentang Hancap';
  $('pb-catatan').hidden = !r.catatan; $('pb-catatan').textContent = r.catatan || '';
  $('btn-perbarui').hidden = !r.ada;
  if (r.galat) { $('pb-status').textContent = r.galat; return; }
  $('pb-status').textContent = r.ada ? 'Versi ' + r.terbaru + ' tersedia (Anda memakai ' + r.sekarang + ').' : 'Hancap sudah versi terbaru (' + r.sekarang + ').';
  const b = $('btn-perbarui');
  if (r.perbarui_url) { b.href = r.perbarui_url; b.textContent = 'Perbarui sekarang'; b.removeAttribute('target'); }
  else { b.href = r.halaman; b.textContent = 'Buka halaman unduhan'; b.target = '_blank'; }
}
const cekPembaruan = paksa => ambil('pembaruan' + (paksa ? '?paksa' : '')).then(tampilPembaruan).catch(() => {});
$('btn-cek-pb').onclick = async () => { $('btn-cek-pb').disabled = true; $('pb-status').textContent = 'Memeriksa…'; await cekPembaruan(true); $('btn-cek-pb').disabled = false; };
$('btn-perbarui').onclick = e => {
  if (sibuk() && !$('btn-perbarui').target) { e.preventDefault(); $('pb-status').textContent = 'Masih ada file yang sedang dikirim. Memperbarui akan menutup Hancap, jadi tunggu dulu sampai selesai.'; }
};
setTimeout(cekPembaruan, 30000); setInterval(cekPembaruan, 6 * 3600 * 1000);

$('form').onsubmit = async e => { e.preventDefault(); if (await aksi('teks', { teks: $('teks').value })) $('teks').value = ''; };
let dalam = 0;
addEventListener('dragenter', e => { e.preventDefault(); dalam++; document.body.classList.add('seret'); });
addEventListener('dragleave', () => { if (--dalam <= 0) { dalam = 0; document.body.classList.remove('seret'); } });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => { e.preventDefault(); dalam = 0; document.body.classList.remove('seret'); if (e.dataTransfer.files.length) unggah([...e.dataTransfer.files]); });
// Ctrl+V di mana saja (kecuali di kotak teks) = kirim clipboard
addEventListener('keydown', e => { if (e.ctrlKey && e.key.toLowerCase() === 'v' && !/^(TEXTAREA|INPUT)$/.test(e.target.tagName)) { e.preventDefault(); aksi('clipboard'); } });
const sibuk = () => menyalin > 0 || (k && k.kiriman.some(x => x.status === 'jalan'));
addEventListener('beforeunload', e => { if (sibuk()) e.preventDefault(); });

(async function pantau() {
  let sejak = 0, gagal = 0;
  for (;;) {
    try {
      const r = await fetch('/api/keadaan?sejak=' + sejak, { headers: { 'X-Kunci': token } });
      if (!r.ok) throw new Error();
      k = await r.json(); sejak = k.versi; gagal = 0; gambarSisi(); gambarDaftar();
    } catch (e) {
      if (++gagal === 3) { $('qr').hidden = $('wifi').hidden = $('tersambung').hidden = true; $('cari').hidden = false; $('cari').textContent = 'Aplikasi sudah berhenti. Tutup jendela ini, lalu buka lagi Hancap.'; }
      await new Promise(s => setTimeout(s, 1000));
    }
  }
})();
