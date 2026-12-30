// Layar pembuka: periksa komponen → (pasang) → nyalakan/sambung server → pindah ke aplikasi.
// Pola sama dengan Si Latat.
const { invoke } = window.__TAURI__.core;
const { listen } = window.__TAURI__.event;
const $ = (id) => document.getElementById(id);
// Galat dari Rust: kalimatnya kunci terjemahan, rincian teknisnya ada setelah ": ".
function galat(e) {
  const s = String(e), i = s.indexOf(": ");
  return i < 0 || KAMUS.en[s] ? _(s) : _(s.slice(0, i)) + ": " + galat(s.slice(i + 2));
}
const q = new URLSearchParams(location.search);
// Dicek sejak awal, bersamaan dengan pemeriksaan komponen (batas waktu 5 dtk di sisi Rust;
// tanpa internet hasilnya null dan aplikasi langsung terbuka).
const cekPembaruan = q.has("berhenti") ? Promise.resolve(null) : invoke("cek_pembaruan").catch(() => null);

function tampil(nama) {
  for (const v of ["v-tunggu", "v-berhenti", "v-komponen", "v-pembaruan"]) $(v).hidden = v !== nama;
}

function tunggu(teks) {
  tulis($("tunggu-teks"), teks);
  tampil("v-tunggu");
}

function isiKaki(s) {
  $("versi").textContent = `v${s.versi}`;
  $("f-data").textContent = s.folder_data;
}

