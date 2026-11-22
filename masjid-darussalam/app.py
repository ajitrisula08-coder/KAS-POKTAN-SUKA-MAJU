"""Aplikasi Jadwal Waktu Sholat - Masjid Darussalam.

Jalankan:  streamlit run app.py
Mode layar TV/proyektor:  buka alamat aplikasi + ?tampilan=tv
"""

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from hisab import (
    BULAN_MASEHI, NAMA_HARI, NAMA_WAKTU, WAKTU_SHOLAT,
    format_hijriah, format_masehi, hitung_waktu,
)

BASE_DIR = Path(__file__).resolve().parent
FILE_PENGATURAN = BASE_DIR / "pengaturan_masjid.json"

ZONA_WAKTU = {"WIB (UTC+7)": 7, "WITA (UTC+8)": 8, "WIT (UTC+9)": 9}

# Koordinat kota-kota (pusat kota). Untuk hasil paling tepat,
# gunakan koordinat masjid dari Google Maps di menu Pengaturan.
KOTA = {
    "Banda Aceh": (5.5483, 95.3238, 7), "Medan": (3.5952, 98.6722, 7),
    "Padang": (-0.9471, 100.4172, 7), "Pekanbaru": (0.5071, 101.4478, 7),
    "Jambi": (-1.6101, 103.6131, 7), "Palembang": (-2.9761, 104.7754, 7),
    "Bengkulu": (-3.7928, 102.2608, 7), "Bandar Lampung": (-5.3971, 105.2668, 7),
    "Serang": (-6.1200, 106.1503, 7), "Jakarta": (-6.1754, 106.8272, 7),
    "Bogor": (-6.5950, 106.8166, 7), "Bandung": (-6.9175, 107.6191, 7),
    "Cirebon": (-6.7320, 108.5523, 7), "Semarang": (-6.9667, 110.4167, 7),
    "Yogyakarta": (-7.7956, 110.3695, 7), "Solo": (-7.5755, 110.8243, 7),
    "Surabaya": (-7.2575, 112.7521, 7), "Malang": (-7.9666, 112.6326, 7),
    "Pontianak": (-0.0263, 109.3425, 7), "Palangka Raya": (-2.2161, 113.9135, 7),
    "Denpasar": (-8.6705, 115.2126, 8), "Mataram": (-8.5833, 116.1167, 8),
    "Kupang": (-10.1772, 123.6070, 8), "Banjarmasin": (-3.3186, 114.5944, 8),
    "Samarinda": (-0.5022, 117.1536, 8), "Balikpapan": (-1.2379, 116.8529, 8),
    "Makassar": (-5.1477, 119.4327, 8), "Palu": (-0.8917, 119.8707, 8),
    "Manado": (1.4748, 124.8421, 8), "Kendari": (-3.9985, 122.5129, 8),
    "Gorontalo": (0.5435, 123.0568, 8), "Ambon": (-3.6954, 128.1814, 9),
    "Ternate": (0.7893, 127.3650, 9), "Jayapura": (-2.5916, 140.6690, 9),
}

PENGATURAN_AWAL = {
    "nama_masjid": "Masjid Darussalam",
    "alamat": "",
    "kota": "Jakarta",
    "lintang": -6.1754,
    "bujur": 106.8272,
    "zona": 7,
    "ketinggian": 0,
    "koreksi": {nama: 0 for nama in NAMA_WAKTU},
    "koreksi_hijriah": 0,
    "iqamah": {"Subuh": 10, "Dzuhur": 10, "Ashar": 10, "Maghrib": 7, "Isya": 10},
    "pengumuman": "Selamat datang di Masjid Darussalam. "
                  "Mohon matikan atau senyapkan HP saat sholat berjamaah.",
    "petugas_jumat": [],
}


