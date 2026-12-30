//! Hancap (desktop): jendela Tauri + server Python lokal. Pola Si Latat.
//!
//! 1. Layar pembuka (`ui/index.html`) memanggil `status`: Python dan pustaka sudah ada?
//! 2. Bila belum, tombol **Pasang sekarang** → `pasang` menjalankan `uv` (dibundel).
//! 3. `mulai` menyalakan `jalankan.py --desktop`. Baris pertama stdout-nya adalah alamat layar
//!    (127.0.0.1 + token acak); jendela lalu berpindah ke sana.
//!
//! Server Python berhenti saat stdin-nya ditutup. Itu terjadi ketika aplikasi ditutup, juga bila
//! berhenti mendadak, jadi tidak ada server yang tertinggal dan berkas sementara sempat dibersihkan.
//!
//! Pembaruan: `cek_pembaruan` membaca latest.json di rilis GitHub terbaru; `pasang_pembaruan` mengunduh
//! installer dan memeriksa tanda tangannya. Versi portable hanya diberi tautan unduhan.

use std::{
  fs,
  io::{BufRead, BufReader, Read},
  path::{Path, PathBuf},
  process::{Child, Command, Stdio},
  sync::{
    atomic::{AtomicBool, Ordering},
    mpsc, Mutex,
  },
  thread,
  time::Duration,
};

use serde::Serialize;
use tauri::{
  menu::{Menu, MenuBuilder},
  tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
  webview::NewWindowResponse, AppHandle, Emitter, Manager, RunEvent, WindowEvent, Url, WebviewUrl,
  WebviewWindowBuilder, Wry,
};
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_updater::UpdaterExt;

const PYTHON_VERSI: &str = "3.12";
const HALAMAN_RILIS: &str = "https://github.com/faridmaruf-hub/hancap/releases/latest";
/// Batas waktu pengecekan pembaruan: tanpa internet aplikasi tetap terbuka cepat.
const BATAS_CEK_PEMBARUAN: Duration = Duration::from_secs(5);

// ------------------------------------------------------------------ lokasi

struct Lokasi {
  /// Kode Python yang dibundel (resources/app). Bisa hanya-baca (Program Files).
  sumber: PathBuf,
  uv: Option<PathBuf>,
  /// %LOCALAPPDATA%\Hancap: runtime Python, pengaturan, log.
  data: PathBuf,
  runtime: PathBuf,
  venv: PathBuf,
}

/// `resource_dir()` di Windows memberi jalur `\\?\C:\...`; Python dan banyak alat
/// lain kurang akrab dengan awalan itu.
fn tanpa_awalan(p: PathBuf) -> PathBuf {
  let s = p.to_string_lossy();
  match s.strip_prefix(r"\\?\") {
    Some(rest) if !rest.starts_with("UNC\\") => PathBuf::from(rest),
    _ => p,
  }
}

fn cari_di_path(nama: &str) -> Option<PathBuf> {
  let path = std::env::var_os("PATH")?;
  std::env::split_paths(&path).map(|d| d.join(nama)).find(|p| p.is_file())
}

fn lokasi(app: &AppHandle) -> Result<Lokasi, String> {
  let res = tanpa_awalan(app.path().resource_dir().map_err(|e| e.to_string())?).join("resources");
  let uv_nama = if cfg!(windows) { "uv.exe" } else { "uv" };
  let uv_bundel = res.join("bin").join(uv_nama);
  let uv = if uv_bundel.is_file() { Some(uv_bundel) } else { cari_di_path(uv_nama) };
  let data = app.path().local_data_dir().map_err(|e| e.to_string())?.join("Hancap");
  let runtime = data.join("runtime");
  Ok(Lokasi {
    sumber: res.join("app"),
    uv,
    venv: runtime.join("venv"),
    runtime,
    data,
  })
}