function tampilkanKomponen(s) {
  const ul = $("daftar");
  ul.innerHTML = "";
  for (const k of s.komponen) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="tanda">${k.ada ? "✓" : "–"}</span>
      <div><div class="nama"></div><div class="ket"></div></div>
      <span class="lbl ${k.ada ? "ada" : "belum"}"></span>`;
    tulis(li.querySelector(".lbl"), () => k.ada ? _('terpasang') : _('belum terpasang'));
    tulis(li.querySelector(".nama"), () => _(k.nama));
    tulis(li.querySelector(".ket"), () => _(k.keterangan));
    ul.append(li);
  }
  $("peringatan").hidden = s.siap;
  $("peringatan-uv").hidden = s.uv_ada;
  $("manual").textContent = s.perintah_manual;
  $("btn-pasang").disabled = !s.uv_ada || s.sedang_memasang;
  tulis($("btn-pasang"), () => s.komponen.some((k) => k.ada) ? _('Lengkapi sekarang') : _('Pasang sekarang'));
  tampil("v-komponen");
}

function tulisHasil(kotak, judul, e, saran) {
  const b = document.createElement("b"), isi = document.createElement("div");
  kotak.replaceChildren(tulis(b, judul), tulis(isi, () => galat(e)));
  if (saran) kotak.append(tulis(document.createElement("div"), saran));
}

async function periksa() {
  tunggu(() => _('Memeriksa komponen…'));
  let s;
  try {
    s = await invoke("status");
  } catch (e) {
    $("hasil").hidden = false;
    $("hasil").className = "peringatan bahaya";
    tulisHasil($("hasil"), () => _('Gagal memeriksa komponen.'), e);
    tampil("v-komponen");
    return;
  }
  isiKaki(s);
  if (s.siap) {
    if (await tawarkanPembaruan()) return;
    return nyalakan();
  }
  tampilkanKomponen(s);
}

async function nyalakan() {
  tunggu(() => _('Menyalakan Hancap…'));
  try {
    const url = await invoke("mulai");
    location.replace(url);
  } catch (e) {
    tulis($("berhenti-log"), () => galat(e));
    tampil("v-berhenti");
  }
}

// ---- pembaruan aplikasi
let sudahDitawarkan = false;
async function tawarkanPembaruan() {
  if (sudahDitawarkan) return false;
  sudahDitawarkan = true;
  tunggu(() => _('Memeriksa pembaruan…'));
  const info = await cekPembaruan;
  if (!info) return false;
  tulis($("pb-judul"), () => _('Hancap {versi} tersedia', { versi: info.versi }));
  tulis($("pb-sekarang"), () => _('Anda memakai versi {kini}.', { kini: info.sekarang }));
  tulis($("pb-langkah"), () => _('Mengunduh pembaruan…'));
  $("pb-catatan").textContent = info.catatan;
  $("pb-catatan").hidden = !info.catatan;
  $("pb-portable").hidden = !info.portable;
  $("btn-perbarui").hidden = info.portable;
  $("btn-unduh").hidden = !info.portable;
  tampil("v-pembaruan");
  return true;
}

listen("pembaruan-kemajuan", (e) => {
  const [n, total] = e.payload;
  $("pb-bar").style.width = total ? `${Math.min(100, (n / total) * 100)}%` : "50%";
  $("pb-persen").textContent = total ? _('{a} dari {b}', { a: mb(n), b: mb(total) }) : mb(n);
  if (total && n >= total) tulis($("pb-langkah"), () => _('Memasang… Hancap akan menutup dan terbuka kembali.'));
});
$("btn-perbarui").addEventListener("click", async () => {
  $("btn-perbarui").disabled = true;
  $("btn-nanti").disabled = true;
  $("pb-hasil").hidden = true;
  $("pb-kemajuan").hidden = false;
  try {
    await invoke("pasang_pembaruan");   // berhasil = aplikasi ditutup oleh installer
  } catch (e) {
    $("pb-kemajuan").hidden = true;
    $("pb-hasil").hidden = false;
    tulisHasil($("pb-hasil"), () => _('Pembaruan belum berhasil.'), e, () => _('Hancap versi sekarang tetap bisa dipakai.'));
    $("btn-perbarui").disabled = false;
    $("btn-nanti").disabled = false;
  }
});
$("btn-unduh").addEventListener("click", () => invoke("buka_halaman_rilis"));
$("btn-nanti").addEventListener("click", nyalakan);

// ---- pemasangan
const log = $("log");
function tulisLog(baris) {
  log.textContent += baris + "\n";
  if (log.textContent.length > 60000) log.textContent = log.textContent.slice(-40000);
  log.scrollTop = log.scrollHeight;
}

listen("pasang-log", (e) => tulisLog(e.payload));
listen("pasang-langkah", (e) => {
  const { ke, dari, judul } = e.payload;
  tulis($("langkah-judul"), () => _(judul));
  tulis($("langkah-ke"), () => _('langkah {a} dari {b}', { a: ke, b: dari }));
  $("bar-isi").style.width = `${((ke - 1) / dari) * 100}%`;
  tulisLog(`\n=== ${_(judul)} ===`);
});
listen("pasang-selesai", async (e) => {
  const { ok, pesan } = e.payload;
  $("btn-cek").disabled = false;
  if (ok) {
    $("bar-isi").style.width = "100%";
    await periksa();
    return;
  }
  $("btn-pasang").disabled = false;
  tulis($("btn-pasang"), () => _('Coba lagi'));
  const h = $("hasil");
  h.hidden = false;
  h.className = "peringatan bahaya";
  tulisHasil(h, () => _('Pemasangan belum berhasil.'), pesan,
    () => _('Periksa sambungan internet, lalu coba lagi. Jika tetap gagal, periksa apakah antivirus memblokir, atau gunakan cara manual di bawah.'));
});

$("btn-pasang").addEventListener("click", async () => {
  $("btn-pasang").disabled = true;
  $("btn-cek").disabled = true;
  $("hasil").hidden = true;
  $("kemajuan").hidden = false;
  $("peringatan").hidden = true;
  log.textContent = "";
  try {
    await invoke("pasang");
  } catch (e) {
    tulisLog(galat(e));
    $("btn-pasang").disabled = false;
    $("btn-cek").disabled = false;
  }
});
$("btn-cek").addEventListener("click", periksa);
$("btn-nyalakan").addEventListener("click", nyalakan);
$("btn-salin").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("manual").textContent);
  tulis($("btn-salin"), () => _('Tersalin') + " ✓");
  setTimeout(() => tulis($("btn-salin"), () => _('Salin perintah')), 1500);
});
$("f-data").addEventListener("click", (e) => { e.preventDefault(); invoke("buka_folder"); });

// ---- mulai
async function awal() {
  pasangBahasa(await invoke("bahasa").catch(() => "en"));
  siapkanPemilih($("bahasa"), (kode) => invoke("simpan_bahasa", { kode }).catch(() => {}));
  tulis($("btn-salin"), () => _('Salin perintah'));
  tulis($("btn-pasang"), () => _('Pasang sekarang'));
  if (q.has("perbarui")) {
    // Dari tombol "Perbarui sekarang" di dialog Tentang: server sudah menyala.
    invoke("status").then(isiKaki).catch(() => {});
    tawarkanPembaruan().then((ada) => {
      if (ada) return;
      tunggu(() => _('Hancap sudah versi terbaru. Kembali ke aplikasi…'));
      setTimeout(nyalakan, 1500);
    });
  } else if (q.has("berhenti")) {
    invoke("status").then(isiKaki).catch(() => {});
    invoke("log_terakhir").then((t) => { $("berhenti-log").textContent = t; $("berhenti-log").hidden = !t; }).catch(() => {});
    tampil("v-berhenti");
  } else {
    periksa();
  }
}
awal();
