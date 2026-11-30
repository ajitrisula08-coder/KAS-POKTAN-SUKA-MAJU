"""Sistem Kas POKTAN SUKA MAJU — Streamlit + Google Sheets.

Catatan keamanan data:
* Data dibaca dari Google Sheets lalu HANYA baris yang diubah pengguna yang
  berbeda saat ditulis kembali. Nilai lain ditulis persis seperti dibaca.
* Sebelum menyimpan, aplikasi membaca ulang worksheet. Bila isinya sudah
  berubah (misalnya diubah pengurus lain), penyimpanan dibatalkan.
* Data musim arsip hanya bisa dilihat, tidak bisa diubah.
"""

import hmac
import os
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_gsheets import GSheetsConnection

import kas_theme as theme
from kas_core import (
    BIAYA_UNIT, COLS_LOG, KATEGORI_PEMASUKAN, KATEGORI_PENGELUARAN, KATEGORI_TERLINDUNG,
    SCHEMAS, UNIT_USAHA, all_musim, angka_setting, append_row, buku_kas, clean_id,
    daftar_nama, find_row, format_rp, frames_equal, get_setting, hitung_ringkasan,
    kredit_view, laba_unit, next_id, non_numeric_mask, norm_nama, pestisida_view,
    piutang_lintas_musim, prepare_raw, rapikan_nama, rekap_anggota, ringkasan_wa,
    saldo_awal_musim, tampilan, to_number, upsert_settings,
)
from kas_export import excel_cadangan, excel_laporan, pdf_laporan

# ============================================================
# KONFIGURASI
# ============================================================
DEFAULT_SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/1WrnS3pFzkIzIF8ekYGo1fHtMLfJ7QSEPYprJrdhdy48/edit?usp=drive_web"
)
DEFAULT_MUSIM = "APRIL 2027 (Musim Gadu)"
DEFAULT_SALDO_AWAL = 233235079
NAMA_POKTAN = "POKTAN SUKA MAJU"
MAKS_SALAH_PIN = 5
KUNCI_PIN_DETIK = 300
APP_VERSION = "2.0"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def secret(key, default=None):
    try:
        value = st.secrets.get(key, None)
    except Exception:
        value = None
    if value is None or str(value).strip() == "":
        value = os.getenv(key, default)
    return value


SPREADSHEET_URL = secret("SPREADSHEET_URL", DEFAULT_SPREADSHEET_URL)

st.set_page_config(page_title="Sistem Kas POKTAN SUKA MAJU", page_icon="🌾", layout="wide")
theme.apply(st)
theme.register_plotly_template()

WIDE = {"width": "stretch"}


def tanggal_hari_ini():
    return pd.Timestamp.now(tz="Asia/Jakarta").date()


def flash(msg, kind="success"):
    st.session_state["_flash"] = (kind, msg)


def show_flash():
    item = st.session_state.pop("_flash", None)
    if item:
        kind, msg = item
        getattr(st, kind, st.info)(msg)


def tabel(df, **kwargs):
    if df is None or df.empty:
        st.caption("— tidak ada data —")
        return
    st.dataframe(tampilan(df, **kwargs), hide_index=True, **WIDE)


def nama_file(prefix, musim):
    return f"{prefix}_{musim}".replace(" ", "_").replace("/", "-")


# ============================================================
# GOOGLE SHEETS
# ============================================================
try:
    conn = st.connection("gsheets", type=GSheetsConnection)
except Exception as exc:
    st.error(f"Koneksi Google Sheets tidak dapat dibuat: {exc}")
    st.stop()


def read_sheet(name, ttl):
    return conn.read(spreadsheet=SPREADSHEET_URL, worksheet=name, ttl=ttl)


def load_all(ttl):
    pristine, raw = {}, {}
    for name in SCHEMAS:
        try:
            df = read_sheet(name, ttl)
        except Exception as exc:
            st.error(
                f"Gagal membaca worksheet **{name}**. Periksa nama worksheet, koneksi, "
                f"dan izin Google Sheets. Detail teknis: {exc}"
            )
            st.stop()
        df = df.copy() if df is not None else pd.DataFrame()
        pristine[name] = df.copy()
        prepared, missing = prepare_raw(name, df)
        if missing:
            st.error(
                f"Struktur worksheet **{name}** tidak sesuai. Kolom yang tidak ditemukan: "
                f"{', '.join(missing)}. Periksa nama header pada baris pertama Google Sheets."
            )
            st.stop()
        raw[name] = prepared
    return pristine, raw


# Pengurus selalu membaca data terbaru; anggota memakai cache singkat agar hemat kuota.
_ttl = 0 if st.session_state.get("is_admin") else 30
PRISTINE, RAW = load_all(_ttl)


def tulis_log(aksi, detail, musim):
    """Catat aktivitas ke worksheet 'log' bila tersedia (opsional)."""
    try:
        log = read_sheet("log", 0)
        log = log.copy() if log is not None and len(log.columns) else pd.DataFrame(columns=COLS_LOG)
        for col in COLS_LOG:
            if col not in log.columns:
                log[col] = pd.Series(dtype=object)
        row = {
            "waktu": pd.Timestamp.now(tz="Asia/Jakarta").strftime("%Y-%m-%d %H:%M:%S"),
            "musim": musim, "aksi": aksi, "detail": detail,
        }
        log = append_row(log, row)
        conn.update(spreadsheet=SPREADSHEET_URL, worksheet="log", data=log.reset_index(drop=True))
        return True
    except Exception:
        return False


def simpan(updates: dict, aksi: str, detail: str, pesan: str) -> bool:
    """Simpan beberapa worksheet dengan pemeriksaan perubahan & pemulihan."""
    if not st.session_state.get("is_admin"):
        st.error("Hanya pengurus yang dapat menyimpan data.")
        return False

    # 1) Pastikan data di Sheets belum diubah orang lain sejak halaman dibuka.
    for name in updates:
        try:
            fresh = read_sheet(name, 0)
        except Exception as exc:
            st.error(f"Gagal memeriksa worksheet {name}: {exc}")
            return False
        fresh = fresh.copy() if fresh is not None else pd.DataFrame()
        if not frames_equal(fresh, PRISTINE[name]):
            st.cache_data.clear()
            st.error(
                f"Data pada worksheet **{name}** sudah berubah sejak halaman dibuka "
                "(kemungkinan diubah pengurus lain). Penyimpanan DIBATALKAN agar data tidak "
                "tertimpa. Tekan tombol 🔄 Muat Ulang Data lalu ulangi input Anda."
            )
            return False

    # 2) Tulis, dengan upaya pemulihan bila salah satu gagal.
    attempted = []
    try:
        for name, frame in updates.items():
            attempted.append(name)
            conn.update(spreadsheet=SPREADSHEET_URL, worksheet=name, data=frame.reset_index(drop=True))
    except Exception as exc:
        rollback_errors = []
        for name in reversed(attempted):
            try:
                conn.update(spreadsheet=SPREADSHEET_URL, worksheet=name,
                            data=PRISTINE[name].reset_index(drop=True))
            except Exception as rb_exc:
                rollback_errors.append(f"{name}: {rb_exc}")
        st.error(f"Penyimpanan gagal: {exc}. Periksa Google Sheets sebelum mencoba lagi.")
        if rollback_errors:
            st.warning(
                "Pemulihan otomatis sebagian worksheet juga gagal: " + "; ".join(rollback_errors)
                + ". Gunakan file cadangan (menu Pengaturan & Cadangan) untuk memeriksa."
            )
        return False

    tulis_log(aksi, detail, musim_aktif)
    st.cache_data.clear()
    flash(pesan)
    return True