# ============================================================
# PENGATURAN (disimpan ke file JSON)
# ============================================================
def muat_pengaturan():
    data = json.loads(json.dumps(PENGATURAN_AWAL))
    if FILE_PENGATURAN.exists():
        try:
            tersimpan = json.loads(FILE_PENGATURAN.read_text(encoding="utf-8"))
            for kunci, nilai in tersimpan.items():
                if isinstance(nilai, dict) and isinstance(data.get(kunci), dict):
                    data[kunci].update(nilai)
                else:
                    data[kunci] = nilai
        except Exception as exc:
            st.warning(f"File pengaturan tidak dapat dibaca, memakai nilai awal. ({exc})")
    return data


def simpan_pengaturan(data):
    FILE_PENGATURAN.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def get_pin_pengurus():
    try:
        pin = st.secrets.get("PIN_PENGURUS", None)
    except Exception:
        pin = None
    if pin is None or str(pin).strip() == "":
        pin = os.getenv("PIN_PENGURUS", "1234")
        return str(pin), "PIN_PENGURUS" not in os.environ
    return str(pin), False


def sekarang_lokal(zona):
    return datetime.now(timezone.utc) + timedelta(hours=zona)


def jadwal_untuk(cfg, tanggal):
    return hitung_waktu(
        tanggal, float(cfg["lintang"]), float(cfg["bujur"]), float(cfg["zona"]),
        float(cfg.get("ketinggian", 0)), cfg.get("koreksi", {}),
    )


def nama_zona(zona):
    for label, nilai in ZONA_WAKTU.items():
        if nilai == zona:
            return label.split(" ")[0]
    return f"UTC+{zona}"


