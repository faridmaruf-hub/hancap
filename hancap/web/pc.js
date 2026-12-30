'use strict';
const $ = id => document.getElementById(id);
const token = location.hash.slice(1) || sessionStorage.token || '';
if (token) { sessionStorage.token = token; history.replaceState(null, '', '/'); }
pasangBahasa(BAHASA_AWAL || pilihBahasa(navigator.languages));
let k = null, urutan = 0, menyalin = 0, wifi = false;
let tujuan, gambarTujuan = '';      // tujuan: Sesi.alat, SEMUA, null = harus dipilih, undefined = belum pernah ada
const SEMUA = 'semua';

function kabar(t) {
  $('kabar').textContent = t; $('kabar').hidden = false;
  clearTimeout(kabar.t); kabar.t = setTimeout(() => { $('kabar').hidden = true; }, 4000);
}
async function minta(jalur, isi) {
  const r = await fetch('/api/' + jalur, { method: 'POST', headers: { 'X-Kunci': token }, body: JSON.stringify(isi || {}) });
  const h = await r.json();
  if (!h.ok) throw new Error(_(h.galat, h.isi));
  return h;
}
const aksi = (jalur, isi) => minta(jalur, isi).then(h => { if (h.pesan) kabar(_(h.pesan, h.isi)); return h; }).catch(e => { kabar(e.message); });
function el(tag, kelas, teks) { const e = document.createElement(tag); if (kelas) e.className = kelas; if (teks != null) e.textContent = teks; return e; }

const jaringan = () => k.jaringan[urutan % k.jaringan.length];
const alamat = () => jaringan().ip + ':' + k.port;
const ke = () => tujuan === SEMUA ? SEMUA : tujuan ? [tujuan] : null;
const sebutTujuan = () => tujuan === SEMUA ? _('semua perangkat') : k.hp.find(h => h.alat === tujuan).nama;
const gambarSvg = (img, svg) => { const src = 'data:image/svg+xml;utf8,' + encodeURIComponent(svg); if (img.getAttribute('src') !== src) img.src = src; };
// Tujuan tidak pernah melebar atau pindah sendiri: perangkat baru tidak mengubahnya, dan bila perangkat tujuan
// diputus, pengguna memilih lagi.
function rawatTujuan() {
  if (!k.hp.length) tujuan = undefined;
  else if (tujuan === undefined) tujuan = k.hp.length === 1 ? k.hp[0].alat : null;
  else if (tujuan === SEMUA) { if (k.hp.length === 1) tujuan = k.hp[0].alat; }
  else if (tujuan && !k.hp.some(h => h.alat === tujuan)) tujuan = null;
}
function gambarPilihan() {
  const pilihan = [...k.hp.map(h => [h.alat, h.nama]), ...(k.hp.length > 1 ? [[SEMUA, _('Semua ({n})', { n: k.hp.length })]] : [])];
  $('tujuan').hidden = k.hp.length < 2 && tujuan !== null;
  const tanda = JSON.stringify([pilihan, tujuan, bahasa]);
  if (tanda === gambarTujuan) return;                 // jangan ganti elemen saat pengguna sedang menyeret atau memilih
  gambarTujuan = tanda;
  const fokus = $('tujuan').contains(document.activeElement);
  $('tujuan').querySelectorAll('label').forEach(l => l.remove());
  for (const [id, nama] of pilihan) {
    const l = el('label', 'tombol'), i = el('input'); i.type = 'radio'; i.name = 'tujuan'; i.checked = id === tujuan;
    i.onchange = () => { tujuan = id; gambarSisi(); };
    l.append(i, el('span', '', nama)); l.dataset.ke = id; $('tujuan').append(l);
    if (fokus && i.checked) i.focus();
  }
}
function gambarSisi() {
  rawatTujuan();
  const ada = k.hp.length > 0, siap = k.jaringan.length > 0;
  if (!siap) wifi = false;
  $('cari').hidden = siap; $('qr').hidden = !siap || wifi; $('wifi').hidden = !wifi; $('tersambung').hidden = !ada;
  document.body.classList.toggle('ada-hp', ada);
  if (siap) {
    const j = jaringan();
    gambarSvg($('qr-gambar'), k.qr[j.ip] || '');
    $('ajakan').textContent = ada ? _('Pindai untuk menambah HP, atau membuka lagi halaman yang tertutup.') : _('Pindai dengan kamera HP untuk menyambungkan.');
    $('jaringan').textContent = j.jenis === 'wifi' && j.ssid ? _('HP perlu memakai Wi-Fi “{nama}”.', { nama: j.ssid })
      : j.jenis === 'hotspot' ? _('HP perlu memakai hotspot komputer ini.') : _('HP perlu memakai Wi-Fi dari router yang sama dengan komputer ini.');
    $('alamat').textContent = alamat();
    $('btn-wifi').hidden = !j.qr_wifi;
    $('langkah-lain').hidden = k.jaringan.length < 2;
  }
  if (k.latar) {
    delete $('kaki').dataset.t;
    $('kaki').textContent = _('Hancap tetap aktif setelah jendela ini ditutup. Ikonnya ada di dekat jam, kadang di balik tanda ^.');
    $('keluar').hidden = false;
  }
  $('calon').replaceChildren(...k.calon.map(c => {
    const d = el('div', 'calon'), b = el('div', 'baris'), ya = el('button', 'utama', _('Izinkan')), tidak = el('button', '', _('Tolak'));
    ya.onclick = () => aksi('izin', { id: c.id, boleh: true }); tidak.onclick = () => aksi('izin', { id: c.id, boleh: false });
    b.append(ya, tidak); d.append(el('p', '', c.angka ? _('{nama} ingin tersambung. Izinkan hanya bila layarnya menampilkan angka ini:', { nama: c.nama }) : _('{nama} ingin tersambung.', { nama: c.nama })));
    if (c.angka) d.append(el('p', 'angka-cocok', c.angka.slice(0, 3) + ' ' + c.angka.slice(3)));
    d.append(b); return d;
  }));
  $('hp').replaceChildren(...k.hp.map(h => {
    const d = el('div', 'perangkat'), n = el('span');
    n.append(el('span', 'titik' + (h.aktif ? ' nyala' : '')), h.aktif ? h.nama : _('{nama} (halaman tertutup)', { nama: h.nama }));
    const b = el('button', 'polos', _('Putuskan')); b.onclick = () => aksi('putus', { id: h.id });
    d.append(n, b); return d;
  }));
  for (const id of ['clipboard', 'berkas']) $(id).disabled = !tujuan;
  $('form').querySelector('button').disabled = !tujuan;
  $('teks').placeholder = tujuan ? _('Tulis teks untuk {nama}', { nama: sebutTujuan() }) : _('Tulis teks');
  gambarPilihan();
  $('petunjuk').textContent = !ada ? _('Sambungkan perangkat dulu') : menyalin ? _('Menyiapkan file…') : tujuan ? _('Seret file untuk {nama}', { nama: sebutTujuan() }) : _('Pilih tujuan kiriman dulu');
}