impl Lokasi {
  fn python(&self) -> PathBuf {
    if cfg!(windows) {
      self.venv.join("Scripts").join("python.exe")
    } else {
      self.venv.join("bin").join("python")
    }
  }
  fn req(&self) -> PathBuf {
    self.sumber.join("requirements.txt")
  }
  /// Salinan requirements.txt saat pemasangan terakhir berhasil. Jika isinya
  /// berbeda dengan versi aplikasi sekarang, pustaka perlu diperbarui.
  fn req_terpasang(&self) -> PathBuf {
    self.runtime.join("requirements.terpasang.txt")
  }
  fn log_server(&self) -> PathBuf {
    self.data.join("server.log")
  }
  fn env_uv(&self, cmd: &mut Command) {
    cmd
      .env("UV_PYTHON_INSTALL_DIR", self.runtime.join("python"))
      .env("UV_CACHE_DIR", self.runtime.join("cache"))
      .env("UV_NO_PROGRESS", "1")
      // Internet lambat: bawaan uv (30 detik tanpa data) membuat unduhan diulang dari awal.
      .env("UV_HTTP_TIMEOUT", "300")
      .env("UV_HTTP_RETRIES", "8")
      .env("NO_COLOR", "1");
  }
  fn env_python(&self, cmd: &mut Command) {
    cmd
      .env("HANCAP_DATA", &self.data)
      .env("PYTHONUTF8", "1")
      .env("PYTHONUNBUFFERED", "1")
      .env("PYTHONDONTWRITEBYTECODE", "1");
  }
}

// ------------------------------------------------------------------ bahasa
// Kalimat bertanda /*t*/ adalah kunci terjemahan; layar pembuka menerjemahkannya dengan ui/kamus.js.

/// Galat dengan rincian teknis. Layar pembuka menerjemahkan bagian sebelum ": ".
fn rinci(teks: &str, sebab: impl std::fmt::Display) -> String {
  format!("{teks}: {sebab}")
}

/// Aturannya sama dengan `pilih` di hancap/bahasa.py.
fn pilih_bahasa(daftar: &[String]) -> &'static str {
  for tag in daftar {
    let tag = tag.to_lowercase();
    let b: Vec<&str> = tag.split(['-', '_']).collect();
    match b[0] {
      "zh" if b.contains(&"hans") || !b.iter().any(|x| ["hant", "tw", "hk", "mo"].contains(x)) => return "zh",
      "id" | "in" => return "id",
      "en" => return "en",
      "fr" => return "fr",
      "ar" => return "ar",
      _ => {}
    }
  }
  "en"
}

#[cfg(windows)]
fn bahasa_windows() -> Vec<String> {
  use windows::{
    core::PWSTR,
    Win32::Globalization::{GetUserPreferredUILanguages, MUI_LANGUAGE_NAME},
  };
  let (mut n, mut besar) = (0u32, 0u32);
  unsafe {
    if GetUserPreferredUILanguages(MUI_LANGUAGE_NAME, &mut n, None, &mut besar).is_err() {
      return Vec::new();
    }
    let mut isi = vec![0u16; besar as usize];
    if GetUserPreferredUILanguages(MUI_LANGUAGE_NAME, &mut n, Some(PWSTR(isi.as_mut_ptr())), &mut besar).is_err() {
      return Vec::new();
    }
    isi.split(|c| *c == 0).filter(|t| !t.is_empty()).map(String::from_utf16_lossy).collect()
  }
}

#[cfg(not(windows))]
fn bahasa_windows() -> Vec<String> {
  Vec::new()
}

/// Pilihan yang tersimpan (ditulis server Python atau layar pembuka), atau bahasa Windows.
#[tauri::command]
fn bahasa(app: AppHandle) -> String {
  let simpanan = lokasi(&app).ok().and_then(|l| fs::read_to_string(l.data.join("bahasa.txt")).ok()).unwrap_or_default();
  match simpanan.trim() {
    k @ ("id" | "en" | "fr" | "ar" | "zh") => k.to_string(),
    _ => pilih_bahasa(&bahasa_windows()).to_string(),
  }
}

#[tauri::command]
fn simpan_bahasa(app: AppHandle, kode: String) -> Result<(), String> {
  if !["id", "en", "fr", "ar", "zh"].contains(&kode.as_str()) {
    return Err("bahasa".into());
  }
  let l = lokasi(&app)?;
  fs::create_dir_all(&l.data).and_then(|_| fs::write(l.data.join("bahasa.txt"), &kode)).map_err(|e| e.to_string())?;
  ganti_bahasa_tray(&app, &kode);
  Ok(())
}