# ============================================================
# TAMPILAN LAYAR (jam berjalan + hitung mundur, memakai JavaScript)
# ============================================================
def html_layar(cfg, tinggi_penuh=False):
    zona = int(cfg["zona"])
    hari_ini = sekarang_lokal(zona).date()
    besok = hari_ini + timedelta(days=1)
    payload = {
        "zona": zona,
        "zonaNama": nama_zona(zona),
        "masjid": cfg["nama_masjid"],
        "alamat": cfg.get("alamat", ""),
        "tanggal": hari_ini.isoformat(),
        "masehi": format_masehi(hari_ini),
        "hijriah": format_hijriah(hari_ini, int(cfg.get("koreksi_hijriah", 0))),
        "jadwal": jadwal_untuk(cfg, hari_ini),
        "subuhBesok": jadwal_untuk(cfg, besok)["Subuh"],
        "iqamah": cfg.get("iqamah", {}),
        "pengumuman": cfg.get("pengumuman", ""),
        "jumat": hari_ini.weekday() == 4,
    }
    tinggi_css = "100vh" if tinggi_penuh else "auto"
    return f"""
<!doctype html><html><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Segoe UI', Roboto, Arial, sans-serif; background: transparent; }}
  .layar {{ min-height: {tinggi_css}; border-radius: 18px; color: #fff; padding: 22px;
           background: linear-gradient(135deg, #064e3b 0%, #065f46 55%, #0f766e 100%);
           display: flex; flex-direction: column; gap: 16px; }}
  .atas {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  .masjid h1 {{ font-size: clamp(22px, 3.2vw, 44px); letter-spacing: .5px; }}
  .masjid p {{ opacity: .85; font-size: clamp(13px, 1.4vw, 20px); }}
  .jam {{ text-align: right; }}
  .jam .angka {{ font-size: clamp(38px, 6vw, 88px); font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1; }}
  .jam .tgl {{ font-size: clamp(13px, 1.4vw, 20px); opacity: .9; margin-top: 6px; }}
  .info {{ background: rgba(255,255,255,.12); border-radius: 14px; padding: 14px 18px; text-align: center; }}
  .info .label {{ font-size: clamp(14px, 1.6vw, 22px); opacity: .9; }}
  .info .mundur {{ font-size: clamp(30px, 4.5vw, 64px); font-weight: 700; font-variant-numeric: tabular-nums; color: #fde68a; }}
  .info.adzan {{ background: #b45309; animation: kedip 1.2s infinite; }}
  @keyframes kedip {{ 50% {{ opacity: .75; }} }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; }}
  .kartu {{ background: rgba(255,255,255,.10); border-radius: 12px; padding: 12px 8px; text-align: center;
            border: 2px solid transparent; }}
  .kartu .n {{ font-size: clamp(13px, 1.5vw, 22px); opacity: .9; }}
  .kartu .w {{ font-size: clamp(24px, 3.2vw, 46px); font-weight: 700; font-variant-numeric: tabular-nums; }}
  .kartu.kecil {{ opacity: .75; }}
  .kartu.aktif {{ background: #fde68a; color: #064e3b; border-color: #fff; opacity: 1; }}
  .marquee {{ overflow: hidden; white-space: nowrap; background: rgba(0,0,0,.25); border-radius: 10px; padding: 8px 0; }}
  .marquee span {{ display: inline-block; padding-left: 100%; animation: jalan 28s linear infinite;
                   font-size: clamp(14px, 1.6vw, 24px); }}
  @keyframes jalan {{ to {{ transform: translateX(-100%); }} }}
</style></head><body>
<div class="layar">
  <div class="atas">
    <div class="masjid"><h1>🕌 <span id="nm"></span></h1><p id="al"></p></div>
    <div class="jam"><div class="angka" id="jam">--:--:--</div>
      <div class="tgl" id="tgl"></div><div class="tgl" id="hij"></div></div>
  </div>
  <div class="info" id="info"><div class="label" id="lbl"></div><div class="mundur" id="mundur"></div></div>
  <div class="grid" id="grid"></div>
  <div class="marquee" id="mq"><span id="mqt"></span></div>
</div>
<script>
const D = {json.dumps(payload, ensure_ascii=False)};
const SHOLAT = ["Subuh","Dzuhur","Ashar","Maghrib","Isya"];
const URUT = ["Imsak","Subuh","Terbit","Dhuha","Dzuhur","Ashar","Maghrib","Isya"];
const tampilNama = n => (n === "Dzuhur" && D.jumat) ? "Jum'at" : n;
document.getElementById("nm").textContent = D.masjid;
document.getElementById("al").textContent = D.alamat;
document.getElementById("tgl").textContent = D.masehi;
document.getElementById("hij").textContent = D.hijriah;
if (D.pengumuman) document.getElementById("mqt").textContent = D.pengumuman;
else document.getElementById("mq").style.display = "none";
const grid = document.getElementById("grid");
URUT.forEach(n => {{
  const k = document.createElement("div");
  k.className = "kartu" + (SHOLAT.includes(n) ? "" : " kecil");
  k.id = "k-" + n;
  k.innerHTML = '<div class="n">' + tampilNama(n) + '</div><div class="w">' + D.jadwal[n] + '</div>';
  grid.appendChild(k);
}});
const keMenit = s => {{ const [h,m] = s.split(":").map(Number); return h*60+m; }};
const dua = x => String(x).padStart(2,"0");
function fmt(detik) {{
  const h = Math.floor(detik/3600), m = Math.floor(detik%3600/60), s = detik%60;
  return (h ? dua(h)+":" : "") + dua(m) + ":" + dua(s);
}}
function tick() {{
  const now = new Date(Date.now() + D.zona*3600000);   // jam masjid, tidak tergantung zona perangkat
  const tglNow = now.toISOString().slice(0,10);
  if (tglNow !== D.tanggal) {{                          // ganti hari -> muat ulang jadwal
    try {{ window.parent.location.reload(); }} catch(e) {{ location.reload(); }}
    return;
  }}
  const detikNow = now.getUTCHours()*3600 + now.getUTCMinutes()*60 + now.getUTCSeconds();
  document.getElementById("jam").textContent =
    dua(now.getUTCHours()) + ":" + dua(now.getUTCMinutes()) + ":" + dua(now.getUTCSeconds()) + " " + D.zonaNama;

  const info = document.getElementById("info");
  let label = "", mundur = "", adzan = false, aktif = null;
  // Sedang masa adzan / menunggu iqamah?
  for (const n of SHOLAT) {{
    const mulai = keMenit(D.jadwal[n]) * 60;
    const iq = (Number(D.iqamah[n]) || 0) * 60;
    if (detikNow >= mulai && detikNow < mulai + iq) {{
      adzan = true; aktif = n;
      label = "Telah masuk waktu " + tampilNama(n) + " — Iqamah dalam";
      mundur = fmt(mulai + iq - detikNow);
    }}
  }}
  if (!adzan) {{
    let target = null, nama = null;
    for (const n of SHOLAT) {{
      const t = keMenit(D.jadwal[n]) * 60;
      if (t > detikNow) {{ target = t; nama = n; break; }}
    }}
    if (target === null) {{ target = 86400 + keMenit(D.subuhBesok)*60; nama = "Subuh"; }}
    aktif = nama;
    label = "Menuju waktu " + tampilNama(nama) + (target > 86400 ? " (besok)" : "");
    mundur = "− " + fmt(target - detikNow);
  }}
  info.className = "info" + (adzan ? " adzan" : "");
  document.getElementById("lbl").textContent = label;
  document.getElementById("mundur").textContent = mundur;
  URUT.forEach(n => document.getElementById("k-"+n).classList.toggle("aktif", n === aktif));
}}
tick(); setInterval(tick, 1000);
</script></body></html>
"""