def set_cell(df, idx, col, value):
    if df[col].dtype != object:
        df[col] = df[col].astype(object)
    df.at[idx, col] = value


# ============================================================
# MUSIM
# ============================================================
musim_aktif = get_setting(RAW["settings"], "musim_aktif", DEFAULT_MUSIM)
daftar_musim = all_musim(RAW, musim_aktif)

# ============================================================
# SIDEBAR
# ============================================================
logo_dir = Path(__file__).resolve().parent
for fn in ["logo.png", "logo.jpg", "logo.jpeg", "Logo.png", "LOGO.PNG"]:
    if (logo_dir / fn).exists():
        st.sidebar.image(str(logo_dir / fn), width=120)
        break
st.sidebar.title("POKTAN SUKA MAJU")
st.sidebar.caption("⚡ Sistem Kas & Unit Usaha · Google Sheets")

musim_laporan = st.sidebar.selectbox("🗓️ Musim laporan", daftar_musim, index=0)
is_arsip = musim_laporan != musim_aktif
if is_arsip:
    st.sidebar.warning(f"📜 Arsip: **{musim_laporan}** (hanya lihat)")
else:
    st.sidebar.info(f"📍 Musim aktif: **{musim_laporan}**")

st.sidebar.markdown("---")
PIN_PENGURUS = secret("PIN_PENGURUS", None)
mode = st.sidebar.radio("👤 Hak akses", ["👁️ Anggota", "🔐 Pengurus"], horizontal=True)
is_admin = False
if mode == "🔐 Pengurus":
    if not PIN_PENGURUS or str(PIN_PENGURUS).strip() == "":
        st.sidebar.error(
            "PIN pengurus belum diatur. Tambahkan `PIN_PENGURUS` di menu **Settings → Secrets** "
            "Streamlit Cloud (lihat README)."
        )
    else:
        kunci_sampai = st.session_state.get("pin_lock_until", 0)
        if time.time() < kunci_sampai:
            sisa_detik = int(kunci_sampai - time.time())
            st.sidebar.error(f"Terlalu banyak PIN salah. Coba lagi dalam {sisa_detik // 60 + 1} menit.")
        elif st.session_state.get("is_admin"):
            is_admin = True
        else:
            with st.sidebar.form("form_pin", clear_on_submit=True):
                pin_input = st.text_input("PIN pengurus", type="password")
                masuk = st.form_submit_button("Masuk", **WIDE)
            if masuk:
                if hmac.compare_digest(str(pin_input), str(PIN_PENGURUS)):
                    st.session_state["pin_fail"] = 0
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    gagal = st.session_state.get("pin_fail", 0) + 1
                    st.session_state["pin_fail"] = gagal
                    time.sleep(1)
                    if gagal >= MAKS_SALAH_PIN:
                        st.session_state["pin_lock_until"] = time.time() + KUNCI_PIN_DETIK
                        st.session_state["pin_fail"] = 0
                        st.sidebar.error("PIN salah 5 kali. Akses dikunci 5 menit.")
                    else:
                        st.sidebar.error(f"PIN salah ({gagal}/{MAKS_SALAH_PIN}).")
if is_admin:
    st.sidebar.success("✅ Akses pengurus aktif")
    if st.sidebar.button("Keluar dari mode pengurus", **WIDE):
        st.session_state["is_admin"] = False
        st.rerun()
else:
    st.session_state["is_admin"] = False

bisa_edit = is_admin and not is_arsip

st.sidebar.markdown("---")
MENU = [
    "📊 Dasbor Utama",
    "📒 Buku Kas",
    "🚜 Unit Combine",
    "⚙️ Unit Rotavator",
    "🔥 Unit Oven",
    "🧪 Pestisida & Kios",
    "💳 Kredit & Cicilan",
    "👥 Rekap Anggota",
    "💸 Pengeluaran",
    "✍️ Input & Koreksi Transaksi",
    "🔴 Tutup Buku Musim",
    "🛠️ Pengaturan & Cadangan",
]
menu = st.sidebar.radio("Menu", MENU, label_visibility="collapsed")

if st.sidebar.button("🔄 Muat Ulang Data", **WIDE):
    st.cache_data.clear()
    st.rerun()

# ============================================================
# PERHITUNGAN
# ============================================================
saldo_awal = saldo_awal_musim(RAW["settings"], musim_laporan, DEFAULT_SALDO_AWAL)
R = hitung_ringkasan(RAW, musim_laporan, saldo_awal)
PST_LAIN, KRD_LAIN = piutang_lintas_musim(RAW, musim_laporan)
NAMA_ANGGOTA = daftar_nama(RAW)

badges = [(f"MUSIM · {musim_laporan}", "amber" if is_arsip else "")]
badges.append(("PENGURUS" if is_admin else "ANGGOTA", "green" if is_admin else ""))
if is_arsip:
    badges.append(("ARSIP · TERKUNCI", "red"))

show_flash()


def pilih_nama(label_prefix, key):
    """Pilih nama dari daftar atau ketik nama baru (di dalam form)."""
    pilihan = st.selectbox(f"{label_prefix} (dari daftar)", ["—"] + NAMA_ANGGOTA, key=f"{key}_sel")
    baru = st.text_input("…atau ketik nama baru", key=f"{key}_new")
    nama = rapikan_nama(baru) if baru.strip() else ("" if pilihan == "—" else pilihan)
    # Samakan ejaan dengan nama terdaftar bila hanya beda huruf besar/spasi.
    for terdaftar in NAMA_ANGGOTA:
        if nama and norm_nama(terdaftar) == norm_nama(nama):
            return terdaftar
    return nama


def input_tanggal(key):
    return st.date_input("Tanggal", value=tanggal_hari_ini(), format="DD/MM/YYYY", key=key)


def info_arsip():
    if is_admin and is_arsip:
        st.info("📜 Musim arsip terkunci. Pilih musim aktif untuk menambah atau mengubah data.")
    elif not is_admin:
        st.caption("🔐 Masuk sebagai pengurus untuk menambah atau mengubah data.")