fn menu_tray(app: &AppHandle, kode: &str) -> tauri::Result<Menu<Wry>> {
  let (buka, keluar) = match kode {
    "id" => ("Buka Hancap", "Keluar"),
    "fr" => ("Ouvrir Hancap", "Quitter"),
    "ar" => ("فتح Hancap", "إنهاء"),
    "zh" => ("打开 Hancap", "退出"),
    _ => ("Open Hancap", "Quit"),
  };
  MenuBuilder::new(app).text("buka", buka).separator().text("keluar", keluar).build()
}

fn ganti_bahasa_tray(app: &AppHandle, kode: &str) {
  if let (Some(t), Ok(m)) = (app.tray_by_id("utama"), menu_tray(app, kode)) {
    let _ = t.set_menu(Some(m));
  }
}

#[cfg(test)]
mod uji {
  #[test]
  fn pilih_bahasa() {
    let p = |d: &[&str]| super::pilih_bahasa(&d.iter().map(|s| s.to_string()).collect::<Vec<_>>());
    for (daftar, hasil) in [
      (vec!["fr-CA"], "fr"), (vec!["jv-ID", "id-ID"], "id"), (vec!["zh-CN"], "zh"), (vec!["zh-Hans-HK"], "zh"),
      (vec!["zh-TW", "en-US"], "en"), (vec!["zh-Hant"], "en"), (vec!["de-DE"], "en"), (vec![], "en"), (vec!["ar-EG"], "ar"),
    ] {
      assert_eq!(p(&daftar), hasil, "{daftar:?}");
    }
    println!("bahasa Windows: {:?}", super::bahasa_windows());
  }
}

// ------------------------------------------------------------------ proses anak

fn tanpa_jendela(cmd: &mut Command) {
  #[cfg(windows)]
  {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
  }
  #[cfg(not(windows))]
  let _ = cmd;
}

struct Kondisi {
  server: Mutex<Option<(Child, String)>>,
  memasang: AtomicBool,
  keluar: AtomicBool,
  /// URL layar pembuka, untuk kembali ke sana jika server berhenti mendadak.
  asal: Mutex<Option<Url>>,
}

impl Kondisi {
  fn hentikan_server(&self) {
    if let Some((mut child, _)) = self.server.lock().unwrap().take() {
      drop(child.stdin.take()); // tanda berhenti: server membersihkan berkas sementaranya dulu
      for _ in 0..30 {
        if !matches!(child.try_wait(), Ok(None)) {
          return;
        }
        thread::sleep(Duration::from_millis(100));
      }
      let _ = child.kill();
      let _ = child.wait();
    }
  }
}

// ------------------------------------------------------------------ status

#[derive(Serialize)]
struct Komponen {
  id: &'static str,
  nama: &'static str,
  ada: bool,
  keterangan: String,
}

#[derive(Serialize)]
struct Status {
  versi: String,
  siap: bool,
  sedang_memasang: bool,
  komponen: Vec<Komponen>,
  uv_ada: bool,
  folder_data: String,
  perintah_manual: String,
}

fn kutip(p: &Path) -> String {
  format!("\"{}\"", p.display())
}