# ============================================================
# HALAMAN
# ============================================================
def halaman_hari_ini(cfg):
    components.html(html_layar(cfg), height=540, scrolling=False)
    st.caption(
        f"Lokasi: {cfg.get('kota') or 'Koordinat manual'} "
        f"({float(cfg['lintang']):.4f}, {float(cfg['bujur']):.4f}) · "
        "Metode Kemenag RI (Subuh 20°, Isya 18°, ihtiyat 2 menit). "
        "Tampilan layar TV: tambahkan **?tampilan=tv** di akhir alamat aplikasi."
    )
    petugas = cfg.get("petugas_jumat") or []
    if petugas:
        hari_ini = sekarang_lokal(int(cfg["zona"])).date()
        akan_datang = [p for p in petugas if str(p.get("tanggal", "")) >= hari_ini.isoformat()]
        if akan_datang:
            st.subheader("🎙️ Petugas Sholat Jum'at")
            st.dataframe(pd.DataFrame(akan_datang[:4]), hide_index=True, use_container_width=True)


def halaman_bulanan(cfg):
    st.header("📅 Jadwal Sholat Bulanan")
    hari_ini = sekarang_lokal(int(cfg["zona"])).date()
    k1, k2 = st.columns(2)
    bulan = k1.selectbox("Bulan", range(1, 13), index=hari_ini.month - 1,
                         format_func=lambda b: BULAN_MASEHI[b - 1])
    tahun = k2.number_input("Tahun", 2000, 2100, hari_ini.year, step=1)

    baris = []
    tgl = date(int(tahun), bulan, 1)
    while tgl.month == bulan:
        j = jadwal_untuk(cfg, tgl)
        baris.append({
            "Tanggal": tgl.strftime("%d-%m-%Y"),
            "Hari": NAMA_HARI[tgl.weekday()],
            "Hijriah": format_hijriah(tgl, int(cfg.get("koreksi_hijriah", 0))),
            **j,
        })
        tgl += timedelta(days=1)
    df = pd.DataFrame(baris)

    def sorot(row):
        warna = "background-color: #d1fae5; font-weight: bold" \
            if row["Tanggal"] == hari_ini.strftime("%d-%m-%Y") else ""
        return [warna] * len(row)

    st.dataframe(df.style.apply(sorot, axis=1), hide_index=True,
                 use_container_width=True, height=35 * (len(df) + 1) + 3)
    st.download_button(
        "⬇️ Unduh jadwal (CSV, bisa dibuka di Excel)",
        df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"jadwal_sholat_{BULAN_MASEHI[bulan - 1]}_{tahun}.csv",
        mime="text/csv",
    )


