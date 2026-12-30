'use strict';
// Bahasa untuk layar komputer dan halaman perangkat. Kunci terjemahan = kalimat Indonesianya; KAMUS dan BAHASA_AWAL
// datang dari /kamus.js (hancap/bahasa.py). Teks tetap di HTML ditandai data-t (isi) dan data-ta (nama atribut).
const NAMA_BAHASA = { id: 'Bahasa Indonesia', en: 'English', fr: 'Français', ar: 'العربية', zh: '简体中文' };
const LOKAL = { id: 'id', en: 'en', fr: 'fr', ar: 'ar-u-nu-latn', zh: 'zh-Hans' };   // angka Arab memakai 0-9, sama dengan angka cocok
let bahasa = 'id';

function pilihBahasa(daftar) {
  for (const tag of daftar) {
    const b = String(tag).toLowerCase().split('-');
    if (b[0] === 'zh') { if (b.includes('hans') || !b.some(x => ['hant', 'tw', 'hk', 'mo'].includes(x))) return 'zh'; }
    else if (b[0] === 'in') return 'id';
    else if (Object.hasOwn(NAMA_BAHASA, b[0])) return b[0];
  }
  return 'en';
}
// Di tulisan Arab, nama dan angka diisolasi supaya arah bacanya tidak mengacak kalimat.
const isolasi = x => bahasa === 'ar' ? '\u2068' + x + '\u2069' : String(x);
const dalamBahasa = (kode, kunci) => (KAMUS[kode] || {})[kunci] || kunci;
const _ = (kunci, isi = {}) => dalamBahasa(bahasa, kunci).replace(/\{(\w+)\}/g, (m, k) => k in isi ? isolasi(isi[k]) : m);
const rangkai = (...bagian) => bagian.filter(Boolean).map(isolasi).join(' · ');

// Teks yang ditulis lewat tulis() ditulis ulang saat bahasa diganti, tanpa memuat ulang halaman.
function tulis(e, buat, atribut) {
  (e._tulis = e._tulis || {})[atribut || ''] = buat;
  if (atribut) e.setAttribute(atribut, buat()); else e.textContent = buat();
  return e;
}
function pasangBahasa(kode) {
  bahasa = Object.hasOwn(NAMA_BAHASA, kode) ? kode : 'en';
  document.documentElement.lang = bahasa === 'zh' ? 'zh-Hans' : bahasa;
  document.documentElement.dir = bahasa === 'ar' ? 'rtl' : 'ltr';
  for (const e of document.querySelectorAll('[data-t]')) {
    e._kunci = e._kunci || e.innerHTML.replace(/\s+/g, ' ').trim();
    e.innerHTML = _(e._kunci);                // hanya dari HTML dan kamus sendiri, tidak pernah dari kiriman
  }
  for (const e of document.querySelectorAll('[data-ta]')) for (const a of e.dataset.ta.split(' ')) {
    e._asli = e._asli || {}; e._asli[a] = e._asli[a] || e.getAttribute(a); e.setAttribute(a, _(e._asli[a]));
  }
  for (const e of document.querySelectorAll('*')) for (const a in e._tulis || {}) tulis(e, e._tulis[a], a);
  for (const s of document.querySelectorAll('.bahasa select')) s.value = bahasa;
}
function siapkanPemilih(select, diganti) {
  for (const k in NAMA_BAHASA) { const o = document.createElement('option'); o.value = k; o.lang = k === 'zh' ? 'zh-Hans' : k; o.textContent = NAMA_BAHASA[k]; select.append(o); }
  select.value = bahasa;
  select.onchange = () => { pasangBahasa(select.value); diganti(bahasa); };
}

const bilangan = (n, d = 0) => new Intl.NumberFormat(LOKAL[bahasa], { minimumFractionDigits: d, maximumFractionDigits: d }).format(n);
const ukuran = n => n < 1e3 ? _('{n} B', { n: bilangan(n) }) : n < 1e6 ? _('{n} KB', { n: bilangan(n / 1e3) })
  : n < 1e9 ? _('{n} MB', { n: bilangan(n / 1e6, 1) }) : _('{n} GB', { n: bilangan(n / 1e9, 2) });
const mb = n => bahasa === 'ar' ? '\u2066' + ukuran(n) + '\u2069' : ukuran(n);   // '3,4 MB' tetap dibaca dari kiri
const lama = d => d < 1 ? _('sebentar lagi') : d < 60 ? _('{n} detik lagi', { n: bilangan(Math.ceil(d)) })
  : d < 3600 ? _('{n} menit lagi', { n: bilangan(Math.ceil(d / 60)) }) : _('{n} jam lagi', { n: bilangan(d / 3600, 1) });
const kemajuan = (byte, ukuran, laju) => rangkai(_('{a} dari {b}', { a: mb(byte), b: mb(ukuran) }),
  laju && _('{n}/dtk', { n: mb(Math.round(laju)) }), laju && lama((ukuran - byte) / laju));