#[tauri::command]
fn status(app: AppHandle) -> Result<Status, String> {
  let l = lokasi(&app)?;
  let st = app.state::<Kondisi>();
  let py_ada = l.python().is_file();
  let req_sekarang = fs::read_to_string(l.req()).unwrap_or_default();
  let req_lama = fs::read_to_string(l.req_terpasang()).ok();
  let pustaka_ada = py_ada && req_lama.as_deref() == Some(req_sekarang.as_str());
  let komponen = vec![
    Komponen {
      id: "python",
      nama: "Python 3.12",
      ada: py_ada,
      keterangan: /*t*/ "Dipasang khusus untuk Hancap (±30 MB). Tidak mengubah Python lain di komputer ini.".into(),
    },
    Komponen {
      id: "pustaka",
      nama: /*t*/ "Pustaka Hancap",
      ada: pustaka_ada,
      keterangan: if py_ada && req_lama.is_some() && !pustaka_ada {
        /*t*/ "Perlu diperbarui untuk versi aplikasi ini.".into()
      } else {
        /*t*/ "Enkripsi (PyNaCl), kode QR (Segno), dan gambar (Pillow). Sekitar 10 MB.".into()
      },
    },
  ];
  let siap = komponen.iter().all(|k| k.ada);

  let uv = l.uv.clone().unwrap_or_else(|| PathBuf::from("uv"));
  let perintah_manual = format!(
    "set UV_PYTHON_INSTALL_DIR={}\n\
     {} python install {PYTHON_VERSI}\n\
     {} venv --python {PYTHON_VERSI} --python-preference only-managed {}\n\
     {} pip install --python {} -r {}",
    l.runtime.join("python").display(),
    kutip(&uv),
    kutip(&uv),
    kutip(&l.venv),
    kutip(&uv),
    kutip(&l.python()),
    kutip(&l.req()),
  );

  Ok(Status {
    versi: app.package_info().version.to_string(),
    siap,
    sedang_memasang: st.memasang.load(Ordering::SeqCst),
    komponen,
    uv_ada: l.uv.is_some(),
    folder_data: l.data.display().to_string(),
    perintah_manual,
  })
}

// ------------------------------------------------------------------ pemasangan

#[derive(Clone, Serialize)]
struct Langkah {
  ke: usize,
  dari: usize,
  judul: String,
}

#[derive(Clone, Serialize)]
struct Selesai {
  ok: bool,
  pesan: String,
}

/// Menjalankan satu perintah; setiap baris keluarannya dikirim ke layar.
fn jalankan(app: &AppHandle, mut cmd: Command) -> Result<(), String> {
  cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
  tanpa_jendela(&mut cmd);
  let mut child = cmd.spawn().map_err(|e| rinci(/*t*/ "Tidak dapat menjalankan perintah", e))?;

  let alirkan = |r: Box<dyn Read + Send>, app: AppHandle| {
    thread::spawn(move || {
      let mut rd = BufReader::new(r);
      let mut buf = Vec::new();
      while rd.read_until(b'\n', &mut buf).map(|n| n > 0).unwrap_or(false) {
        for baris in String::from_utf8_lossy(&buf).split('\r') {
          let baris = baris.trim_end();
          if !baris.is_empty() {
            let _ = app.emit("pasang-log", baris.to_string());
          }
        }
        buf.clear();
      }
    })
  };
  let t1 = alirkan(Box::new(child.stdout.take().unwrap()), app.clone());
  let t2 = alirkan(Box::new(child.stderr.take().unwrap()), app.clone());
  let hasil = child.wait().map_err(|e| e.to_string())?;
  let _ = (t1.join(), t2.join());
  if hasil.success() {
    Ok(())
  } else {
    Err(rinci(/*t*/ "Perintah berhenti dengan kode", hasil.code().unwrap_or(-1)))
  }
}

fn proses_pemasangan(app: &AppHandle) -> Result<(), String> {
  let l = lokasi(app)?;
  let uv = l.uv.clone().ok_or(
    /*t*/ "Pemasang uv tidak ditemukan. Pasang uv (https://docs.astral.sh/uv/) lalu coba lagi.",
  )?;
  fs::create_dir_all(&l.runtime).map_err(|e| e.to_string())?;

  let langkah: Vec<(&str, Box<dyn Fn() -> Command>)> = vec![
    (/*t*/ "Memasang Python 3.12", {
      let (uv, l) = (uv.clone(), lokasi(app)?);
      Box::new(move || {
        let mut c = Command::new(&uv);
        c.args(["python", "install", PYTHON_VERSI]);
        l.env_uv(&mut c);
        c
      })
    }),
    (/*t*/ "Menyiapkan lingkungan Python", {
      let (uv, l) = (uv.clone(), lokasi(app)?);
      Box::new(move || {
        let mut c = Command::new(&uv);
        c.args(["venv", "--allow-existing", "--python", PYTHON_VERSI, "--python-preference", "only-managed"])
          .arg(&l.venv);
        l.env_uv(&mut c);
        c
      })
    }),
    (/*t*/ "Mengunduh & memasang pustaka (sekitar 10 MB)", {
      let (uv, l) = (uv.clone(), lokasi(app)?);
      Box::new(move || {
        let mut c = Command::new(&uv);
        c.args(["pip", "install", "--python"]).arg(l.python()).arg("-r").arg(l.req());
        l.env_uv(&mut c);
        c
      })
    }),
  ];

  let dari = langkah.len();
  for (i, (judul, buat)) in langkah.iter().enumerate() {
    let _ = app.emit("pasang-langkah", Langkah { ke: i + 1, dari, judul: judul.to_string() });
    jalankan(app, buat()).map_err(|e| rinci(judul, e))?;
  }
  fs::copy(l.req(), l.req_terpasang()).map_err(|e| e.to_string())?;
  Ok(())
}