function keterangan(x) {
  if (x.status === 'batal') return ['bahaya', _(x.pesan || 'Dibatalkan')];
  if (x.arah === 'ke_pc') {
    if (x.jenis === 'teks') return ['redup', _('Dari {nama}', { nama: x.dari })];
    if (x.status === 'selesai') return ['sip', rangkai(mb(x.ukuran), _('Diterima dari {nama}', { nama: x.dari }))];
  } else {
    if (x.status === 'selesai') return ['sip', x.jenis === 'teks' ? _('Sudah disalin') : _('Sudah diterima')];
    if (x.status === 'siap') return ['redup', x.jenis === 'teks' ? _('Menunggu disalin') : _('Menunggu diunduh')];
  }
  return ['redup angka', kemajuan(x.byte, x.ukuran, x.laju)];
}
const persen = x => (x.ukuran ? x.byte / x.ukuran * 100 : 0) + '%';
const berjalan = x => (x.tujuan || [x]).some(t => t.status === 'jalan');
function barisTujuan(x, t) {
  const li = el('li'), [kelas, isi] = keterangan({ ...x, ...t, nama: x.nama });
  li.append(el('span', '', _('Ke {nama}', { nama: t.nama })), el('span', kelas, isi));
  if (t.status === 'jalan') { const b = el('div', 'bilah'), i = el('i'); i.style.width = persen({ ...x, ...t }); b.append(i); li.append(b); }
  return li;
}
const tampil = new Map();
function gambarDaftar() {
  const ada = new Set(k.kiriman.map(x => x.id));
  for (const [id, u] of tampil) if (!ada.has(id)) { u.li.remove(); tampil.delete(id); }
  for (const x of [...k.kiriman].reverse()) {
    let u = tampil.get(x.id);
    if (!u) {
      const li = el('li', 'item'), kp = el('div', 'kepala'), nama = el('span', 'nama'), info = el(x.tujuan ? 'ul' : 'div'), bilah = el('div', 'bilah'), ak = el('div', 'aksi');
      bilah.append(el('i')); kp.append(nama, el('span', 'jam', x.jam)); li.append(kp);
      if (x.jenis === 'teks') { const isi = el('div', 'teks', x.teks); isi.dir = 'auto'; li.append(isi); };
      li.append(info, bilah, ak);
      if (x.jenis === 'teks') {
        const s = el('button', x.arah === 'ke_pc' ? 'utama' : '', _('Salin'));
        s.onclick = async () => {
          try { await navigator.clipboard.writeText((await minta('teks-utuh', { id: x.id })).teks); s.textContent = _('Tersalin'); setTimeout(() => { s.textContent = _('Salin'); }, 1800); }
          catch (e) { kabar(_('Teks belum tersalin. Klik jendela ini, lalu coba lagi.')); }
        };
        ak.append(s);
      }
      const h = el('button', 'polos'); h.onclick = () => aksi('hapus', { id: x.id }); ak.append(h);
      u = { li, nama, info, bilah, h }; tampil.set(x.id, u); $('daftar').prepend(li);
    }
    u.nama.textContent = x.jenis === 'teks' ? _('Teks') : isolasi(x.nama);
    const jalan = berjalan(x);
    if (x.tujuan) {
      u.info.className = 'per'; u.bilah.hidden = true;
      u.info.replaceChildren(...(x.jenis === 'file' ? [el('li', 'redup', mb(x.ukuran))] : []), ...x.tujuan.map(t => barisTujuan(x, t)));
    } else {
      const [kelas, t] = keterangan(x); u.info.className = kelas; u.info.textContent = t;
      u.bilah.hidden = !jalan; u.bilah.firstChild.style.width = persen(x);
    }
    u.h.textContent = jalan ? _('Batalkan') : _('Hapus dari daftar');
  }
  $('kosong').hidden = k.kiriman.length > 0;
}

