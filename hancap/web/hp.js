'use strict';
// Halaman ini dibuka lewat http biasa, jadi crypto.subtle dan navigator.clipboard tidak tersedia.
// Enkripsi memakai TweetNaCl dengan kunci dari '#...' di kode QR, atau kunci yang dibuat bersama komputer bila
// halaman dibuka lewat alamatnya saja. Protokol: lihat hancap/inti.py.
const $ = id => document.getElementById(id);
const enc = new TextEncoder(), dec = new TextDecoder();
const POTONG_MIN = 64 * 1024, POTONG_MAKS = 1024 * 1024, PARALEL = 3;

function gabung(...a) {
  const h = new Uint8Array(a.reduce((n, x) => n + x.length, 0));
  let i = 0;
  for (const x of a) { h.set(x, i); i += x.length; }
  return h;
}
const turunkan = (awalan, isi, n) => nacl.hash(gabung(enc.encode(awalan), isi)).subarray(0, n);
const tidur = ms => new Promise(r => setTimeout(r, ms));

// --- kunci dipindahkan dari alamat ke localStorage: tidak tertinggal di riwayat browser, tetapi halaman yang
// tertutup bisa dibuka lagi dari riwayat selama aplikasi di komputer masih menyala. Kunci lama tidak berguna sesudahnya.
let kunci = null, teksKunci = '', perangkat = null, dariQR = false;
const simpan = {
  baca(k) { try { return localStorage[k] || ''; } catch (e) { return ''; } },
  tulis(k, v) { try { localStorage[k] = v; } catch (e) { /* mode privat: cukup di memori */ } },
};
pasangBahasa(simpan.baca('bahasa') || pilihBahasa(navigator.languages));
siapkanPemilih($('bahasa'), kode => simpan.tulis('bahasa', kode));
tulis($('judul'), () => _('Menyambungkan…')); tulis($('status'), () => _('Menghubungi komputer'));
(function ambilKunci() {
  teksKunci = location.hash.slice(1);
  dariQR = !!teksKunci;
  if (teksKunci) { simpan.tulis('kunci', teksKunci); history.replaceState(null, '', location.pathname); }
  else teksKunci = simpan.baca('kunci');
  perangkat = simpan.baca('perangkat');
  if (!perangkat) { perangkat = Array.from(nacl.randomBytes(16), b => b.toString(16).padStart(2, '0')).join(''); simpan.tulis('perangkat', perangkat); }
  try {
    const b = Uint8Array.from(atob(teksKunci.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    if (b.length === 32) kunci = b;
  } catch (e) { kunci = null; }
})();
window.addEventListener('hashchange', () => location.reload());

let naik, turun, sid, dasar = location.origin, terputus = false;
function pakaiKunci() { sid = turunkan('sid', kunci, 8); naik = turunkan('naik', kunci, 32); turun = turunkan('turun', kunci, 32); }
if (kunci) pakaiKunci();

class Putus extends Error {}
class Pesan extends Error {
  constructor(kunci, isi) { super(kunci); this.isi = isi; }
  get teks() { return _(this.message, this.isi); }
}

async function minta(kepala, muatan, { batas = 60000, ke = dasar, sinyal } = {}) {
  const nonce = nacl.randomBytes(24);
  const k = enc.encode(JSON.stringify({ ...kepala, perangkat }));
  const pj = new Uint8Array(4); new DataView(pj.buffer).setUint32(0, k.length);
  const badan = gabung(sid, nonce, nacl.secretbox(gabung(pj, k, muatan || new Uint8Array(0)), nonce, naik));
  const c = new AbortController(), t = setTimeout(() => c.abort(), batas);
  const henti = () => c.abort();
  if (sinyal) { if (sinyal.aborted) c.abort(); sinyal.addEventListener('abort', henti); }
  try {
    const r = await fetch(ke + '/api', { method: 'POST', body: badan, headers: { 'Content-Type': 'text/plain' }, signal: c.signal, cache: 'no-store' });
    if (r.status === 403) throw new Putus();
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const isi = nacl.secretbox.open(new Uint8Array(await r.arrayBuffer()), turunkan('balas', nonce, 24), turun);
    if (!isi) throw new Error('balasan tidak sah');
    const n = new DataView(isi.buffer, isi.byteOffset).getUint32(0);
    const h = JSON.parse(dec.decode(isi.subarray(4, 4 + n)));
    if (!h.ok) throw new Pesan(h.galat, h.isi);
    return { ...h, data: isi.subarray(4 + n) };
  } finally {
    clearTimeout(t);
    if (sinyal) sinyal.removeEventListener('abort', henti);
  }
}

// Ulangi saat Wi-Fi tersendat; berhenti bila sesi diputus, ditolak, atau dibatalkan pengguna.
async function gigih(kepala, muatan, sinyal) {
  for (let i = 0; ; i++) {
    try { return await minta(kepala, muatan, { sinyal }); }
    catch (e) {
      if (e instanceof Putus || e instanceof Pesan || (sinyal && sinyal.aborted) || i >= 6) throw e;
      await tidur(Math.min(500 * 2 ** i, 8000));
    }
  }
}

// --- kunci dibuat bersama komputer (lihat docstring hancap/inti.py); hasilnya angka untuk dicocokkan pengguna
const hex = b => Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
const dariHex = t => Uint8Array.from(String(t).match(/../g) || [], x => parseInt(x, 16));
async function langkahPasang(isi) {
  const c = new AbortController(), t = setTimeout(() => c.abort(), 8000);
  try {
    const r = await fetch('/pasang', { method: 'POST', body: JSON.stringify(isi), signal: c.signal, cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const h = await r.json();
    if (!h.ok) throw new Pesan(h.galat, h.isi);
    return h;
  } finally { clearTimeout(t); }
}
async function buatKunci() {
  const milik = nacl.box.keyPair(), na = nacl.randomBytes(32);
  const satu = await langkahPasang({ a: hex(milik.publicKey) }), b = dariHex(satu.b);
  const dua = await langkahPasang({ id: satu.id, na: hex(na) }), nb = dariHex(dua.nb);
  if (b.length !== 32 || nb.length !== 32 || hex(turunkan('ikatan', gabung(milik.publicKey, b, nb), 32)) !== satu.ikatan) throw new Pesan('Pertukaran kunci tidak cocok. Coba lagi.');
  const catatan = gabung(milik.publicKey, b, na, nb);
  kunci = turunkan('kunci', gabung(nacl.box.before(b, milik.secretKey), catatan), 32);
  teksKunci = btoa(String.fromCharCode(...kunci)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  pakaiKunci();
  const angka = turunkan('angka', catatan, 8).reduce((n, x) => (n * 256 + x) % 1000000, 0);
  return String(angka).padStart(6, '0');
}

function kabar(t) {
  $('kabar').textContent = t; $('kabar').hidden = false;
  clearTimeout(kabar.t); kabar.t = setTimeout(() => { $('kabar').hidden = true; }, 3500);
}
function tampilAngka(angka) {
  $('angka').hidden = !angka; $('angka').textContent = angka ? angka.slice(0, 3) + ' ' + angka.slice(3) : '';
  document.body.classList.toggle('menyambung', !!angka);
}
function berakhir(judul, isi, bisaUlang = true) {
  terputus = true; tampilAngka(''); $('ulang').hidden = !bisaUlang;
  document.body.classList.toggle('menyambung', !$('daftar').children.length);      // belum ada isi: pesannya memenuhi halaman
  tulis($('judul'), judul); tulis($('status'), isi);
  $('kirim').hidden = $('kosong').hidden = $('saran').hidden = $('ganti-nama').hidden = true;
}

// Muat ulang tanpa kunci: halaman lalu meminta sambungan baru dengan angka.
$('ulang').onclick = () => { simpan.tulis('kunci', ''); location.reload(); };

function salin(teks) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(teks).then(() => true, () => false);
  const a = document.createElement('textarea');
  a.value = teks; a.readOnly = true; a.className = 'redup';
  a.style.position = 'fixed'; a.style.top = '0'; a.style.opacity = '0';
  document.body.appendChild(a); a.focus({ preventScroll: true }); a.select(); a.setSelectionRange(0, teks.length);
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) { /* tetap false */ }
  a.remove();
  return Promise.resolve(ok);
}

// --- ukuran potongan mengikuti kecepatan: kira-kira satu detik per potongan
let potong = 256 * 1024;
function sesuaikan(byte, ms) {
  potong = Math.round(Math.max(POTONG_MIN, Math.min(POTONG_MAKS, (potong + byte / Math.max(ms, 1) * 1000) / 2)));
}

async function perPotong(ukuran, sinyal, kerja) {
  let off = 0, urut = 0;
  const c = new AbortController(), henti = () => c.abort();
  if (sinyal.aborted) c.abort(); sinyal.addEventListener('abort', henti);
  const pekerja = async () => {
    while (off < ukuran && !c.signal.aborted) {
      const a = off, n = Math.min(potong, ukuran - off), i = urut++; off += n;
      const t = performance.now();
      await kerja(a, n, i, c.signal);
      sesuaikan(n, performance.now() - t);
    }
  };
  try { await Promise.all(Array.from({ length: PARALEL }, pekerja)); }
  catch (e) { c.abort(); throw e; }
  finally { sinyal.removeEventListener('abort', henti); }
  if (sinyal.aborted) throw new Error('batal');
}

// --- tampilan satu kiriman
function el(tag, kelas, teks) { const e = document.createElement(tag); if (kelas) e.className = kelas; if (typeof teks === 'function') tulis(e, teks); else if (teks != null) e.textContent = teks; return e; }
function kartu(k) {
  const li = el('li', 'item'), kepala = el('div', 'kepala');
  kepala.append(el('span', 'nama', k.jenis === 'teks' ? () => _('Teks') : () => isolasi(k.nama)), el('span', 'jam', k.jam));
  const info = el('div', 'redup angka', k.info), bilah = el('div', 'bilah'), aksi = el('div', 'aksi');
  bilah.append(el('i')); bilah.hidden = true;
  li.append(kepala, info, bilah, aksi);
  return { li, info, bilah, aksi };
}
function maju(u, byte, ukuran, mulai) {
  const d = (performance.now() - mulai) / 1000, laju = byte / Math.max(d, .2);
  u.bilah.hidden = false; u.bilah.firstChild.style.width = (ukuran ? byte / ukuran * 100 : 100) + '%';
  u.info.className = 'redup angka';
  tulis(u.info, () => kemajuan(byte, ukuran, d > 1 && laju));
  if (d > 4 && laju < 400e3 && byte < ukuran) tampilSaran();
}
let adaKabel = false;
function tampilSaran() {
  if (!$('saran').hidden) return;
  tulis($('saran'), () => adaKabel
    ? _('Sambungan ini lambat. Komputer juga memakai kabel LAN. Kalau router kabelnya punya Wi-Fi, pindahkan perangkat ini ke Wi-Fi itu, lalu sambungkan lagi.')
    : _('Sambungan ini lambat. Dekatkan perangkat ini ke router, atau matikan VPN-nya.'));
  $('saran').hidden = false;
}
let jalan = 0;
window.addEventListener('beforeunload', e => { if (jalan) e.preventDefault(); });

function tampilTeks(k) {
  const u = kartu({ ...k, info: '' });
  u.info.remove(); u.bilah.remove();
  const isi = el('div', 'teks', k.teks); isi.dir = 'auto'; u.li.insertBefore(isi, u.aksi);
  const b = el('button', 'utama', () => _('Salin'));
  b.onclick = async () => {
    if (await salin(k.teks)) { tulis(b, () => _('Tersalin')); setTimeout(() => { tulis(b, () => _('Salin')); }, 1800); minta({ op: 'beres', id: k.id }).catch(() => {}); }
    else kabar(_('Browser menolak menyalin. Pilih teksnya untuk menyalin manual.'));
  };
  u.aksi.append(b);
  return u.li;
}

function tampilFile(k) {
  const u = kartu({ ...k, info: () => mb(k.ukuran) });
  const b = el('button', 'utama', () => _('Unduh'));
  let url = null, batal = null;
  const simpan = () => { const a = el('a'); a.href = url; a.download = k.nama; document.body.append(a); a.click(); a.remove(); };
  b.onclick = async () => {
    if (url) return simpan();
    if (batal) return batal.abort();
    batal = new AbortController(); tulis(b, () => _('Batal')); b.className = ''; jalan++;
    const bagian = [], mulai = performance.now(); let byte = 0;
    maju(u, 0, k.ukuran, mulai);
    try {
      await perPotong(k.ukuran, batal.signal, async (off, n, i, s) => {
        const r = await gigih({ op: 'baca', id: k.id, off, n }, null, s);
        if (r.data.length !== n) throw new Error('potongan kurang');
        bagian[i] = new Blob([r.data]);       // Blob boleh dipindah browser ke penyimpanan, menghemat memori
        byte += n; maju(u, byte, k.ukuran, mulai);
      });
      url = URL.createObjectURL(new Blob(bagian, { type: 'application/octet-stream' }));
      simpan();
      u.bilah.hidden = true; u.info.className = 'sip'; tulis(u.info, () => rangkai(mb(k.ukuran), _('Diterima, lihat di folder unduhan')));
      tulis(b, () => _('Simpan lagi'));
      gigih({ op: 'beres', id: k.id }).catch(() => {});
    } catch (e) {
      gagal(u, e, batal.signal.aborted, UNDUHAN); tulis(b, () => _('Unduh')); b.className = 'utama';
    }
    batal = null; jalan--;
  };
  u.aksi.append(b);
  u.li.lepas = () => { if (batal) batal.abort(); if (url) URL.revokeObjectURL(url); };
  return u.li;
}
const UNDUHAN = [() => _('Unduhan dibatalkan'), () => _('Unduhan terputus. Periksa Wi-Fi, lalu coba lagi.')];
const PENGIRIMAN = [() => _('Pengiriman dibatalkan'), () => _('Pengiriman terputus. Periksa Wi-Fi, lalu coba lagi.')];
function gagal(u, e, dibatalkan, apa) {
  u.bilah.hidden = true; u.info.className = dibatalkan ? 'redup' : 'bahaya';
  tulis(u.info, dibatalkan ? apa[0] : e instanceof Pesan ? () => e.teks : e instanceof Putus ? () => _('Sambungan ke komputer berakhir') : apa[1]);
}

const tampil = new Map();
function gambar(daftar) {
  const ada = new Set(daftar.map(k => k.id));
  for (const [id, li] of tampil) if (!ada.has(id)) { if (li.lepas) li.lepas(); li.remove(); tampil.delete(id); }
  for (const k of daftar) if (!tampil.has(k.id)) {
    const li = k.jenis === 'teks' ? tampilTeks(k) : tampilFile(k);
    tampil.set(k.id, li); $('daftar').prepend(li);
  }
  $('kosong').hidden = $('daftar').children.length > 0;
}

// --- HP -> komputer
async function kirimTeks(t) {
  try { await minta({ op: 'teks', teks: t }); kabar(_('Teks terkirim ke komputer.')); return true; }
  catch (e) { kabar(e instanceof Pesan ? e.teks : _('Teks belum terkirim. Coba lagi.')); return false; }
}
$('kirim-teks').onclick = async () => {
  const t = $('teks').value;
  if (!t.trim()) { $('teks').focus(); return; }
  $('kirim-teks').disabled = true;
  if (await kirimTeks(t)) $('teks').value = '';
  $('kirim-teks').disabled = false;
};
let antre = Promise.resolve();
function kirimFile(files) {
  for (const f of files) {
    const u = kartu({ jenis: 'file', nama: f.name || 'file', jam: () => _('Ke komputer'), info: () => rangkai(mb(f.size), _('Menunggu giliran')) });
    const batal = new AbortController(), b = el('button', '', () => _('Batal'));
    b.onclick = () => batal.abort(); u.aksi.append(b);
    $('daftar').prepend(u.li); $('kosong').hidden = true;
    antre = antre.then(() => unggah(f, u, b, batal.signal));
  }
}
$('berkas').onchange = () => { kirimFile([...$('berkas').files]); $('berkas').value = ''; };

// --- laptop: seret file ke halaman, atau Ctrl+V
const siapKirim = () => !$('kirim').hidden && !$('dialog-nama').open;
let dalam = 0;
const seret = nyala => { if (!nyala) dalam = 0; document.body.classList.toggle('seret', nyala); };
addEventListener('dragenter', e => { e.preventDefault(); dalam++; if (siapKirim()) seret(true); });
addEventListener('dragleave', () => { if (--dalam <= 0) seret(false); });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => {
  e.preventDefault(); seret(false);
  if (!siapKirim()) return;
  const isi = [...e.dataTransfer.items].filter(i => i.kind === 'file');
  const folder = i => { const m = i.webkitGetAsEntry && i.webkitGetAsEntry(); return !!m && m.isDirectory; };
  const files = isi.filter(i => !folder(i)).map(i => i.getAsFile()).filter(Boolean);
  if (files.length < isi.length) kabar(_('Folder belum bisa dikirim. Jadikan ZIP dulu.'));
  kirimFile(files);
});
addEventListener('paste', e => {
  if (!siapKirim()) return;
  const teks = e.clipboardData.getData('text/plain'), files = [...e.clipboardData.files];
  if (teks.trim()) { if (e.target !== $('teks')) { e.preventDefault(); kirimTeks(teks); } return; }
  if (!files.length) return;
  e.preventDefault();
  const w = new Date(), dua = n => String(n).padStart(2, '0');
  const cap = w.getFullYear() + '-' + dua(w.getMonth() + 1) + '-' + dua(w.getDate()) + ' ' + [w.getHours(), w.getMinutes(), w.getSeconds()].map(dua).join('.');
  kirimFile(files.map(f => f.name === 'image.png' ? new File([f], _('Gambar') + ' ' + cap + '.png', { type: f.type }) : f));   // tangkapan layar
});
async function unggah(f, u, b, sinyal) {
  if (sinyal.aborted) { b.remove(); return gagal(u, null, true, PENGIRIMAN); }
  jalan++; let id = null;
  try {
    id = (await minta({ op: 'mulai', nama: f.name || 'file', ukuran: f.size })).id;
    const mulai = performance.now(); let byte = 0;
    await perPotong(f.size, sinyal, async (off, n, i, s) => {
      const d = new Uint8Array(await f.slice(off, off + n).arrayBuffer());
      await gigih({ op: 'tulis', id, off }, d, s);
      byte += n; maju(u, byte, f.size, mulai);
    });
    await gigih({ op: 'tutup', id });
    u.bilah.hidden = true; u.info.className = 'sip'; tulis(u.info, () => rangkai(mb(f.size), _('Terkirim ke komputer')));
  } catch (e) {
    gagal(u, e, sinyal.aborted, PENGIRIMAN);
    if (id) minta({ op: 'batal', id }).catch(() => {});
  }
  jalan--; b.remove();
}

// --- sambungan
async function ukur(ke, n, batas) {
  const t = performance.now(); await minta({ op: 'ukur', n }, null, { ke, batas });
  return n / (performance.now() - t);
}
async function cariTercepat(alamat) {
  // Kabel dan Wi-Fi komputer bisa sama-sama terjangkau; pakai yang jelas lebih cepat.
  let laju; try { laju = await ukur(dasar, 131072, 8000); } catch (e) { return; }
  for (const a of alamat) {
    const ke = 'http://' + a;
    if (ke === dasar) continue;
    try { await ukur(ke, 1, 1500); const l = await ukur(ke, 131072, 5000); if (l > laju * 1.5) { laju = l; dasar = ke; } } catch (e) { /* tidak terjangkau */ }
  }
}
function tampilNama(nama) { tulis($('ganti-nama'), () => rangkai(_('Perangkat ini: {nama}', { nama }), _('Ganti'))); $('ganti-nama').dataset.nama = nama; $('ganti-nama').hidden = false; }
$('ganti-nama').onclick = () => { $('nama').value = $('ganti-nama').dataset.nama; $('dialog-nama').showModal(); $('nama').select(); };
// Sekali saja, dan hanya bila jaringan tidak tahu nama perangkat ini. Menutupnya berarti memakai nama bawaan.
function mintaNama() {
  if (simpan.baca('nama') || simpan.baca('nama_ditanya') || $('dialog-nama').open) return;
  simpan.tulis('nama_ditanya', '1'); $('ganti-nama').click();
}
$('dialog-nama').onsubmit = async e => {
  const nama = $('nama').value.trim();
  if (!e.submitter || e.submitter.value !== 'simpan' || !nama) return;
  try { tampilNama((await minta({ op: 'nama', nama })).nama); simpan.tulis('nama', nama); }
  catch (e) { kabar(_('Nama belum tersimpan. Coba lagi.')); }
};
function namaBawaan() {
  const ua = navigator.userAgent;
  return /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) ? 'iPad'
    : /Android/.test(ua) ? _('HP Android') : /Windows/.test(ua) ? _('Komputer Windows') : /Macintosh/.test(ua) ? 'Mac'
    : /CrOS/.test(ua) ? 'Chromebook' : /Linux/.test(ua) ? _('Komputer Linux') : _('Perangkat lain');
}
// Permintaan sambungan memunculkan jendela di komputer, jadi tab di latar belakang menunggu sampai dilihat.
const terlihat = () => document.visibilityState === 'visible' ? Promise.resolve() : new Promise(r => {
  document.addEventListener('visibilitychange', function f() { if (document.visibilityState === 'visible') { document.removeEventListener('visibilitychange', f); r(); } });
});
async function mulai() {
  const milik = simpan.baca('nama'), nama = milik || namaBawaan();
  let sejak = 0, tersambung = false, pernah = false, gagalBeruntun = 0, angka = '', ditanya = false;
  while (!terputus) {
    try {
      if (!kunci) { await terlihat(); angka = await buatKunci(); }
      if (!tersambung) {
        const h = await minta({ op: 'halo', nama, nama_sendiri: !!milik }, null, { batas: 8000 });
        gagalBeruntun = 0;
        tampilNama(h.nama);
        if (h.menunggu_izin) {
          const isi = { nama: h.komputer, tombol: dalamBahasa(h.bahasa, 'Izinkan') };      // tombolnya memakai bahasa komputer
          tulis($('judul'), () => angka ? _('Sambungkan ke {nama}', isi) : isolasi(h.komputer)); tampilAngka(angka);
          tulis($('status'), () => angka ? _('Angka yang sama tampil di Hancap di {nama}. Bila cocok, klik “{tombol}” di sana.', isi) : _('Menunggu izin. Klik “{tombol}” di komputer.', isi));
          await tidur(1500); continue;
        }
        if (angka) { simpan.tulis('kunci', teksKunci); angka = ''; tampilAngka(''); }
        tersambung = pernah = true; adaKabel = h.ada_kabel;
        tulis($('judul'), () => isolasi(h.komputer)); tulis($('status'), () => _('Tersambung dan terenkripsi')); $('kirim').hidden = false;
        tulis($('petunjuk'), () => _('Seret file untuk {nama}', { nama: h.komputer }));
        tulis($('teks'), () => _('Tulis atau tempel teks untuk {nama}', { nama: h.komputer }), 'placeholder');
        if (!sejak) cariTercepat(h.alamat);
      }
      const r = await minta({ op: 'tunggu', sejak }, null, { batas: 35000 });
      sejak = r.versi; gagalBeruntun = 0; gambar(r.kiriman);
      if (r.nama !== $('ganti-nama').dataset.nama) tampilNama(r.nama);
      if (r.tanya_nama && !ditanya) { ditanya = true; mintaNama(); }
    } catch (e) {
      if (e instanceof Putus && angka) return berakhir(() => _('Belum diizinkan'), () => _('Permintaan ini ditolak di komputer atau sudah kedaluwarsa.'));
      if (e instanceof Putus && simpan.baca('kunci') && simpan.baca('kunci') !== teksKunci) return berakhir(() => _('Halaman ini sudah digantikan'), () => _('Hancap terbuka di tab lain. Tab ini boleh ditutup.'), false);
      // Kunci tersimpan dari sesi Hancap sebelumnya: alamatnya dibuka lagi, jadi langsung minta sambungan baru.
      if (e instanceof Putus && !dariQR && !pernah) { kunci = null; simpan.tulis('kunci', ''); continue; }
      if (e instanceof Putus) return berakhir(() => _('Sambungan berakhir'), () => _('Pindai kode QR baru di komputer, atau minta sambungan lagi dari sini.'));
      if (e instanceof Pesan) return berakhir(() => _('Tidak bisa tersambung'), () => e.teks);
      tersambung = false; dasar = location.origin;
      if (++gagalBeruntun > 1) tulis($('status'), () => _('Komputer tidak terjangkau. Mencoba lagi…'));
      await tidur(Math.min(500 * gagalBeruntun, 4000));
    }
  }
}
mulai();