#[tauri::command]
fn pasang(app: AppHandle) -> Result<(), String> {
  let st = app.state::<Kondisi>();
  if st.memasang.swap(true, Ordering::SeqCst) {
    return Err(/*t*/ "Pemasangan sedang berjalan.".into());
  }
  thread::spawn(move || {
    let hasil = proses_pemasangan(&app);
    app.state::<Kondisi>().memasang.store(false, Ordering::SeqCst);
    let _ = app.emit(
      "pasang-selesai",
      match hasil {
        Ok(()) => Selesai { ok: true, pesan: "Semua komponen terpasang.".into() },
        Err(e) => Selesai { ok: false, pesan: e },
      },
    );
  });
  Ok(())
}

// ------------------------------------------------------------------ server

fn ekor_log(p: &Path, n: usize) -> String {
  let isi = fs::read(p).map(|b| String::from_utf8_lossy(&b).into_owned()).unwrap_or_default();
  let baris: Vec<&str> = isi.lines().collect();
  baris[baris.len().saturating_sub(n)..].join("\n")
}

fn awasi_server(app: AppHandle) {
  thread::spawn(move || loop {
    thread::sleep(Duration::from_secs(1));
    let st = app.state::<Kondisi>();
    if st.keluar.load(Ordering::SeqCst) {
      return;
    }
    let mut g = st.server.lock().unwrap();
    let berhenti = match g.as_mut() {
      Some((child, _)) => !matches!(child.try_wait(), Ok(None)),
      None => return,
    };
    if berhenti {
      g.take();
      drop(g);
      if let (Some(w), Some(mut asal)) = (app.get_webview_window("main"), st.asal.lock().unwrap().clone()) {
        asal.set_query(Some("berhenti=1"));
        let _ = w.navigate(asal);
        munculkan(&app);
      }
      return;
    }
  });
}