# ============================================================
# DASBOR
# ============================================================
if menu == "📊 Dasbor Utama":
    theme.hero(st, "KAS // DASHBOARD", f"Kas {NAMA_POKTAN}",
               "Ringkasan keuangan & unit usaha kelompok tani", badges)
    theme.saldo_card(st, "SALDO AKHIR KAS", format_rp(R.saldo_akhir), minus=R.saldo_akhir < 0)

    c1, c2, c3 = st.columns(3)
    c1.metric("Saldo Awal Musim", format_rp(R.saldo_awal))
    c2.metric("Total Pemasukan", format_rp(R.total_pemasukan))
    c3.metric("Total Pengeluaran", format_rp(R.total_pengeluaran))
    d1, d2, d3 = st.columns(3)
    d1.metric("Sisa Tagihan Pestisida", format_rp(R.sisa_pestisida))
    d2.metric("Sisa Piutang Kredit", format_rp(R.sisa_piutang))
    lain = float(PST_LAIN["sisa_tagihan"].sum() if not PST_LAIN.empty else 0) + float(
        KRD_LAIN["SISA_PIUTANG"].sum() if not KRD_LAIN.empty else 0)
    d3.metric("Piutang Musim Lain", format_rp(lain),
              help="Tagihan pestisida & kredit dari musim lain yang belum lunas.")

    # Kualitas data: sel angka yang berisi teks (dihitung 0, sama seperti versi lama).
    masalah = []
    for name, cols in {"transaksi": ["jumlah"], "pestisida": ["jumlah_tagihan", "jumlah_bayar"],
                       "kredit": ["harga_total", "dp", "angsuran_masuk"]}.items():
        df = RAW[name]
        if df.empty:
            continue
        for col in cols:
            n = int(non_numeric_mask(df[col]).sum())
            if n:
                masalah.append(f"{name}.{col}: {n} sel")
    if masalah:
        st.warning(
            "⚠️ Ada sel angka yang berisi teks sehingga dihitung Rp 0: " + ", ".join(masalah)
            + ". Periksa di Google Sheets (data tidak diubah oleh aplikasi)."
        )

    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Pemasukan per Kategori")
        if not R.pemasukan.empty:
            dfc = R.pemasukan.groupby("kategori")["jumlah"].sum().reset_index()
            dfc = dfc[dfc["jumlah"] > 0]
            if not dfc.empty:
                fig = px.pie(dfc, values="jumlah", names="kategori", hole=0.55)
                fig.update_traces(textinfo="percent+label")
                st.plotly_chart(fig, **WIDE)
            else:
                st.info("Belum ada pemasukan positif.")
        else:
            st.info("Belum ada transaksi pemasukan pada musim ini.")
    with g2:
        st.subheader("Ringkasan Kas (Juta Rp)")
        dfb = pd.DataFrame({
            "Kategori": ["Saldo Awal", "Pemasukan", "Pengeluaran", "Saldo Akhir"],
            "Jumlah": [R.saldo_awal / 1e6, R.total_pemasukan / 1e6,
                       R.total_pengeluaran / 1e6, R.saldo_akhir / 1e6],
        })
        fig = px.bar(dfb, x="Kategori", y="Jumlah", text="Jumlah", color="Kategori")
        fig.update_traces(texttemplate="%{text:,.1f} Jt", textposition="outside")
        fig.update_layout(showlegend=False, yaxis_title="Juta Rupiah")
        st.plotly_chart(fig, **WIDE)

    buku = buku_kas(R)
    buku_tgl = buku.dropna(subset=["_tgl"]) if not buku.empty else buku
    if not buku_tgl.empty:
        st.subheader("Pergerakan Saldo Kas")
        harian = buku_tgl.groupby("_tgl")["saldo"].last().reset_index()
        fig = px.area(harian, x="_tgl", y="saldo")
        fig.update_traces(line_color="#22d3ee", fillcolor="rgba(34,211,238,0.12)")
        fig.update_layout(xaxis_title="", yaxis_title="Saldo (Rp)")
        st.plotly_chart(fig, **WIDE)

    st.subheader("Laba per Unit Usaha")
    cols = st.columns(len(UNIT_USAHA))
    for col, unit in zip(cols, UNIT_USAHA):
        lu = laba_unit(R, unit)
        col.metric(unit, format_rp(lu["laba"]),
                   help=f"Pendapatan {format_rp(lu['pendapatan'])} − biaya unit {format_rp(lu['biaya'])}")
    st.caption("Laba unit = pemasukan unit − pengeluaran berkategori unit (mis. 'Combine - Bahan Bakar'). "
               "Pengeluaran umum tidak dibebankan ke unit.")

    st.subheader(f"Rekap Pemasukan · {musim_laporan}")
    rekap = pd.DataFrame({
        "Sumber Pemasukan": ["Combine", "Rotavator", "Pestisida", "Oven",
                             "Kredit Barang dan Cicilan", "Pemasukan Kategori Lain",
                             "TOTAL PEMASUKAN KAS"],
        "Nilai Total": [format_rp(R.per_kategori["Combine"]), format_rp(R.per_kategori["Rotavator"]),
                        format_rp(R.per_kategori["Pestisida"]), format_rp(R.per_kategori["Oven"]),
                        format_rp(R.kredit_masuk), format_rp(R.pemasukan_lain),
                        format_rp(R.total_pemasukan)],
    })
    st.dataframe(rekap, hide_index=True, **WIDE)

    st.subheader("Bagikan & Unduh Laporan")
    b1, b2, b3 = st.columns(3)
    b1.link_button("💬 Kirim ringkasan ke WhatsApp",
                   "https://wa.me/?text=" + quote(ringkasan_wa(R, NAMA_POKTAN)), **WIDE)
    b2.download_button("📥 Unduh Excel", excel_laporan(R), nama_file("Laporan_Kas", musim_laporan) + ".xlsx",
                       XLSX, **WIDE)
    try:
        b3.download_button("📄 Unduh PDF", pdf_laporan(R, NAMA_POKTAN),
                           nama_file("Laporan_Kas", musim_laporan) + ".pdf", "application/pdf", **WIDE)
    except Exception as exc:  # pragma: no cover
        b3.caption(f"PDF tidak tersedia: {exc}")


# ============================================================
# BUKU KAS
# ============================================================
elif menu == "📒 Buku Kas":
    theme.hero(st, "KAS // LEDGER", "Buku Kas", "Semua transaksi musim beserta saldo berjalan", badges)
    buku = buku_kas(R)
    if buku.empty:
        st.info("Belum ada transaksi pada musim ini.")
    else:
        f1, f2, f3 = st.columns([1, 1, 2])
        jenis_f = f1.multiselect("Jenis", ["Pemasukan", "Pengeluaran"], default=["Pemasukan", "Pengeluaran"])
        kat_f = f2.multiselect("Kategori", sorted(buku["kategori"].unique().tolist()))
        cari = f3.text_input("🔍 Cari keterangan")
        tgl_valid = buku["_tgl"].dropna()
        rentang = None
        if not tgl_valid.empty:
            rentang = st.date_input(
                "Rentang tanggal", value=(tgl_valid.min().date(), tgl_valid.max().date()),
                format="DD/MM/YYYY",
            )
        view = buku[buku["jenis"].isin(jenis_f)]
        if kat_f:
            view = view[view["kategori"].isin(kat_f)]
        if cari.strip():
            view = view[view["keterangan"].astype(str).str.contains(cari.strip(), case=False, regex=False)]
        if isinstance(rentang, tuple) and len(rentang) == 2:
            a, b = pd.Timestamp(rentang[0]), pd.Timestamp(rentang[1])
            view = view[view["_tgl"].isna() | ((view["_tgl"] >= a) & (view["_tgl"] <= b))]
        m1, m2, m3 = st.columns(3)
        m1.metric("Pemasukan (terfilter)", format_rp(view["masuk"].sum()))
        m2.metric("Pengeluaran (terfilter)", format_rp(view["keluar"].sum()))
        m3.metric("Jumlah transaksi", f"{len(view)}")
        tabel(view[["id", "tanggal", "jenis", "kategori", "keterangan", "masuk", "keluar", "saldo"]],
              uang=["masuk", "keluar", "saldo"],
              ganti={"id": "ID", "tanggal": "Tanggal", "jenis": "Jenis", "kategori": "Kategori",
                     "keterangan": "Keterangan", "masuk": "Masuk", "keluar": "Keluar", "saldo": "Saldo"})
        st.caption("Saldo berjalan dihitung dari seluruh transaksi musim (bukan hanya yang terfilter). "
                   "Transaksi tanpa tanggal ditaruh paling atas.")
        st.download_button("📥 Unduh laporan Excel", excel_laporan(R),
                           nama_file("Buku_Kas", musim_laporan) + ".xlsx", XLSX)