async function unggah(files, sasaran = ke()) {
  if (!k || !k.hp.length) return kabar(_('Belum ada perangkat yang tersambung.'));
  if (!sasaran) return kabar(_('Pilih tujuan kiriman dulu'));
  menyalin++; gambarSisi();
  for (const f of files) {
    try {
      const r = await fetch('/api/unggah', { method: 'POST', headers: { 'X-Kunci': token, 'X-Nama': encodeURIComponent(f.name), 'X-Ke': JSON.stringify(sasaran) }, body: f });
      const h = await r.json(); if (!h.ok) throw new Error(_(h.galat, h.isi));
    } catch (e) { kabar(_('{nama} tidak bisa dikirim. {sebab}', { nama: f.name, sebab: e instanceof TypeError ? _('Kalau ini folder, jadikan ZIP dulu.') : e.message })); }
  }
  menyalin--; gambarSisi();
}
$('berkas').onchange = () => { unggah([...$('berkas').files]); $('berkas').value = ''; };
const kirimClipboard = () => k && k.hp.length && !ke() ? kabar(_('Pilih tujuan kiriman dulu')) : aksi('clipboard', { ke: ke() });
$('clipboard').onclick = kirimClipboard;
$('folder').onclick = () => aksi('folder');

// --- jaringan lain & QR Wi-Fi
$('btn-lain').onclick = () => { urutan++; gambarSisi(); kabar(_('QR dan alamat diganti. Coba lagi di perangkat.')); };
$('btn-alamat').onclick = () => navigator.clipboard.writeText('http://' + alamat()).then(
  () => kabar(_('Alamat disalin.')), () => kabar(_('Alamat belum tersalin. Klik jendela ini, lalu coba lagi.')));