#[tauri::command(async)]
fn mulai(app: AppHandle) -> Result<String, String> {
  let st = app.state::<Kondisi>();
  if st.memasang.load(Ordering::SeqCst) {
    return Err(/*t*/ "Tunggu pemasangan selesai.".into());
  }
  {
    let mut g = st.server.lock().unwrap();
    if let Some((child, url)) = g.as_mut() {
      if matches!(child.try_wait(), Ok(None)) {
        return Ok(url.clone());
      }
      g.take();
    }
  }
  let l = lokasi(&app)?;
  if !l.python().is_file() {
    return Err(/*t*/ "Python belum terpasang.".into());
  }
  fs::create_dir_all(&l.data).map_err(|e| e.to_string())?;
  let log = fs::File::create(l.log_server()).map_err(|e| e.to_string())?;

  // Alamat layar pembuka: tombol "Perbarui sekarang" di halaman aplikasi kembali ke sini.
  let asal = app.get_webview_window("main").and_then(|w| w.url().ok());
  let mut cmd = Command::new(l.python());
  if let Some(mut u) = asal.clone().filter(|_| !portable(&app)) {
    u.set_query(None);
    cmd.env("HANCAP_LAYAR_PEMBUKA", u.as_str());
  }
  cmd
    .arg(l.sumber.join("jalankan.py"))
    .arg("--desktop")
    .current_dir(&l.sumber)
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(log);
  l.env_python(&mut cmd);
  tanpa_jendela(&mut cmd);
  let mut child = cmd.spawn().map_err(|e| rinci(/*t*/ "Gagal menyalakan server", e))?;
  let keluaran = child.stdout.take().ok_or(/*t*/ "Keluaran server tidak terbaca.")?;
  let (kirim, terima) = mpsc::channel();
  let h = app.clone();
  thread::spawn(move || {
    let mut rd = BufReader::new(keluaran);
    let mut baris = String::new();
    let _ = rd.read_line(&mut baris);
    let _ = kirim.send(baris.trim().to_string());
    // Baris berikutnya: perintah dari server (lihat pesan_desktop di server.py).
    for baris in rd.lines() {
      match baris.as_deref().map(str::trim) {
        Ok("MUNCUL") => munculkan(&h),
        Ok("KELUAR") => h.exit(0),
        Ok(b) if b.starts_with("BAHASA ") => ganti_bahasa_tray(&h, &b[7..]),
        Ok(b) if b.starts_with("BERITA ") => kabari(&h, &b[7..]),
        Ok(_) => {}
        Err(_) => break,
      }
    }
  });
  let url = terima.recv_timeout(Duration::from_secs(60)).unwrap_or_default();
  if !url.starts_with("http://127.0.0.1:") {
    let _ = child.kill();
    let _ = child.wait();
    return Err(rinci(/*t*/ "Hancap gagal dinyalakan", format!("\n\n{}", ekor_log(&l.log_server(), 30))));
  }
  if asal.is_some() {
    *st.asal.lock().unwrap() = asal;
  }
  *st.server.lock().unwrap() = Some((child, url.clone()));
  awasi_server(app.clone());
  Ok(url)
}

// --------------------------------------------------------------- pembaruan

#[derive(Serialize)]
struct InfoPembaruan {
  versi: String,
  sekarang: String,
  catatan: String,
  /// Versi portable tidak bisa memasang pembaruan sendiri: cukup tautan unduhan.
  portable: bool,
  halaman: String,
}

/// Build portable menaruh penanda `resources/PORTABLE` (lihat scripts/build-portable.mjs).
fn portable(app: &AppHandle) -> bool {
  lokasi(app)
    .ok()
    .and_then(|l| l.sumber.parent().map(|p| p.join("PORTABLE").is_file()))
    .unwrap_or(false)
}

fn pembaru(app: &AppHandle) -> Result<tauri_plugin_updater::Updater, String> {
  let mut b = app.updater_builder().timeout(BATAS_CEK_PEMBARUAN);
  // Untuk uji: arahkan ke latest.json lain (mis. server lokal). Tanda tangan tetap diperiksa.
  if let Ok(u) = std::env::var("HANCAP_PEMBARUAN_URL") {
    let url = Url::parse(&u).map_err(|e| e.to_string())?;
    b = b.endpoints(vec![url]).map_err(|e| e.to_string())?;
  }
  b.build().map_err(|e| e.to_string())
}

#[tauri::command]
async fn cek_pembaruan(app: AppHandle) -> Result<Option<InfoPembaruan>, String> {
  let ada = pembaru(&app)?.check().await.map_err(|e| e.to_string())?;
  Ok(ada.map(|u| InfoPembaruan {
    versi: u.version.clone(),
    sekarang: u.current_version.clone(),
    catatan: u.body.clone().unwrap_or_default(),
    portable: portable(&app),
    halaman: HALAMAN_RILIS.into(),
  }))
}