def halaman_pengaturan(cfg):
    st.header("⚙️ Pengaturan Pengurus")
    pin_benar, pin_bawaan = get_pin_pengurus()

    if not st.session_state.get("login_pengurus"):
        pin = st.text_input("Masukkan PIN pengurus", type="password")
        if st.button("Masuk", type="primary"):
            if pin == pin_benar:
                st.session_state["login_pengurus"] = True
                st.rerun()
            else:
                st.error("PIN salah.")
        if pin_bawaan:
            st.info("PIN bawaan adalah **1234**. Ganti dengan mengisi `PIN_PENGURUS` "
                    "di Secrets Streamlit Cloud.")
        return

    if st.button("Keluar"):
        st.session_state["login_pengurus"] = False
        st.rerun()

    tab1, tab2, tab3, tab4 = st.tabs(
        ["🕌 Masjid & Lokasi", "⏱️ Koreksi & Iqamah", "📢 Pengumuman", "🎙️ Petugas Jum'at"]
    )

    with tab1:
        with st.form("form_lokasi"):
            nama = st.text_input("Nama masjid", cfg["nama_masjid"])
            alamat = st.text_input("Alamat", cfg.get("alamat", ""))
            pilihan_kota = ["(Koordinat manual)"] + list(KOTA)
            idx = pilihan_kota.index(cfg["kota"]) if cfg.get("kota") in KOTA else 0
            kota = st.selectbox("Kota terdekat", pilihan_kota, index=idx,
                                help="Pilih kota, ATAU pilih 'Koordinat manual' lalu isi "
                                     "koordinat masjid dari Google Maps agar lebih tepat.")
            c1, c2 = st.columns(2)
            lintang = c1.number_input("Lintang (latitude)", -90.0, 90.0,
                                      float(cfg["lintang"]), format="%.6f")
            bujur = c2.number_input("Bujur (longitude)", -180.0, 180.0,
                                    float(cfg["bujur"]), format="%.6f")
            c3, c4 = st.columns(2)
            label_zona = [k for k, v in ZONA_WAKTU.items() if v == int(cfg["zona"])]
            zona = c3.selectbox("Zona waktu", list(ZONA_WAKTU),
                                index=list(ZONA_WAKTU).index(label_zona[0]) if label_zona else 0)
            tinggi = c4.number_input("Ketinggian lokasi (meter dpl)", 0, 5000,
                                     int(cfg.get("ketinggian", 0)))
            st.caption("Cara ambil koordinat: buka Google Maps → tekan lama di lokasi "
                       "masjid → salin angka seperti `-6.175400, 106.827200`.")
            if st.form_submit_button("💾 Simpan", type="primary"):
                cfg["nama_masjid"] = nama.strip() or "Masjid Darussalam"
                cfg["alamat"] = alamat.strip()
                if kota in KOTA:
                    lat_k, lon_k, zona_k = KOTA[kota]
                    # Jika koordinat belum diubah manual, pakai koordinat kota.
                    if (round(lintang, 4), round(bujur, 4)) == (round(float(cfg["lintang"]), 4),
                                                                round(float(cfg["bujur"]), 4)):
                        lintang, bujur = lat_k, lon_k
                        zona = [k for k, v in ZONA_WAKTU.items() if v == zona_k][0]
                    cfg["kota"] = kota
                else:
                    cfg["kota"] = ""
                cfg["lintang"], cfg["bujur"] = float(lintang), float(bujur)
                cfg["zona"], cfg["ketinggian"] = ZONA_WAKTU[zona], int(tinggi)
                simpan_pengaturan(cfg)
                st.success("Tersimpan.")
                st.rerun()

    with tab2:
        with st.form("form_koreksi"):
            st.markdown("**Koreksi waktu (menit)** — untuk menyamakan dengan jadwal "
                        "resmi Kemenag/BIMAS setempat. Isi negatif untuk memajukan.")
            kolom = st.columns(4)
            koreksi = {}
            for i, n in enumerate(NAMA_WAKTU):
                koreksi[n] = kolom[i % 4].number_input(
                    n, -30, 30, int(cfg["koreksi"].get(n, 0)), key=f"kor_{n}")
            st.markdown("**Jeda adzan ke iqamah (menit)**")
            kolom = st.columns(5)
            iqamah = {}
            for i, n in enumerate(WAKTU_SHOLAT):
                iqamah[n] = kolom[i].number_input(
                    n, 0, 60, int(cfg["iqamah"].get(n, 10)), key=f"iq_{n}")
            kh = st.number_input("Koreksi tanggal Hijriah (hari)", -3, 3,
                                 int(cfg.get("koreksi_hijriah", 0)),
                                 help="Sesuaikan dengan hasil sidang isbat bila tanggal berbeda.")
            if st.form_submit_button("💾 Simpan", type="primary"):
                cfg["koreksi"], cfg["iqamah"], cfg["koreksi_hijriah"] = koreksi, iqamah, int(kh)
                simpan_pengaturan(cfg)
                st.success("Tersimpan.")
                st.rerun()

    with tab3:
        with st.form("form_pengumuman"):
            teks = st.text_area("Teks berjalan di layar", cfg.get("pengumuman", ""), height=120)
            if st.form_submit_button("💾 Simpan", type="primary"):
                cfg["pengumuman"] = teks.strip()
                simpan_pengaturan(cfg)
                st.success("Tersimpan.")
                st.rerun()

    with tab4:
        st.caption("Tambah baris dengan tombol ➕ di bawah tabel. Tanggal format YYYY-MM-DD.")
        df = pd.DataFrame(cfg.get("petugas_jumat") or [],
                          columns=["tanggal", "khatib", "imam", "muadzin"])
        hasil = st.data_editor(df, num_rows="dynamic", hide_index=True,
                               use_container_width=True, key="editor_jumat")
        if st.button("💾 Simpan petugas", type="primary"):
            hasil = hasil.fillna("").astype(str)
            hasil = hasil[hasil["tanggal"].str.strip() != ""].sort_values("tanggal")
            cfg["petugas_jumat"] = hasil.to_dict("records")
            simpan_pengaturan(cfg)
            st.success("Tersimpan.")
            st.rerun()

    st.divider()
    st.download_button(
        "⬇️ Cadangkan pengaturan (JSON)",
        json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name="pengaturan_masjid.json", mime="application/json",
    )
    unggah = st.file_uploader("Pulihkan dari file cadangan", type="json")
    if unggah is not None and st.button("Pulihkan"):
        try:
            simpan_pengaturan(json.loads(unggah.read().decode("utf-8")))
            st.success("Pengaturan dipulihkan.")
            st.rerun()
        except Exception as exc:
            st.error(f"File tidak valid: {exc}")