let tutupWifi;
function selesaiWifi() { wifi = false; clearTimeout(tutupWifi); $('wifi-gambar').removeAttribute('src'); gambarSisi(); }
$('btn-wifi').onclick = async () => {
  const h = await aksi('wifi', { ip: jaringan().ip });
  if (!h) return;
  wifi = true; tulis($('wifi-ajakan'), () => _('Langkah 1. Pindai ini agar HP masuk ke Wi-Fi “{nama}”.', { nama: h.ssid })); gambarSvg($('wifi-gambar'), h.svg); gambarSisi();
  clearTimeout(tutupWifi); tutupWifi = setTimeout(selesaiWifi, 120000);      // jangan biarkan kata sandi Wi-Fi terpajang
};
$('wifi-lanjut').onclick = selesaiWifi;
$('keluar').onclick = () => { if (!sibuk() || confirm(_('Masih ada file yang sedang dikirim. Keluar sekarang akan menghentikannya.'))) aksi('keluar'); };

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
  tulis($('btn-tentang'), () => r.ada ? _('Hancap {versi} tersedia', { versi: r.terbaru }) : _('Tentang Hancap'), 'title');
  $('pb-catatan').hidden = !r.catatan; $('pb-catatan').textContent = r.catatan || '';
  $('btn-perbarui').hidden = !r.ada;
  if (r.galat) { tulis($('pb-status'), () => _(r.galat)); return; }
  tulis($('pb-status'), () => r.ada ? _('Versi {baru} tersedia (Anda memakai {kini}).', { baru: r.terbaru, kini: r.sekarang }) : _('Hancap sudah versi terbaru ({kini}).', { kini: r.sekarang }));
  const b = $('btn-perbarui');
  if (r.perbarui_url) { b.href = r.perbarui_url; tulis(b, () => _('Perbarui sekarang')); b.removeAttribute('target'); }
  else { b.href = r.halaman; tulis(b, () => _('Buka halaman unduhan')); b.target = '_blank'; }
}
const cekPembaruan = paksa => ambil('pembaruan' + (paksa ? '?paksa' : '')).then(tampilPembaruan).catch(() => {});
$('btn-cek-pb').onclick = async () => { $('btn-cek-pb').disabled = true; tulis($('pb-status'), () => _('Memeriksa…')); await cekPembaruan(true); $('btn-cek-pb').disabled = false; };
$('btn-perbarui').onclick = e => {
  if (sibuk() && !$('btn-perbarui').target) { e.preventDefault(); tulis($('pb-status'), () => _('Masih ada file yang sedang dikirim. Memperbarui akan menutup Hancap, jadi tunggu dulu sampai selesai.')); }
};
setTimeout(cekPembaruan, 30000); setInterval(cekPembaruan, 6 * 3600 * 1000);

tulis($('btn-tentang'), () => _('Tentang Hancap'), 'title');
tulis($('pb-status'), () => _('Hancap memeriksa versi baru setiap kali dibuka.'));
siapkanPemilih($('bahasa'), kode => {
  aksi('bahasa', { kode });
  if (!k) return;
  tampil.clear(); $('daftar').replaceChildren(); gambarSisi(); gambarDaftar();
});

$('form').onsubmit = async e => { e.preventDefault(); if (await aksi('teks', { teks: $('teks').value, ke: ke() })) $('teks').value = ''; };
let dalam = 0;
const tandai = l => { for (const x of document.querySelectorAll('.sasaran')) if (x !== l) x.classList.remove('sasaran'); if (l) l.classList.add('sasaran'); };
const labelTujuan = e => e.target.closest && e.target.closest('#tujuan label');
addEventListener('dragenter', e => { e.preventDefault(); dalam++; document.body.classList.add('seret'); });
addEventListener('dragleave', () => { if (--dalam <= 0) { dalam = 0; tandai(null); document.body.classList.remove('seret'); } });
addEventListener('dragover', e => { e.preventDefault(); tandai(labelTujuan(e)); });
addEventListener('drop', e => { e.preventDefault(); dalam = 0; tandai(null); const l = labelTujuan(e); document.body.classList.remove('seret'); if (e.dataTransfer.files.length) unggah([...e.dataTransfer.files], l ? (l.dataset.ke === SEMUA ? SEMUA : [l.dataset.ke]) : ke()); });
// Ctrl+V di mana saja (kecuali di kotak teks) = kirim clipboard
addEventListener('keydown', e => { if (e.ctrlKey && e.key.toLowerCase() === 'v' && !e.target.matches('textarea, input:not([type=radio])')) { e.preventDefault(); kirimClipboard(); } });
const sibuk = () => menyalin > 0 || (k && k.kiriman.some(berjalan));
addEventListener('beforeunload', e => { if (sibuk()) e.preventDefault(); });

(async function pantau() {
  let sejak = 0, gagal = 0;
  for (;;) {
    try {
      const r = await fetch('/api/keadaan?sejak=' + sejak, { headers: { 'X-Kunci': token } });
      if (!r.ok) throw new Error();
      k = await r.json(); sejak = k.versi; gagal = 0; gambarSisi(); gambarDaftar();
    } catch (e) {
      if (++gagal === 3) { $('qr').hidden = $('wifi').hidden = $('tersambung').hidden = true; $('cari').hidden = false; delete $('cari').dataset.t; tulis($('cari'), () => _('Aplikasi sudah berhenti. Tutup jendela ini, lalu buka lagi Hancap.')); }
      await new Promise(s => setTimeout(s, 1000));
    }
  }
})();