#[tauri::command]
async fn pasang_pembaruan(app: AppHandle) -> Result<(), String> {
  let u = pembaru(&app)?
    .check()
    .await
    .map_err(|e| e.to_string())?
    .ok_or(/*t*/ "Pembaruan tidak lagi tersedia.")?;
  let h = app.clone();
  let mut diunduh: u64 = 0;
  // download() juga memeriksa tanda tangan: installer yang tidak cocok ditolak di sini.
  let berkas = u
    .download(
      move |potong, total| {
        diunduh += potong as u64;
        let _ = h.emit("pembaruan-kemajuan", (diunduh, total));
      },
      || {},
    )
    .await
    .map_err(|e| {
      let s = e.to_string();
      if s.contains("signature") {
        /*t*/ "Tanda tangan paket pembaruan tidak cocok, jadi paket ditolak demi keamanan.".to_string()
      } else {
        rinci(/*t*/ "Unduhan pembaruan gagal (periksa internet)", s)
      }
    })?;
  if std::env::var("HANCAP_PEMBARUAN_UJI").is_ok() {
    return Err(format!("Uji: {} byte diunduh, tanda tangan cocok; pemasangan dilewati.", berkas.len()));
  }
  // Server Python dimatikan dulu: installer akan menimpa berkas aplikasinya.
  let st = app.state::<Kondisi>();
  st.keluar.store(true, Ordering::SeqCst);
  st.hentikan_server();
  u.install(berkas).map_err(|e| rinci(/*t*/ "Pemasangan pembaruan gagal", e))?;
  // Windows: installer mengambil alih dan menutup aplikasi; setelah selesai, aplikasi dibuka lagi.
  app.restart()
}

#[tauri::command]
fn buka_halaman_rilis(app: AppHandle) -> Result<(), String> {
  app.opener().open_url(HALAMAN_RILIS, None::<&str>).map_err(|e| e.to_string())
}

#[tauri::command]
fn buka_folder(app: AppHandle) -> Result<(), String> {
  let l = lokasi(&app)?;
  fs::create_dir_all(&l.data).map_err(|e| e.to_string())?;
  app.opener().open_path(l.data.to_string_lossy(), None::<&str>).map_err(|e| e.to_string())
}

#[tauri::command]
fn log_terakhir(app: AppHandle) -> Result<String, String> {
  Ok(ekor_log(&lokasi(&app)?.log_server(), 20))
}

// ------------------------------------------------------------------ jendela

fn munculkan(app: &AppHandle) {
  if let Some(w) = app.get_webview_window("main") {
    let _ = w.unminimize();
    let _ = w.show();
    let _ = w.set_focus();
  }
}

#[derive(serde::Deserialize)]
struct Berita {
  judul: String,
  isi: String,
}

/// Notifikasi Windows untuk kiriman dari HP, hanya bila jendela tidak sedang dipakai.
/// AppUserModelID-nya didaftarkan installer lewat pintasan; versi portable tidak punya, jadi tidak ada notifikasi.
fn kabari(app: &AppHandle, json: &str) {
  let Ok(b) = serde_json::from_str::<Berita>(json) else { return };
  if let Some(w) = app.get_webview_window("main") {
    // Bukan is_focused(): nilainya false begitu isi jendela (WebView) yang memegang fokus.
    #[cfg(windows)]
    if w.hwnd().is_ok_and(|h| h == unsafe { windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow() }) {
      return;
    }
  }
  #[cfg(windows)]
  if let Err(e) = notifikasi(app, &b) {
    eprintln!("notifikasi: {e}");
  }
}

#[cfg(windows)]
fn notifikasi(app: &AppHandle, b: &Berita) -> windows::core::Result<()> {
  use windows::{
    core::{IInspectable, HSTRING},
    Foundation::TypedEventHandler,
    UI::Notifications::{ToastNotification, ToastNotificationManager, ToastTemplateType},
  };
  let xml = ToastNotificationManager::GetTemplateContent(ToastTemplateType::ToastText02)?;
  let baris = xml.GetElementsByTagName(&HSTRING::from("text"))?;
  for (i, t) in [&b.judul, &b.isi].into_iter().enumerate() {
    // CreateTextNode, bukan rangkaian teks XML: nama file dari HP tidak bisa menyisipkan elemen.
    baris.Item(i as u32)?.AppendChild(&xml.CreateTextNode(&HSTRING::from(t.as_str()))?)?;
  }
  let toast = ToastNotification::CreateToastNotification(&xml)?;
  let h = app.clone();
  toast.Activated(&TypedEventHandler::<ToastNotification, IInspectable>::new(move |_, _| {
    munculkan(&h);
    Ok(())
  }))?;
  let id = HSTRING::from(app.config().identifier.as_str());
  ToastNotificationManager::CreateToastNotifierWithId(&id)?.Show(&toast)?;
  // Objeknya harus tetap ada supaya klik diterima; cukup beberapa yang terakhir.
  static TERAKHIR: Mutex<Vec<ToastNotification>> = Mutex::new(Vec::new());
  let mut t = TERAKHIR.lock().unwrap();
  t.push(toast);
  if t.len() > 20 {
    t.remove(0);
  }
  Ok(())
}