# ============================================================
# UNIT USAHA (Combine / Rotavator / Oven)
# ============================================================
elif menu in ("🚜 Unit Combine", "⚙️ Unit Rotavator", "🔥 Unit Oven"):
    unit = {"🚜 Unit Combine": "Combine", "⚙️ Unit Rotavator": "Rotavator", "🔥 Unit Oven": "Oven"}[menu]
    sub = {"Combine": "Jasa panen combine harvester", "Rotavator": "Jasa pengolahan lahan",
           "Oven": "Jasa pengeringan gabah"}[unit]
    theme.hero(st, f"UNIT // {unit.upper()}", f"Unit {unit}", sub, badges)
    lu = laba_unit(R, unit)
    m1, m2, m3 = st.columns(3)
    m1.metric("Pendapatan", format_rp(lu["pendapatan"]))
    m2.metric("Biaya Unit", format_rp(lu["biaya"]))
    m3.metric("Laba Unit", format_rp(lu["laba"]))

    t1, t2 = st.tabs(["📈 Pendapatan", "🧾 Biaya"])
    with t1:
        rows = R.pemasukan[R.pemasukan["kategori"] == unit] if not R.pemasukan.empty else pd.DataFrame()
        tabel(rows, uang=["jumlah"], buang=["musim"])
    with t2:
        tabel(lu["rows_biaya"], uang=["jumlah"], buang=["musim"])

    if bisa_edit:
        st.markdown("---")
        a, b = st.columns(2)
        with a:
            st.subheader(f"➕ Catat Pendapatan {unit}")
            with st.form(f"form_masuk_{unit}", clear_on_submit=True):
                tgl = input_tanggal(f"tgl_masuk_{unit}")
                ket = st.text_input("Keterangan (mis. nama petani, luas lahan)")
                jml = st.number_input("Jumlah (Rp)", min_value=1, step=50000, value=50000)
                ok = st.form_submit_button("Simpan Pendapatan")
            if ok:
                if not ket.strip():
                    st.error("Keterangan wajib diisi.")
                else:
                    row = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                           "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": "Pemasukan",
                           "kategori": unit, "keterangan": ket.strip(), "jumlah": int(jml)}
                    if simpan({"transaksi": append_row(RAW["transaksi"], row)}, "tambah pemasukan",
                              f"{unit} {ket.strip()} {format_rp(jml)}", "Pendapatan tersimpan."):
                        st.rerun()
        with b:
            st.subheader(f"➖ Catat Biaya {unit}")
            with st.form(f"form_biaya_{unit}", clear_on_submit=True):
                tgl = input_tanggal(f"tgl_biaya_{unit}")
                jenis_biaya = st.selectbox("Jenis biaya", BIAYA_UNIT)
                ket = st.text_input("Keterangan biaya")
                jml = st.number_input("Jumlah (Rp)", min_value=1, step=50000, value=50000, key=f"jml_b_{unit}")
                ok = st.form_submit_button("Simpan Biaya")
            if ok:
                if not ket.strip():
                    st.error("Keterangan wajib diisi.")
                else:
                    row = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                           "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": "Pengeluaran",
                           "kategori": f"{unit} - {jenis_biaya}", "keterangan": ket.strip(),
                           "jumlah": int(jml)}
                    if simpan({"transaksi": append_row(RAW["transaksi"], row)}, "tambah pengeluaran",
                              f"{unit} - {jenis_biaya} {ket.strip()} {format_rp(jml)}", "Biaya tersimpan."):
                        st.rerun()
    else:
        info_arsip()