# ============================================================
# MAIN
# ============================================================
mode_tv = st.query_params.get("tampilan", "") == "tv"

st.set_page_config(
    page_title="Jadwal Sholat Masjid Darussalam",
    page_icon="🕌",
    layout="wide",
    initial_sidebar_state="collapsed" if mode_tv else "auto",
)
cfg = muat_pengaturan()

if mode_tv:
    st.markdown(
        """<style>
        header, footer, [data-testid="stSidebar"], [data-testid="stToolbar"],
        [data-testid="collapsedControl"] { display: none !important; }
        .block-container { padding: 0.5rem !important; max-width: 100% !important; }
        </style>""",
        unsafe_allow_html=True,
    )
    components.html(html_layar(cfg, tinggi_penuh=True), height=1000, scrolling=False)
    st.stop()

with st.sidebar:
    st.title(f"🕌 {cfg['nama_masjid']}")
    menu = st.radio("Menu", ["🕰️ Jadwal Hari Ini", "📅 Jadwal Bulanan", "⚙️ Pengaturan Pengurus"],
                    label_visibility="collapsed")

if menu.startswith("🕰️"):
    halaman_hari_ini(cfg)
elif menu.startswith("📅"):
    halaman_bulanan(cfg)
else:
    halaman_pengaturan(cfg)