fn buat_tray(app: &AppHandle) -> tauri::Result<()> {
  let menu = menu_tray(app, &bahasa(app.clone()))?;
  let mut t = TrayIconBuilder::with_id("utama")
    .tooltip("Hancap")
    .menu(&menu)
    .show_menu_on_left_click(false)
    .on_menu_event(|app, ev| match ev.id().as_ref() {
      "buka" => munculkan(app),
      "keluar" => app.exit(0),
      _ => {}
    })
    .on_tray_icon_event(|t, ev| {
      if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = ev {
        munculkan(t.app_handle());
      }
    });
  if let Some(i) = app.default_window_icon() {
    t = t.icon(i.clone());
  }
  t.build(app)?;
  Ok(())
}

/// Tautan keluar (faridmaruf.com, GitHub) dibuka di browser biasa.
fn buat_jendela(app: &AppHandle) -> tauri::Result<()> {
  let h1 = app.clone();
  let h2 = app.clone();
  WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
    .title("Hancap")
    .inner_size(1000.0, 780.0)
    .min_inner_size(740.0, 560.0)
    // Tanpa ini Tauri menangkap file yang diseret, sehingga halaman tidak menerimanya.
    .disable_drag_drop_handler()
    .on_navigation(move |u| {
      if alamat_lokal(u) {
        return true;
      }
      let _ = h1.opener().open_url(u.as_str(), None::<&str>);
      false
    })
    .on_new_window(move |u, _| {
      if matches!(u.scheme(), "http" | "https") && !alamat_lokal(&u) {
        let _ = h2.opener().open_url(u.as_str(), None::<&str>);
      }
      NewWindowResponse::Deny
    })
    .build()?;
  Ok(())
}

fn alamat_lokal(u: &Url) -> bool {
  match u.scheme() {
    "http" | "https" => matches!(u.host_str(), Some("127.0.0.1" | "localhost" | "tauri.localhost")),
    _ => true, // tauri:, about:, blob:, data:
  }
}

pub fn run() {
  tauri::Builder::default()
    // Peluncuran kedua (ikon desktop/Start) cukup memunculkan jendela yang ada.
    .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
      munculkan(app);
    }))
    // Tombol X menyembunyikan jendela ke tray selama server menyala, jadi HP tetap tersambung.
    // Sebelum itu (layar pembuka) tidak ada yang perlu dipertahankan: aplikasi benar-benar ditutup.
    .on_window_event(|w, ev| {
      if let WindowEvent::CloseRequested { api, .. } = ev {
        if w.state::<Kondisi>().server.lock().unwrap().is_some() {
          api.prevent_close();
          let _ = w.hide();
        }
      }
    })
    .plugin(tauri_plugin_opener::init())
    .plugin(tauri_plugin_updater::Builder::new().build())
    .manage(Kondisi {
      server: Mutex::new(None),
      memasang: AtomicBool::new(false),
      keluar: AtomicBool::new(false),
      asal: Mutex::new(None),
    })
    .invoke_handler(tauri::generate_handler![
      bahasa,
      simpan_bahasa,
      status,
      pasang,
      mulai,
      buka_folder,
      log_terakhir,
      cek_pembaruan,
      pasang_pembaruan,
      buka_halaman_rilis
    ])
    .setup(|app| {
      buat_jendela(app.handle())?;
      buat_tray(app.handle())?;
      Ok(())
    })
    .build(tauri::generate_context!())
    .expect("gagal menjalankan Hancap")
    .run(|app, ev| {
      if let RunEvent::Exit = ev {
        let st = app.state::<Kondisi>();
        st.keluar.store(true, Ordering::SeqCst);
        st.hentikan_server();
      }
    });
}