# ============================================================
# PESTISIDA
# ============================================================
elif menu == "🧪 Pestisida & Kios":
    theme.hero(st, "UNIT // PESTISIDA", "Pestisida & Kios", "Tagihan dan pembayaran anggota", badges)
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Tagihan", format_rp(R.tagihan_pestisida))
    m2.metric("Total Dibayar", format_rp(R.bayar_pestisida))
    m3.metric("Sisa Tagihan", format_rp(R.sisa_pestisida))

    t1, t2, t3 = st.tabs(["📋 Tagihan Musim Ini", "⏳ Belum Lunas Musim Lain", "📜 Riwayat Pembayaran"])
    with t1:
        tabel(R.pestisida, uang=["jumlah_tagihan", "jumlah_bayar", "sisa_tagihan"], buang=["musim"],
              ganti={"jumlah_tagihan": "Jumlah Tagihan", "jumlah_bayar": "Jumlah Dibayar",
                     "sisa_tagihan": "Sisa Tagihan"})
    with t2:
        tabel(PST_LAIN, uang=["jumlah_tagihan", "jumlah_bayar", "sisa_tagihan"])
    with t3:
        rows = R.pemasukan[R.pemasukan["kategori"] == "Pestisida"] if not R.pemasukan.empty else pd.DataFrame()
        tabel(rows, uang=["jumlah"], buang=["musim"])

    if bisa_edit:
        st.markdown("---")
        a, b = st.columns(2)
        with a:
            st.subheader("➕ Tambah Tagihan")
            with st.form("form_add_pestisida", clear_on_submit=True):
                nama_p = pilih_nama("Nama anggota", "pst_add")
                tagihan_p = st.number_input("Jumlah tagihan (Rp)", min_value=1, step=50000, value=50000)
                ok = st.form_submit_button("Simpan Tagihan")
            if ok:
                if not nama_p:
                    st.error("Nama anggota wajib diisi.")
                else:
                    nid = next_id(RAW["pestisida"])
                    row = {"id": nid, "musim": musim_aktif, "no": nid, "nama": nama_p,
                           "jumlah_tagihan": int(tagihan_p), "jumlah_bayar": 0, "status": "Belum Lunas"}
                    if simpan({"pestisida": append_row(RAW["pestisida"], row)}, "tambah tagihan pestisida",
                              f"{nama_p} {format_rp(tagihan_p)}", "Tagihan pestisida ditambahkan."):
                        st.rerun()

        with b:
            st.subheader("💰 Catat Pembayaran")
            semua = pestisida_view(RAW["pestisida"])
            belum = semua[semua["sisa_tagihan"] > 0] if not semua.empty else semua
            if belum.empty:
                st.info("Tidak ada tagihan yang belum lunas.")
            else:
                label = {
                    r["id"]: f"{clean_id(r['id'])} · {r['nama']} · sisa {format_rp(r['sisa_tagihan'])}"
                    + ("" if str(r["musim"]) == musim_aktif else f" · musim {r['musim']}")
                    for _, r in belum.iterrows() if pd.notna(pd.to_numeric(r["id"], errors="coerce"))
                }
                pid = st.selectbox("Pilih tagihan", list(label), format_func=lambda x: label[x], key="pst_pay_sel")
                sel = belum[pd.to_numeric(belum["id"], errors="coerce") == float(pid)].iloc[0]
                sisa = float(sel["sisa_tagihan"])
                with st.form("form_bayar_pestisida", clear_on_submit=True):
                    tgl = input_tanggal("tgl_pst_pay")
                    nominal = st.number_input("Nominal pembayaran (Rp)", min_value=1,
                                              max_value=max(1, int(round(sisa))),
                                              value=max(1, int(round(sisa))), step=50000,
                                              key=f"pst_nom_{pid}")
                    ket = st.text_input("Keterangan", value="Pembayaran tagihan pestisida")
                    ok = st.form_submit_button("Simpan Pembayaran")
                if ok:
                    idx_list = find_row(RAW["pestisida"], pid)
                    if len(idx_list) != 1:
                        st.error("ID tagihan tidak unik/tidak ditemukan. Periksa worksheet pestisida.")
                    elif nominal > sisa + 0.5:
                        st.error("Pembayaran melebihi sisa tagihan.")
                    else:
                        idx = idx_list[0]
                        pst_new = RAW["pestisida"].copy(deep=True)
                        sesudah = to_number(pst_new.at[idx, "jumlah_bayar"]) + float(nominal)
                        set_cell(pst_new, idx, "jumlah_bayar", sesudah)
                        set_cell(pst_new, idx, "status",
                                 "Lunas" if sesudah >= to_number(pst_new.at[idx, "jumlah_tagihan"]) else "Belum Lunas")
                        catatan = "" if str(sel["musim"]) == musim_aktif else f" (tagihan musim {sel['musim']})"
                        trow = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                                "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": "Pemasukan",
                                "kategori": "Pestisida",
                                "keterangan": f"{ket.strip() or 'Pembayaran pestisida'} - {sel['nama']}{catatan}",
                                "jumlah": int(nominal)}
                        if simpan({"pestisida": pst_new, "transaksi": append_row(RAW["transaksi"], trow)},
                                  "bayar pestisida", f"{sel['nama']} {format_rp(nominal)}{catatan}",
                                  "Pembayaran pestisida dicatat."):
                            st.rerun()

        with st.expander("✏️ Koreksi / hapus tagihan (musim aktif)"):
            cur = R.pestisida
            lbl = {r["id"]: f"{clean_id(r['id'])} · {r['nama']} · {format_rp(r['jumlah_tagihan'])}"
                   for _, r in cur.iterrows() if pd.notna(pd.to_numeric(r["id"], errors="coerce"))}
            if not lbl:
                st.caption("Belum ada tagihan.")
            else:
                eid = st.selectbox("Pilih tagihan", list(lbl), format_func=lambda x: lbl[x], key="pst_edit_sel")
                row = cur[pd.to_numeric(cur["id"], errors="coerce") == float(eid)].iloc[0]
                dibayar = float(row["jumlah_bayar"])
                with st.form("form_edit_pst"):
                    nama_e = st.text_input("Nama", value=str(row["nama"]), key=f"pst_en_{eid}")
                    tag_e = st.number_input("Jumlah tagihan (Rp)", min_value=max(1, int(dibayar)),
                                            value=max(int(row["jumlah_tagihan"]), max(1, int(dibayar))),
                                            step=50000, key=f"pst_et_{eid}")
                    hapus = st.checkbox("Hapus tagihan ini", key=f"pst_del_{eid}", disabled=dibayar > 0,
                                        help="Tagihan yang sudah ada pembayaran tidak bisa dihapus.")
                    ok = st.form_submit_button("Simpan Koreksi")
                if ok:
                    idx_list = find_row(RAW["pestisida"], eid)
                    if len(idx_list) != 1:
                        st.error("ID tagihan tidak unik/tidak ditemukan.")
                    elif not hapus and not nama_e.strip():
                        st.error("Nama wajib diisi.")
                    else:
                        idx = idx_list[0]
                        new = RAW["pestisida"].copy(deep=True)
                        if hapus:
                            new = new.drop(index=idx).reset_index(drop=True)
                            aksi, det = "hapus tagihan pestisida", f"ID {clean_id(eid)} {row['nama']}"
                        else:
                            if rapikan_nama(nama_e) != str(row["nama"]):
                                set_cell(new, idx, "nama", rapikan_nama(nama_e))
                            if float(tag_e) != float(row["jumlah_tagihan"]):
                                set_cell(new, idx, "jumlah_tagihan", int(tag_e))
                                set_cell(new, idx, "status", "Lunas" if dibayar >= tag_e else "Belum Lunas")
                            aksi = "koreksi tagihan pestisida"
                            det = (f"ID {clean_id(eid)}: {row['nama']} {format_rp(row['jumlah_tagihan'])}"
                                   f" -> {nama_e.strip()} {format_rp(tag_e)}")
                        if simpan({"pestisida": new}, aksi, det, "Tagihan diperbarui."):
                            st.rerun()
    else:
        info_arsip()


