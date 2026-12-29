'use strict';
// Halaman ini dibuka lewat http biasa, jadi crypto.subtle dan navigator.clipboard tidak tersedia.
// Enkripsi memakai TweetNaCl dengan kunci dari '#...' di kode QR. Protokol: lihat kirim/inti.py.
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
const mb = n => n < 1e3 ? n + ' B' : n < 1e6 ? (n / 1e3).toFixed(0) + ' KB' : n < 1e9 ? (n / 1e6).toFixed(1).replace('.', ',') + ' MB' : (n / 1e9).toFixed(2).replace('.', ',') + ' GB';
const lama = d => d < 1 ? 'sebentar lagi' : d < 60 ? Math.ceil(d) + ' detik lagi' : d < 3600 ? Math.ceil(d / 60) + ' menit lagi' : (d / 3600).toFixed(1).replace('.', ',') + ' jam lagi';

// --- kunci dipindahkan dari alamat ke localStorage: tidak tertinggal di riwayat browser, tetapi halaman yang
// tertutup bisa dibuka lagi dari riwayat selama aplikasi di komputer masih menyala. Kunci lama tidak berguna sesudahnya.
let kunci = null, teksKunci = '', perangkat = null;
const simpan = {
  baca(k) { try { return localStorage[k] || ''; } catch (e) { return ''; } },
  tulis(k, v) { try { localStorage[k] = v; } catch (e) { /* mode privat: cukup di memori */ } },
};
(function ambilKunci() {
  teksKunci = location.hash.slice(1);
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
if (kunci) { sid = turunkan('sid', kunci, 8); naik = turunkan('naik', kunci, 32); turun = turunkan('turun', kunci, 32); }

class Putus extends Error {}
class Pesan extends Error {}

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
    if (!h.ok) throw new Pesan(h.galat);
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

function kabar(t) {
  $('kabar').textContent = t; $('kabar').hidden = false;
  clearTimeout(kabar.t); kabar.t = setTimeout(() => { $('kabar').hidden = true; }, 3500);
}
function berakhir(judul, isi) {
  terputus = true;
  $('judul').textContent = judul; $('status').textContent = isi;
  $('kirim').hidden = $('kosong').hidden = $('saran').hidden = $('ganti-nama').hidden = true;
}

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
function el(tag, kelas, teks) { const e = document.createElement(tag); if (kelas) e.className = kelas; if (teks != null) e.textContent = teks; return e; }
function kartu(k) {
  const li = el('li', 'item'), kepala = el('div', 'kepala');
  kepala.append(el('span', 'nama', k.jenis === 'teks' ? 'Teks' : k.nama), el('span', 'jam', k.jam));
  const info = el('div', 'redup angka', k.info), bilah = el('div', 'bilah'), aksi = el('div', 'aksi');
  bilah.append(el('i')); bilah.hidden = true;
  li.append(kepala, info, bilah, aksi);
  return { li, info, bilah, aksi };
}
function maju(u, byte, ukuran, mulai) {
  const d = (performance.now() - mulai) / 1000, laju = byte / Math.max(d, .2);
  u.bilah.hidden = false; u.bilah.firstChild.style.width = (ukuran ? byte / ukuran * 100 : 100) + '%';
  u.info.className = 'redup angka';
  u.info.textContent = mb(byte) + ' dari ' + mb(ukuran) + (d > 1 ? ' · ' + mb(laju) + '/dtk · ' + lama((ukuran - byte) / laju) : '');
  if (d > 4 && laju < 400e3 && byte < ukuran) tampilSaran();
}
let adaKabel = false;
function tampilSaran() {
  if (!$('saran').hidden) return;
  $('saran').textContent = adaKabel
    ? 'Sambungan ini lambat. Komputer juga memakai kabel LAN. Kalau router kabelnya punya Wi-Fi, pindahkan HP ke Wi-Fi itu, lalu pindai lagi QR di komputer.'
    : 'Sambungan ini lambat. Dekatkan HP ke router, atau matikan VPN di HP.';
  $('saran').hidden = false;
}
let jalan = 0;
window.addEventListener('beforeunload', e => { if (jalan) e.preventDefault(); });

function tampilTeks(k) {
  const u = kartu({ ...k, info: '' });
  u.info.remove(); u.bilah.remove();
  u.li.insertBefore(el('div', 'teks', k.teks), u.aksi);
  const b = el('button', 'utama', 'Salin');
  b.onclick = async () => {
    if (await salin(k.teks)) { b.textContent = 'Tersalin'; setTimeout(() => { b.textContent = 'Salin'; }, 1800); minta({ op: 'beres', id: k.id }).catch(() => {}); }
    else kabar('Browser menolak menyalin. Tekan lama teksnya untuk menyalin manual.');
  };
  u.aksi.append(b);
  return u.li;
}

function tampilFile(k) {
  const u = kartu({ ...k, info: mb(k.ukuran) });
  const b = el('button', 'utama', 'Unduh');
  let url = null, batal = null;
  const simpan = () => { const a = el('a'); a.href = url; a.download = k.nama; document.body.append(a); a.click(); a.remove(); };
  b.onclick = async () => {
    if (url) return simpan();
    if (batal) return batal.abort();
    batal = new AbortController(); b.textContent = 'Batal'; b.className = ''; jalan++;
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
      u.bilah.hidden = true; u.info.className = 'sip'; u.info.textContent = mb(k.ukuran) + ' · Diterima, lihat di folder unduhan HP';
      b.textContent = 'Simpan lagi';
      gigih({ op: 'beres', id: k.id }).catch(() => {});
    } catch (e) {
      gagal(u, e, batal.signal.aborted, 'Unduhan'); b.textContent = 'Unduh'; b.className = 'utama';
    }
    batal = null; jalan--;
  };
  u.aksi.append(b);
  u.li.lepas = () => { if (batal) batal.abort(); if (url) URL.revokeObjectURL(url); };
  return u.li;
}
function gagal(u, e, dibatalkan, apa) {
  u.bilah.hidden = true; u.info.className = dibatalkan ? 'redup' : 'bahaya';
  u.info.textContent = dibatalkan ? apa + ' dibatalkan' : e instanceof Pesan ? e.message : e instanceof Putus ? 'Sambungan ke komputer berakhir' : apa + ' terputus. Periksa Wi-Fi, lalu coba lagi.';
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
$('kirim-teks').onclick = async () => {
  const t = $('teks').value;
  if (!t.trim()) { $('teks').focus(); return; }
  $('kirim-teks').disabled = true;
  try { await minta({ op: 'teks', teks: t }); $('teks').value = ''; kabar('Teks terkirim ke komputer.'); }
  catch (e) { kabar(e instanceof Pesan ? e.message : 'Teks belum terkirim. Coba lagi.'); }
  $('kirim-teks').disabled = false;
};
let antre = Promise.resolve();
$('berkas').onchange = () => {
  for (const f of $('berkas').files) {
    const u = kartu({ jenis: 'file', nama: f.name || 'file', jam: 'Ke komputer', info: mb(f.size) + ' · Menunggu giliran' });
    const batal = new AbortController(), b = el('button', '', 'Batal');
    b.onclick = () => batal.abort(); u.aksi.append(b);
    $('daftar').prepend(u.li); $('kosong').hidden = true;
    antre = antre.then(() => unggah(f, u, b, batal.signal));
  }
  $('berkas').value = '';
};
async function unggah(f, u, b, sinyal) {
  if (sinyal.aborted) { b.remove(); return gagal(u, null, true, 'Pengiriman'); }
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
    u.bilah.hidden = true; u.info.className = 'sip'; u.info.textContent = mb(f.size) + ' · Terkirim ke komputer';
  } catch (e) {
    gagal(u, e, sinyal.aborted, 'Pengiriman');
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
function tampilNama(nama) { $('ganti-nama').textContent = 'HP ini: ' + nama + ' · Ganti'; $('ganti-nama').dataset.nama = nama; $('ganti-nama').hidden = false; }
$('ganti-nama').onclick = () => { $('nama').value = $('ganti-nama').dataset.nama; $('dialog-nama').showModal(); $('nama').select(); };
$('dialog-nama').onsubmit = async e => {
  const nama = $('nama').value.trim();
  if (!e.submitter || e.submitter.value !== 'simpan' || !nama) return;
  try { tampilNama((await minta({ op: 'nama', nama })).nama); simpan.tulis('nama', nama); }
  catch (e) { kabar('Nama belum tersimpan. Coba lagi.'); }
};
async function mulai() {
  if (!kunci) return berakhir('Pindai kode QR dulu', 'Buka aplikasi Hancap di komputer, lalu pindai kode QR-nya dengan kamera HP.');
  const ua = navigator.userAgent, milik = simpan.baca('nama'), nama = milik || (/iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) ? 'iPad' : /Android/.test(ua) ? 'HP Android' : 'Perangkat lain');
  let sejak = 0, tersambung = false, gagalBeruntun = 0;
  while (!terputus) {
    try {
      if (!tersambung) {
        const h = await minta({ op: 'halo', nama, nama_sendiri: !!milik }, null, { batas: 8000 });
        gagalBeruntun = 0;
        if (h.menunggu_izin) {
          $('judul').textContent = h.komputer; $('status').textContent = 'Menunggu izin. Klik “Izinkan” di komputer.';
          await tidur(1500); continue;
        }
        tampilNama(h.nama);
        tersambung = true; adaKabel = h.ada_kabel;
        $('judul').textContent = h.komputer; $('status').textContent = 'Tersambung dan terenkripsi'; $('kirim').hidden = false;
        if (!sejak) cariTercepat(h.alamat);
      }
      const r = await minta({ op: 'tunggu', sejak }, null, { batas: 35000 });
      sejak = r.versi; gagalBeruntun = 0; gambar(r.kiriman);
      if (r.nama !== $('ganti-nama').dataset.nama) tampilNama(r.nama);
    } catch (e) {
      if (e instanceof Putus && simpan.baca('kunci') && simpan.baca('kunci') !== teksKunci) return berakhir('Halaman ini sudah digantikan', 'Hancap terbuka di tab lain. Tab ini boleh ditutup.');
      if (e instanceof Putus) return berakhir('Sambungan berakhir', 'Kode QR ini tidak berlaku lagi. Pindai kode baru di komputer.');
      if (e instanceof Pesan) return berakhir('Tidak bisa tersambung', e.message);
      tersambung = false; dasar = location.origin;
      if (++gagalBeruntun > 1) $('status').textContent = 'Komputer tidak terjangkau. Mencoba lagi…';
      await tidur(Math.min(500 * gagalBeruntun, 4000));
    }
  }
}
mulai();