# ============================================================
# KREDIT
# ============================================================
elif menu == "💳 Kredit & Cicilan":
    theme.hero(st, "UNIT // KREDIT", "Kredit & Cicilan Barang", "Piutang barang anggota", badges)
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Nilai Barang", format_rp(R.nilai_kredit))
    m2.metric("Terbayar (DP + Angsuran)", format_rp(R.kredit_terbayar))
    m3.metric("Sisa Piutang", format_rp(R.sisa_piutang))

    uang_k = ["harga_total", "dp", "angsuran_masuk", "TOTAL_TERBAYAR", "SISA_PIUTANG", "KELEBIHAN_BAYAR"]
    t1, t2, t3 = st.tabs(["📋 Kredit Musim Ini", "⏳ Belum Lunas Musim Lain", "📜 Riwayat Setoran"])
    with t1:
        tabel(R.kredit, uang=uang_k, buang=["musim"])
        if not R.kredit.empty and (R.kredit["KELEBIHAN_BAYAR"] > 0).any():
            st.warning("Ada kredit dengan pembayaran melebihi harga barang. Periksa catatan terkait.")
    with t2:
        tabel(KRD_LAIN, uang=uang_k)
    with t3:
        rows = (R.pemasukan[R.pemasukan["kategori"].isin(["Kredit Barang", "Kredit Cicilan Barang"])]
                if not R.pemasukan.empty else pd.DataFrame())
        tabel(rows, uang=["jumlah"], buang=["musim"])

    if bisa_edit:
        st.markdown("---")
        a, b = st.columns(2)
        with a:
            st.subheader("➕ Kredit Barang Baru")
            with st.form("form_add_kredit", clear_on_submit=True):
                tgl = input_tanggal("tgl_krd_add")
                nama_k = pilih_nama("Nama anggota", "krd_add")
                barang_k = st.text_input("Nama barang")
                harga_k = st.number_input("Harga total (Rp)", min_value=1, step=100000, value=100000)
                dp_k = st.number_input("DP / uang muka (Rp)", min_value=0, step=50000, value=0)
                ok = st.form_submit_button("Simpan Kredit")
            if ok:
                if not nama_k or not barang_k.strip():
                    st.error("Nama anggota dan nama barang wajib diisi.")
                elif dp_k > harga_k:
                    st.error("DP tidak boleh melebihi harga total.")
                else:
                    kid = next_id(RAW["kredit"])
                    row = {"id": kid, "musim": musim_aktif, "no": kid, "nama_anggota": nama_k,
                           "nama_barang": barang_k.strip(), "harga_total": int(harga_k), "dp": int(dp_k),
                           "angsuran_masuk": 0, "status": "Lunas" if dp_k >= harga_k else "Berjalan"}
                    updates = {"kredit": append_row(RAW["kredit"], row)}
                    if dp_k > 0:
                        trow = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                                "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": "Pemasukan",
                                "kategori": "Kredit Barang",
                                "keterangan": f"DP kredit - {nama_k} - {barang_k.strip()}", "jumlah": int(dp_k)}
                        updates["transaksi"] = append_row(RAW["transaksi"], trow)
                    if simpan(updates, "tambah kredit",
                              f"{nama_k} {barang_k.strip()} {format_rp(harga_k)} DP {format_rp(dp_k)}",
                              "Data kredit tersimpan."):
                        st.rerun()

        with b:
            st.subheader("💰 Catat Angsuran")
            semua = kredit_view(RAW["kredit"])
            jalan = semua[semua["SISA_PIUTANG"] > 0] if not semua.empty else semua
            if jalan.empty:
                st.info("Tidak ada kredit yang masih berjalan.")
            else:
                label = {
                    r["id"]: f"{clean_id(r['id'])} · {r['nama_anggota']} ({r['nama_barang']}) · "
                             f"sisa {format_rp(r['SISA_PIUTANG'])}"
                    + ("" if str(r["musim"]) == musim_aktif else f" · musim {r['musim']}")
                    for _, r in jalan.iterrows() if pd.notna(pd.to_numeric(r["id"], errors="coerce"))
                }
                kid = st.selectbox("Pilih kredit", list(label), format_func=lambda x: label[x], key="krd_pay_sel")
                sel = jalan[pd.to_numeric(jalan["id"], errors="coerce") == float(kid)].iloc[0]
                sisa = float(sel["SISA_PIUTANG"])
                with st.form("form_bayar_angsuran", clear_on_submit=True):
                    tgl = input_tanggal("tgl_krd_pay")
                    nominal = st.number_input("Nominal angsuran (Rp)", min_value=1,
                                              max_value=max(1, int(round(sisa))),
                                              value=min(50000, max(1, int(round(sisa)))), step=50000,
                                              key=f"krd_nom_{kid}")
                    ket = st.text_input("Keterangan", value="Angsuran Cicilan")
                    ok = st.form_submit_button("Simpan Angsuran")
                if ok:
                    idx_list = find_row(RAW["kredit"], kid)
                    if len(idx_list) != 1:
                        st.error("ID kredit tidak unik/tidak ditemukan. Periksa worksheet kredit.")
                    elif nominal > sisa + 0.5:
                        st.error("Angsuran melebihi sisa piutang.")
                    else:
                        idx = idx_list[0]
                        new = RAW["kredit"].copy(deep=True)
                        ang = to_number(new.at[idx, "angsuran_masuk"]) + float(nominal)
                        set_cell(new, idx, "angsuran_masuk", ang)
                        lunas = to_number(new.at[idx, "dp"]) + ang >= to_number(new.at[idx, "harga_total"])
                        set_cell(new, idx, "status", "Lunas" if lunas else "Berjalan")
                        catatan = "" if str(sel["musim"]) == musim_aktif else f" (kredit musim {sel['musim']})"
                        trow = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                                "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": "Pemasukan",
                                "kategori": "Kredit Cicilan Barang",
                                "keterangan": f"{ket.strip() or 'Angsuran Cicilan'} - {sel['nama_anggota']} - "
                                              f"{sel['nama_barang']}{catatan}",
                                "jumlah": int(nominal)}
                        if simpan({"kredit": new, "transaksi": append_row(RAW["transaksi"], trow)},
                                  "bayar angsuran", f"{sel['nama_anggota']} {format_rp(nominal)}{catatan}",
                                  "Angsuran dicatat."):
                            st.rerun()

        with st.expander("✏️ Koreksi / hapus kredit (musim aktif)"):
            cur = R.kredit
            lbl = {r["id"]: f"{clean_id(r['id'])} · {r['nama_anggota']} · {r['nama_barang']}"
                   for _, r in cur.iterrows() if pd.notna(pd.to_numeric(r["id"], errors="coerce"))}
            if not lbl:
                st.caption("Belum ada kredit.")
            else:
                eid = st.selectbox("Pilih kredit", list(lbl), format_func=lambda x: lbl[x], key="krd_edit_sel")
                row = cur[pd.to_numeric(cur["id"], errors="coerce") == float(eid)].iloc[0]
                terbayar = float(row["TOTAL_TERBAYAR"])
                with st.form("form_edit_krd"):
                    nama_e = st.text_input("Nama anggota", value=str(row["nama_anggota"]), key=f"krd_en_{eid}")
                    brg_e = st.text_input("Nama barang", value=str(row["nama_barang"]), key=f"krd_eb_{eid}")
                    harga_e = st.number_input("Harga total (Rp)", min_value=max(1, int(terbayar)),
                                              value=max(int(row["harga_total"]), max(1, int(terbayar))),
                                              step=100000, key=f"krd_eh_{eid}")
                    hapus = st.checkbox("Hapus kredit ini", key=f"krd_del_{eid}", disabled=terbayar > 0,
                                        help="Kredit yang sudah ada DP/angsuran tidak bisa dihapus.")
                    ok = st.form_submit_button("Simpan Koreksi")
                if ok:
                    idx_list = find_row(RAW["kredit"], eid)
                    if len(idx_list) != 1:
                        st.error("ID kredit tidak unik/tidak ditemukan.")
                    elif not hapus and (not nama_e.strip() or not brg_e.strip()):
                        st.error("Nama anggota dan barang wajib diisi.")
                    else:
                        idx = idx_list[0]
                        new = RAW["kredit"].copy(deep=True)
                        if hapus:
                            new = new.drop(index=idx).reset_index(drop=True)
                            aksi, det = "hapus kredit", f"ID {clean_id(eid)} {row['nama_anggota']}"
                        else:
                            if rapikan_nama(nama_e) != str(row["nama_anggota"]):
                                set_cell(new, idx, "nama_anggota", rapikan_nama(nama_e))
                            if brg_e.strip() != str(row["nama_barang"]):
                                set_cell(new, idx, "nama_barang", brg_e.strip())
                            if float(harga_e) != float(row["harga_total"]):
                                set_cell(new, idx, "harga_total", int(harga_e))
                                set_cell(new, idx, "status", "Lunas" if terbayar >= harga_e else "Berjalan")
                            aksi = "koreksi kredit"
                            det = (f"ID {clean_id(eid)}: {row['nama_anggota']}/{row['nama_barang']} "
                                   f"{format_rp(row['harga_total'])} -> {nama_e.strip()}/{brg_e.strip()} "
                                   f"{format_rp(harga_e)}")
                        if simpan({"kredit": new}, aksi, det, "Data kredit diperbarui."):
                            st.rerun()
    else:
        info_arsip()


# ============================================================
# REKAP ANGGOTA
# ============================================================
elif menu == "👥 Rekap Anggota":
    theme.hero(st, "ANGGOTA // REKAP", "Rekap per Anggota",
               "Tagihan pestisida & kredit seluruh musim per anggota", badges)
    rek = rekap_anggota(RAW)
    if rek.empty:
        st.info("Belum ada data anggota.")
    else:
        m1, m2, m3 = st.columns(3)
        m1.metric("Jumlah anggota tercatat", f"{len(rek)}")
        m2.metric("Anggota masih berutang", f"{int((rek['Total Sisa Utang'] > 0).sum())}")
        m3.metric("Total sisa utang", format_rp(rek["Total Sisa Utang"].sum()))
        cari = st.text_input("🔍 Cari nama anggota")
        view = rek[rek["Nama"].str.contains(cari.strip(), case=False, regex=False)] if cari.strip() else rek
        st.dataframe(tampilan(view, uang=[c for c in view.columns if c != "Nama"]), hide_index=True, **WIDE)
        st.caption("Nama dengan beda huruf besar/kecil atau spasi digabung otomatis.")


# ============================================================
# PENGELUARAN
# ============================================================
elif menu == "💸 Pengeluaran":
    theme.hero(st, "KAS // PENGELUARAN", "Rincian Pengeluaran", "Belanja modal, operasional & biaya unit", badges)
    st.metric("Total Pengeluaran Musim Ini", format_rp(R.total_pengeluaran))
    if R.pengeluaran.empty:
        st.info("Belum ada pengeluaran pada musim ini.")
    else:
        dfx = R.pengeluaran.groupby("kategori")["jumlah"].sum().reset_index().sort_values("jumlah", ascending=False)
        fig = px.bar(dfx, x="jumlah", y="kategori", orientation="h", text="jumlah", color="kategori")
        fig.update_traces(texttemplate="Rp %{text:,.0f}", textposition="outside")
        fig.update_layout(showlegend=False, xaxis_title="Rupiah", yaxis_title="")
        st.plotly_chart(fig, **WIDE)
        tabel(R.pengeluaran, uang=["jumlah"], buang=["musim"])


# ============================================================
# INPUT & KOREKSI TRANSAKSI
# ============================================================
elif menu == "✍️ Input & Koreksi Transaksi":
    theme.hero(st, "KAS // INPUT", "Input & Koreksi Transaksi",
               "Pembayaran pestisida & cicilan dicatat dari menu masing-masing", badges)
    if not is_admin:
        st.warning("Halaman ini khusus pengurus. Masukkan PIN di panel kiri.")
    elif is_arsip:
        st.warning("Anda sedang melihat arsip. Input & koreksi hanya untuk musim aktif.")
    else:
        t1, t2 = st.tabs(["➕ Transaksi Baru", "✏️ Koreksi / Hapus"])
        with t1:
            jenis = st.radio("Jenis transaksi", ["Pemasukan", "Pengeluaran"], horizontal=True, key="jenis_baru")
            opsi = KATEGORI_PEMASUKAN if jenis == "Pemasukan" else KATEGORI_PENGELUARAN
            with st.form(f"form_transaksi_{jenis}", clear_on_submit=True):
                tgl = input_tanggal(f"tgl_trans_{jenis}")
                kategori = st.selectbox("Unit / kategori", opsi)
                ket = st.text_input("Keterangan")
                jml = st.number_input("Jumlah (Rp)", min_value=1, step=50000, value=50000)
                ok = st.form_submit_button(f"Simpan {jenis}")
            if ok:
                if not ket.strip():
                    st.error("Keterangan wajib diisi.")
                else:
                    row = {"id": next_id(RAW["transaksi"]), "musim": musim_aktif,
                           "tanggal": tgl.strftime("%Y-%m-%d"), "jenis": jenis, "kategori": kategori,
                           "keterangan": ket.strip(), "jumlah": int(jml)}
                    if simpan({"transaksi": append_row(RAW["transaksi"], row)}, f"tambah {jenis.lower()}",
                              f"{kategori} {ket.strip()} {format_rp(jml)}", f"{jenis} tersimpan."):
                        st.rerun()

        with t2:
            cur = RAW["transaksi"]
            cur = cur[cur["musim"].astype(str) == musim_aktif] if not cur.empty else cur
            lbl = {r["id"]: f"ID {clean_id(r['id'])} · {r['tanggal']} · {r['jenis']} · {r['kategori']} · "
                            f"{r['keterangan']} · {format_rp(to_number(r['jumlah']))}"
                   for _, r in cur.iterrows() if pd.notna(pd.to_numeric(r["id"], errors="coerce"))}
            if not lbl:
                st.info("Belum ada transaksi pada musim aktif.")
            else:
                tid = st.selectbox("Pilih transaksi (terbaru di atas)", list(lbl)[::-1],
                                   format_func=lambda x: lbl[x], key="trx_sel")
                row = cur[pd.to_numeric(cur["id"], errors="coerce") == float(tid)].iloc[0]
                terlindung = str(row["kategori"]).strip() in KATEGORI_TERLINDUNG
                if terlindung:
                    st.info("Transaksi ini terhubung dengan data pestisida/kredit. Hanya tanggal & keterangan "
                            "yang bisa dikoreksi, dan tidak bisa dihapus.")
                jenis_row = str(row["jenis"]).strip()
                opsi = list(KATEGORI_PEMASUKAN if jenis_row == "Pemasukan" else KATEGORI_PENGELUARAN)
                kat_now = str(row["kategori"]).strip()
                if kat_now not in opsi:
                    opsi = [kat_now] + opsi
                tgl_now = pd.to_datetime(row["tanggal"], errors="coerce")
                jml_now = to_number(row["jumlah"])
                with st.form("form_edit_trx"):
                    tgl_e = st.date_input("Tanggal",
                                          value=tgl_now.date() if pd.notna(tgl_now) else tanggal_hari_ini(),
                                          format="DD/MM/YYYY", key=f"trx_t_{tid}")
                    kat_e = st.selectbox("Kategori", opsi, index=opsi.index(kat_now),
                                         disabled=terlindung, key=f"trx_k_{tid}")
                    ket_e = st.text_input("Keterangan", value=str(row["keterangan"]), key=f"trx_ket_{tid}")
                    jml_e = st.number_input("Jumlah (Rp)", min_value=0, value=int(round(jml_now)), step=50000,
                                            disabled=terlindung, key=f"trx_j_{tid}")
                    hapus = st.checkbox("Hapus transaksi ini", disabled=terlindung, key=f"trx_del_{tid}")
                    ok = st.form_submit_button("Simpan Koreksi")
                if ok:
                    idx_list = find_row(RAW["transaksi"], tid)
                    new = None
                    if len(idx_list) != 1:
                        st.error("ID transaksi tidak unik/tidak ditemukan.")
                    elif not hapus and not ket_e.strip():
                        st.error("Keterangan wajib diisi.")
                    else:
                        idx = idx_list[0]
                        new = RAW["transaksi"].copy(deep=True)
                        if hapus and not terlindung:
                            new = new.drop(index=idx).reset_index(drop=True)
                            aksi, det = "hapus transaksi", lbl[tid]
                        else:
                            perubahan = []
                            tgl_baru = tgl_e.strftime("%Y-%m-%d")
                            if pd.isna(tgl_now) or tgl_now.strftime("%Y-%m-%d") != tgl_baru:
                                set_cell(new, idx, "tanggal", tgl_baru)
                                perubahan.append(f"tanggal {row['tanggal']} -> {tgl_baru}")
                            if ket_e.strip() != str(row["keterangan"]):
                                set_cell(new, idx, "keterangan", ket_e.strip())
                                perubahan.append("keterangan")
                            if not terlindung:
                                if kat_e != kat_now:
                                    set_cell(new, idx, "kategori", kat_e)
                                    perubahan.append(f"kategori {kat_now} -> {kat_e}")
                                if int(jml_e) != int(round(jml_now)):
                                    set_cell(new, idx, "jumlah", int(jml_e))
                                    perubahan.append(f"jumlah {format_rp(jml_now)} -> {format_rp(jml_e)}")
                            aksi, det = "koreksi transaksi", f"ID {clean_id(tid)}: " + "; ".join(perubahan)
                            if not perubahan:
                                st.info("Tidak ada perubahan.")
                                new = None
                    if new is not None and simpan({"transaksi": new}, aksi, det, "Transaksi diperbarui."):
                        st.rerun()


# ============================================================
# TUTUP BUKU
# ============================================================
elif menu == "🔴 Tutup Buku Musim":
    theme.hero(st, "KAS // CLOSING", "Tutup Buku & Mulai Musim Baru",
               "Data musim lama tetap tersimpan sebagai arsip", badges)
    if not is_admin:
        st.warning("Halaman ini khusus pengurus. Masukkan PIN di panel kiri.")
    elif is_arsip:
        st.error(f"Pilih musim aktif **{musim_aktif}** terlebih dahulu.")
    else:
        st.info("Saldo terhitung = saldo awal + pemasukan − pengeluaran musim aktif. "
                "Pastikan semua transaksi sudah dicatat.")
        a, b = st.columns(2)
        with a:
            st.metric("Musim aktif", musim_aktif)
            st.metric("Saldo akhir terhitung", format_rp(R.saldo_akhir))
            pindah = st.number_input("Saldo yang dialihkan ke musim baru (Rp)",
                                     value=float(R.saldo_akhir), step=100000.0, format="%.0f")
            selisih = float(pindah) - float(R.saldo_akhir)
            alasan = ""
            if abs(selisih) >= 1:
                st.warning(f"Berbeda {format_rp(selisih)} dari saldo terhitung. Wajib isi alasan.")
                alasan = st.text_input("Alasan perbedaan saldo")
            if R.sisa_piutang > 0 or R.sisa_pestisida > 0:
                st.caption("ℹ️ Tagihan & kredit yang belum lunas tetap bisa dibayar di musim baru.")
        with b:
            nama_baru = st.text_input("Nama musim baru (mis. OKTOBER 2027 (Musim Rendeng))")
            st.warning("Tindakan ini mengganti musim aktif. Data musim lama tidak dihapus.")
            yakin = st.checkbox("Saya sudah memeriksa laporan dan yakin membuka musim baru.")
            if st.button("🚀 Tutup Buku & Mulai Musim Baru", **WIDE):
                nb = nama_baru.strip()
                if not nb:
                    st.error("Nama musim baru wajib diisi.")
                elif nb in daftar_musim:
                    st.error("Nama musim sudah ada. Gunakan nama lain.")
                elif abs(selisih) >= 1 and not alasan.strip():
                    st.error("Isi alasan perbedaan saldo.")
                elif not yakin:
                    st.error("Centang konfirmasi terlebih dahulu.")
                else:
                    catatan = (f"waktu={datetime.now():%Y-%m-%d %H:%M}; terhitung={angka_setting(R.saldo_akhir)}; "
                               f"dialihkan={angka_setting(pindah)}; alasan={alasan.strip() or '-'}")
                    settings_baru = upsert_settings(RAW["settings"], {
                        f"saldo_awal_{nb}": angka_setting(pindah),
                        "musim_aktif": nb,
                        f"tutup_buku_{musim_aktif}": catatan,
                    })
                    if simpan({"settings": settings_baru}, "tutup buku",
                              f"{musim_aktif} -> {nb}; {catatan}",
                              f"Musim baru {nb} aktif dengan saldo awal {format_rp(pindah)}."):
                        st.rerun()


# ============================================================
# PENGATURAN & CADANGAN
# ============================================================
elif menu == "🛠️ Pengaturan & Cadangan":
    theme.hero(st, "SYSTEM // SETTINGS", "Pengaturan & Cadangan",
               "Saldo awal, cadangan data, log aktivitas", badges)
    if not is_admin:
        st.warning("Halaman ini khusus pengurus. Masukkan PIN di panel kiri.")
    else:
        st.subheader("💾 Cadangan Data")
        st.caption("Unduh salinan apa adanya seluruh worksheet. Simpan secara berkala.")
        st.download_button("📦 Unduh cadangan semua data (Excel)", excel_cadangan(PRISTINE),
                           f"Cadangan_Kas_{date.today():%Y%m%d}.xlsx", XLSX)

        st.subheader("⚙️ Saldo Awal Musim")
        if is_arsip:
            st.info("Saldo awal musim arsip terkunci.")
        else:
            with st.form("form_saldo_awal"):
                baru = st.number_input(f"Saldo awal {musim_aktif} (Rp)", value=float(R.saldo_awal),
                                       step=1000000.0, format="%.0f")
                yakin = st.checkbox("Saya yakin mengubah saldo awal musim.")
                ok = st.form_submit_button("Simpan Saldo Awal")
            if ok:
                if not yakin:
                    st.error("Centang konfirmasi terlebih dahulu.")
                elif float(baru) == float(R.saldo_awal):
                    st.info("Tidak ada perubahan.")
                elif simpan({"settings": upsert_settings(RAW["settings"],
                                                         {f"saldo_awal_{musim_aktif}": angka_setting(baru)})},
                            "ubah saldo awal", f"{musim_aktif}: {format_rp(R.saldo_awal)} -> {format_rp(baru)}",
                            "Saldo awal tersimpan."):
                    st.rerun()

        st.subheader("📜 Log Aktivitas")
        try:
            log = read_sheet("log", 0)
            if log is None or log.empty:
                st.caption("Log masih kosong.")
            else:
                st.dataframe(log.iloc[::-1], hide_index=True, **WIDE)
        except Exception:
            st.info("Log aktivitas belum aktif. Buat worksheet baru bernama **log** di Google Sheets "
                    "dengan header baris pertama: `waktu | musim | aksi | detail`.")

        st.subheader("🔍 Cek Kualitas Data")
        temuan = []
        for name in ["transaksi", "pestisida", "kredit"]:
            df = RAW[name]
            if df.empty:
                continue
            ids = pd.to_numeric(df["id"], errors="coerce")
            if ids.isna().any():
                temuan.append(f"{name}: {int(ids.isna().sum())} baris tanpa ID angka")
            dup = ids.dropna().duplicated().sum()
            if dup:
                temuan.append(f"{name}: {int(dup)} ID ganda")
        trx = RAW["transaksi"]
        if not trx.empty:
            jenis_aneh = ~trx["jenis"].astype(str).str.strip().isin(["Pemasukan", "Pengeluaran"])
            if jenis_aneh.any():
                temuan.append(f"transaksi: {int(jenis_aneh.sum())} baris dengan jenis bukan "
                              "Pemasukan/Pengeluaran (tidak dihitung)")
        if temuan:
            for t in temuan:
                st.warning(t)
        else:
            st.success("Tidak ditemukan masalah struktur data.")

        st.subheader("🔐 Keamanan")
        st.markdown(
            "- PIN diatur lewat **Secrets** Streamlit (`PIN_PENGURUS`), tidak tersimpan di kode.\n"
            f"- Salah PIN {MAKS_SALAH_PIN}× → akses dikunci {KUNCI_PIN_DETIK // 60} menit.\n"
            "- Penyimpanan dibatalkan otomatis bila data di Sheets diubah orang lain di saat bersamaan."
        )

st.sidebar.markdown("---")
st.sidebar.markdown(f'<div class="footer-note">v{APP_VERSION} · data: Google Sheets</div>',
                    unsafe_allow_html=True)
