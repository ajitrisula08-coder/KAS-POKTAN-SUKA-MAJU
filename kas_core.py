"""Logika inti Kas POKTAN SUKA MAJU (tanpa Streamlit, mudah diuji).

Prinsip penting modul ini:
* Data mentah dari Google Sheets TIDAK PERNAH dinormalisasi lalu ditulis
  kembali. Perhitungan memakai salinan numerik, sedangkan penulisan memakai
  salinan mentah yang hanya diubah pada baris yang memang disentuh pengguna.
* Rumus perhitungan saldo sama persis dengan versi sebelumnya sehingga angka
  kas yang sudah tercatat tidak berubah.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

# ============================================================
# SKEMA WORKSHEET
# ============================================================
COLS_SETTINGS = ["key", "value"]
COLS_TRANSAKSI = ["id", "musim", "tanggal", "jenis", "kategori", "keterangan", "jumlah"]
COLS_PESTISIDA = ["id", "musim", "no", "nama", "jumlah_tagihan", "jumlah_bayar", "status"]
COLS_KREDIT = [
    "id", "musim", "no", "nama_anggota", "nama_barang", "harga_total",
    "dp", "angsuran_masuk", "status",
]
COLS_LOG = ["waktu", "musim", "aksi", "detail"]
SCHEMAS = {
    "settings": COLS_SETTINGS,
    "transaksi": COLS_TRANSAKSI,
    "pestisida": COLS_PESTISIDA,
    "kredit": COLS_KREDIT,
}

UNIT_USAHA = ["Combine", "Rotavator", "Oven"]
KATEGORI_PEMASUKAN = ["Combine", "Rotavator", "Oven", "Lainnya"]
KATEGORI_PENGELUARAN_UMUM = [
    "Belanja Modal", "Bahan Bakar", "Operasional", "Perawatan", "Lainnya",
]
BIAYA_UNIT = ["Bahan Bakar", "Perawatan", "Upah Operator", "Suku Cadang", "Lainnya"]
KATEGORI_PENGELUARAN_UNIT = [f"{u} - {b}" for u in UNIT_USAHA for b in BIAYA_UNIT]
KATEGORI_PENGELUARAN = KATEGORI_PENGELUARAN_UMUM + KATEGORI_PENGELUARAN_UNIT
KATEGORI_KREDIT = ["Kredit Barang", "Kredit Cicilan Barang"]
KATEGORI_TERLINDUNG = {"Pestisida", "Kredit Barang", "Kredit Cicilan Barang"}
KATEGORI_DIKENAL = {"Combine", "Rotavator", "Pestisida", "Oven", *KATEGORI_KREDIT}


# ============================================================
# UTILITAS ANGKA & TEKS
# ============================================================
def format_rp(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if pd.isna(number):
        number = 0.0
    teks = f"{abs(number):,.0f}".replace(",", ".")
    return f"-Rp {teks}" if number < 0 else f"Rp {teks}"


def to_number(value, default=0.0) -> float:
    """Konversi nilai tunggal menjadi angka tanpa memunculkan exception."""
    try:
        if value is None or pd.isna(value) or str(value).strip() == "":
            return float(default)
        return float(pd.to_numeric(value, errors="raise"))
    except (TypeError, ValueError):
        return float(default)


def numeric(series: pd.Series) -> pd.Series:
    """Sama seperti versi lama: nilai bukan angka dihitung 0."""
    return pd.to_numeric(series, errors="coerce").fillna(0)


def non_numeric_mask(series: pd.Series) -> pd.Series:
    """Sel yang terisi tetapi tidak bisa dibaca sebagai angka."""
    terisi = series.notna() & series.astype(str).str.strip().ne("")
    return terisi & pd.to_numeric(series, errors="coerce").isna()


def clean_id(value):
    """Tampilkan ID 1.0 sebagai 1 tanpa mengubah data sumber."""
    number = pd.to_numeric(value, errors="coerce")
    if pd.isna(number):
        return value
    return int(number) if float(number).is_integer() else number


def next_id(df: pd.DataFrame | None) -> int:
    if df is None or df.empty or "id" not in df.columns:
        return 1
    ids = pd.to_numeric(df["id"], errors="coerce").dropna()
    return int(ids.max()) + 1 if not ids.empty else 1


def norm_nama(nama) -> str:
    """Kunci pengelompokan nama: huruf kecil, spasi tunggal."""
    return re.sub(r"\s+", " ", str(nama or "")).strip().lower()


def rapikan_nama(nama) -> str:
    return re.sub(r"\s+", " ", str(nama or "")).strip()


def frames_equal(a: pd.DataFrame | None, b: pd.DataFrame | None) -> bool:
    """Bandingkan dua tabel berdasarkan teksnya (untuk deteksi perubahan)."""
    if a is None or b is None:
        return a is None and b is None
    if list(a.columns) != list(b.columns) or a.shape != b.shape:
        return False
    sa = a.reset_index(drop=True).astype(str).fillna("")
    sb = b.reset_index(drop=True).astype(str).fillna("")
    return bool((sa.values == sb.values).all())


def find_row(df: pd.DataFrame, row_id) -> list:
    """Indeks baris dengan id tertentu (dibandingkan secara numerik)."""
    if df.empty or "id" not in df.columns:
        return []
    mask = pd.to_numeric(df["id"], errors="coerce") == float(row_id)
    return df.index[mask].tolist()


def append_row(df: pd.DataFrame, row: dict) -> pd.DataFrame:
    new = pd.DataFrame([row])
    if df is None or df.empty:
        cols = list(df.columns) if df is not None else list(row)
        new = new.reindex(columns=cols + [c for c in new.columns if c not in cols])
        return new.reset_index(drop=True)
    return pd.concat([df, new], ignore_index=True)


# ============================================================
# MIGRASI SKEMA (tanpa mengubah nilai yang ada)
# ============================================================
def prepare_raw(name: str, df: pd.DataFrame | None) -> tuple[pd.DataFrame, list]:
    """Kembalikan (tabel mentah siap pakai, daftar kolom wajib yang hilang)."""
    default_cols = SCHEMAS[name]
    if df is None or df.empty:
        if df is not None and len(df.columns):
            base = df.copy()
            for col in default_cols:
                if col not in base.columns:
                    base[col] = pd.Series(dtype=object)
            ordered = list(default_cols) + [c for c in base.columns if c not in default_cols]
            return base[ordered], []
        return pd.DataFrame(columns=default_cols), []

    df = df.copy()
    missing = [c for c in default_cols if c not in df.columns]
    if name == "pestisida" and missing == ["jumlah_bayar"]:
        amount = numeric(df.get("jumlah_tagihan", pd.Series(0, index=df.index)))
        status_lama = df.get("status", pd.Series("Belum Lunas", index=df.index))
        df["jumlah_bayar"] = amount.where(
            status_lama.astype(str).str.strip().str.lower().eq("lunas"), 0
        )
        missing = []
    if missing:
        return df, missing
    ordered = list(default_cols) + [c for c in df.columns if c not in default_cols]
    return df[ordered].copy(), []


# ============================================================
# PENGATURAN & MUSIM
# ============================================================
def get_setting(settings: pd.DataFrame, key, default_val=""):
    if not settings.empty and "key" in settings.columns:
        match = settings[settings["key"].astype(str) == str(key)]
        if not match.empty:
            value = match.iloc[0].get("value", default_val)
            if value is None or pd.isna(value) or str(value).strip() == "":
                return default_val
            return str(value)
    return default_val


def upsert_settings(settings_df: pd.DataFrame, values: dict) -> pd.DataFrame:
    updated = settings_df.copy(deep=True)
    for key, value in values.items():
        mask = (
            updated["key"].astype(str) == str(key)
            if not updated.empty else pd.Series(dtype=bool)
        )
        if not updated.empty and mask.any():
            first_index = updated.index[mask][0]
            updated["value"] = updated["value"].astype(object)
            updated.at[first_index, "value"] = str(value)
            duplicates = updated.index[mask].tolist()[1:]
            if duplicates:
                updated = updated.drop(index=duplicates)
        else:
            updated = append_row(updated, {"key": str(key), "value": str(value)})
    return updated.reset_index(drop=True)


def angka_setting(value) -> str:
    """Simpan angka setting tanpa '.0' yang tidak perlu."""
    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)


MONTH_ALIASES = {
    "JAN": 1, "JANUARI": 1, "FEB": 2, "FEBRUARI": 2, "MAR": 3, "MARET": 3,
    "APR": 4, "APRIL": 4, "MEI": 5, "MAY": 5, "JUN": 6, "JUNI": 6,
    "JUL": 7, "JULI": 7, "AGU": 8, "AGUSTUS": 8, "SEP": 9, "SEPTEMBER": 9,
    "OKT": 10, "OKTOBER": 10, "NOV": 11, "NOVEMBER": 11, "DES": 12, "DESEMBER": 12,
}


def season_sort_key(name):
    text = str(name).upper()
    year_match = re.search(r"\b(20\d{2})\b", text)
    year = int(year_match.group(1)) if year_match else -1
    month = -1
    for alias, month_number in MONTH_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", text):
            month = month_number
            break
    return (year, month, text)


def all_musim(raw: dict, active: str) -> list:
    seasons = {active}
    for sheet_name in ["transaksi", "pestisida", "kredit"]:
        df = raw[sheet_name]
        if not df.empty and "musim" in df.columns:
            seasons.update(
                str(item).strip() for item in df["musim"].dropna().tolist()
                if str(item).strip()
            )
    settings = raw["settings"]
    if not settings.empty:
        for key in settings["key"].dropna().astype(str):
            if key.startswith("saldo_awal_"):
                name = key[len("saldo_awal_"):]
                if name.strip():
                    seasons.add(name)
    seasons.discard("")
    arsip = sorted(seasons - {active}, key=season_sort_key, reverse=True)
    return [active] + arsip


def saldo_awal_musim(settings: pd.DataFrame, musim: str, default: float) -> float:
    value = get_setting(settings, f"saldo_awal_{musim}", None)
    if value is None:
        value = get_setting(settings, "saldo_awal", str(default))
    return to_number(value, default)


# ============================================================
# TABEL TURUNAN (UNTUK PERHITUNGAN & TAMPILAN)
# ============================================================
def pestisida_view(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if out.empty:
        out["sisa_tagihan"] = pd.Series(dtype=float)
        return out
    out["jumlah_tagihan"] = numeric(out["jumlah_tagihan"])
    out["jumlah_bayar"] = numeric(out["jumlah_bayar"])
    out["sisa_tagihan"] = (out["jumlah_tagihan"] - out["jumlah_bayar"]).clip(lower=0)
    out["status"] = out["sisa_tagihan"].apply(lambda x: "Lunas" if x <= 0 else "Belum Lunas")
    return out


def kredit_view(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if out.empty:
        for col in ["TOTAL_TERBAYAR", "SISA_PIUTANG", "KELEBIHAN_BAYAR"]:
            out[col] = pd.Series(dtype=float)
        return out
    for col in ["harga_total", "dp", "angsuran_masuk"]:
        out[col] = numeric(out[col])
    out["TOTAL_TERBAYAR"] = out["dp"] + out["angsuran_masuk"]
    out["SISA_PIUTANG"] = (out["harga_total"] - out["TOTAL_TERBAYAR"]).clip(lower=0)
    out["KELEBIHAN_BAYAR"] = (out["TOTAL_TERBAYAR"] - out["harga_total"]).clip(lower=0)
    out["status"] = out["SISA_PIUTANG"].apply(lambda x: "Lunas" if x <= 0 else "Berjalan")
    return out


def transaksi_view(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if out.empty:
        return out
    out["jumlah"] = numeric(out["jumlah"])
    out["jenis"] = out["jenis"].astype(str).str.strip()
    out["kategori"] = out["kategori"].astype(str).str.strip()
    return out


def filter_musim(df: pd.DataFrame, musim: str) -> pd.DataFrame:
    if df.empty:
        return df.copy()
    return df[df["musim"].astype(str) == musim].copy()


def unit_dari_kategori(kategori: str) -> str | None:
    """'Combine - Bahan Bakar' -> 'Combine'."""
    for unit in UNIT_USAHA:
        if str(kategori).startswith(f"{unit} - "):
            return unit
    return None


@dataclass
class Ringkasan:
    musim: str
    saldo_awal: float
    pemasukan: pd.DataFrame
    pengeluaran: pd.DataFrame
    pestisida: pd.DataFrame
    kredit: pd.DataFrame
    per_kategori: dict = field(default_factory=dict)
    total_pemasukan: float = 0.0
    total_pengeluaran: float = 0.0
    saldo_akhir: float = 0.0
    kredit_masuk: float = 0.0
    pemasukan_lain: float = 0.0
    tagihan_pestisida: float = 0.0
    bayar_pestisida: float = 0.0
    sisa_pestisida: float = 0.0
    nilai_kredit: float = 0.0
    kredit_terbayar: float = 0.0
    sisa_piutang: float = 0.0


def hitung_ringkasan(raw: dict, musim: str, saldo_awal: float) -> Ringkasan:
    """Rumus sama dengan versi sebelumnya."""
    trans = transaksi_view(filter_musim(raw["transaksi"], musim))
    pst = pestisida_view(filter_musim(raw["pestisida"], musim))
    krd = kredit_view(filter_musim(raw["kredit"], musim))

    if not trans.empty:
        pemasukan = trans[trans["jenis"] == "Pemasukan"].copy()
        pengeluaran = trans[trans["jenis"] == "Pengeluaran"].copy()
    else:
        pemasukan = pd.DataFrame(columns=COLS_TRANSAKSI)
        pengeluaran = pd.DataFrame(columns=COLS_TRANSAKSI)

    def total_kat(kat):
        if pemasukan.empty:
            return 0.0
        return float(pemasukan.loc[pemasukan["kategori"] == kat, "jumlah"].sum())

    r = Ringkasan(musim, float(saldo_awal), pemasukan, pengeluaran, pst, krd)
    r.per_kategori = {k: total_kat(k) for k in ["Combine", "Rotavator", "Pestisida", "Oven"]}
    r.kredit_masuk = (
        float(pemasukan.loc[pemasukan["kategori"].isin(KATEGORI_KREDIT), "jumlah"].sum())
        if not pemasukan.empty else 0.0
    )
    r.pemasukan_lain = (
        float(pemasukan.loc[~pemasukan["kategori"].isin(KATEGORI_DIKENAL), "jumlah"].sum())
        if not pemasukan.empty else 0.0
    )
    r.total_pemasukan = float(pemasukan["jumlah"].sum()) if not pemasukan.empty else 0.0
    r.total_pengeluaran = float(pengeluaran["jumlah"].sum()) if not pengeluaran.empty else 0.0
    r.saldo_akhir = r.saldo_awal + r.total_pemasukan - r.total_pengeluaran
    r.tagihan_pestisida = float(pst["jumlah_tagihan"].sum()) if not pst.empty else 0.0
    r.bayar_pestisida = float(pst["jumlah_bayar"].sum()) if not pst.empty else 0.0
    r.sisa_pestisida = float(pst["sisa_tagihan"].sum()) if not pst.empty else 0.0
    r.nilai_kredit = float(krd["harga_total"].sum()) if not krd.empty else 0.0
    r.kredit_terbayar = float(krd["TOTAL_TERBAYAR"].sum()) if not krd.empty else 0.0
    r.sisa_piutang = float(krd["SISA_PIUTANG"].sum()) if not krd.empty else 0.0
    return r


def laba_unit(r: Ringkasan, unit: str) -> dict:
    masuk = r.per_kategori.get(unit, 0.0)
    if r.pengeluaran.empty:
        biaya_rows = r.pengeluaran
    else:
        biaya_rows = r.pengeluaran[r.pengeluaran["kategori"].map(unit_dari_kategori) == unit]
    biaya = float(biaya_rows["jumlah"].sum()) if not biaya_rows.empty else 0.0
    return {"pendapatan": masuk, "biaya": biaya, "laba": masuk - biaya, "rows_biaya": biaya_rows}


def piutang_lintas_musim(raw: dict, musim_kecuali: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tagihan pestisida & kredit dari musim LAIN yang masih punya sisa."""
    pst = pestisida_view(raw["pestisida"])
    krd = kredit_view(raw["kredit"])
    if not pst.empty:
        pst = pst[(pst["musim"].astype(str) != musim_kecuali) & (pst["sisa_tagihan"] > 0)]
    if not krd.empty:
        krd = krd[(krd["musim"].astype(str) != musim_kecuali) & (krd["SISA_PIUTANG"] > 0)]
    return pst, krd


def buku_kas(r: Ringkasan) -> pd.DataFrame:
    """Gabungan transaksi berurutan beserta saldo berjalan."""
    frames = [df for df in [r.pemasukan, r.pengeluaran] if not df.empty]
    if not frames:
        return pd.DataFrame(columns=COLS_TRANSAKSI + ["masuk", "keluar", "saldo"])
    df = pd.concat(frames, ignore_index=True)
    df["_tgl"] = pd.to_datetime(df["tanggal"], errors="coerce")
    df["_id"] = pd.to_numeric(df["id"], errors="coerce")
    df = df.sort_values(["_tgl", "_id"], na_position="first", kind="stable").reset_index(drop=True)
    df["masuk"] = df["jumlah"].where(df["jenis"] == "Pemasukan", 0.0)
    df["keluar"] = df["jumlah"].where(df["jenis"] == "Pengeluaran", 0.0)
    df["saldo"] = r.saldo_awal + (df["masuk"] - df["keluar"]).cumsum()
    return df.drop(columns=["_id"])


def daftar_nama(raw: dict) -> list:
    """Nama anggota unik dari data pestisida & kredit (ejaan terbanyak)."""
    nama = []
    if not raw["pestisida"].empty:
        nama += raw["pestisida"]["nama"].dropna().astype(str).tolist()
    if not raw["kredit"].empty:
        nama += raw["kredit"]["nama_anggota"].dropna().astype(str).tolist()
    groups: dict = {}
    for n in nama:
        bersih = rapikan_nama(n)
        if not bersih:
            continue
        groups.setdefault(norm_nama(bersih), []).append(bersih)
    hasil = [max(set(v), key=v.count) for v in groups.values()]
    return sorted(hasil, key=str.lower)


def rekap_anggota(raw: dict) -> pd.DataFrame:
    """Rekap semua musim per anggota."""
    pst = pestisida_view(raw["pestisida"])
    krd = kredit_view(raw["kredit"])
    rows = []
    if not pst.empty:
        rows.append(pd.DataFrame({
            "kunci": pst["nama"].map(norm_nama),
            "nama": pst["nama"].map(rapikan_nama),
            "tagihan_pestisida": pst["jumlah_tagihan"],
            "bayar_pestisida": pst["jumlah_bayar"],
            "sisa_pestisida": pst["sisa_tagihan"],
            "nilai_kredit": 0.0, "kredit_terbayar": 0.0, "sisa_kredit": 0.0,
            "jumlah_kredit": 0,
        }))
    if not krd.empty:
        rows.append(pd.DataFrame({
            "kunci": krd["nama_anggota"].map(norm_nama),
            "nama": krd["nama_anggota"].map(rapikan_nama),
            "tagihan_pestisida": 0.0, "bayar_pestisida": 0.0, "sisa_pestisida": 0.0,
            "nilai_kredit": krd["harga_total"],
            "kredit_terbayar": krd["TOTAL_TERBAYAR"],
            "sisa_kredit": krd["SISA_PIUTANG"],
            "jumlah_kredit": 1,
        }))
    if not rows:
        return pd.DataFrame(columns=[
            "Nama", "Tagihan Pestisida", "Dibayar Pestisida", "Sisa Pestisida",
            "Nilai Kredit", "Kredit Terbayar", "Sisa Kredit", "Total Sisa Utang",
        ])
    df = pd.concat(rows, ignore_index=True)
    df = df[df["kunci"] != ""]
    nama_tampil = df.groupby("kunci")["nama"].agg(lambda s: s.value_counts().index[0])
    agg = df.groupby("kunci")[[
        "tagihan_pestisida", "bayar_pestisida", "sisa_pestisida",
        "nilai_kredit", "kredit_terbayar", "sisa_kredit",
    ]].sum()
    agg.insert(0, "Nama", nama_tampil)
    agg["Total Sisa Utang"] = agg["sisa_pestisida"] + agg["sisa_kredit"]
    agg = agg.rename(columns={
        "tagihan_pestisida": "Tagihan Pestisida", "bayar_pestisida": "Dibayar Pestisida",
        "sisa_pestisida": "Sisa Pestisida", "nilai_kredit": "Nilai Kredit",
        "kredit_terbayar": "Kredit Terbayar", "sisa_kredit": "Sisa Kredit",
    })
    return agg.sort_values(["Total Sisa Utang", "Nama"], ascending=[False, True]).reset_index(drop=True)


def ringkasan_wa(r: Ringkasan, nama_poktan="POKTAN SUKA MAJU") -> str:
    baris = [
        f"*Laporan Kas {nama_poktan}*",
        f"Musim: {r.musim}",
        "",
        f"Saldo awal   : {format_rp(r.saldo_awal)}",
        f"Pemasukan    : {format_rp(r.total_pemasukan)}",
        f"Pengeluaran  : {format_rp(r.total_pengeluaran)}",
        f"*Saldo akhir : {format_rp(r.saldo_akhir)}*",
        "",
        "Pemasukan per unit:",
        f"- Combine   : {format_rp(r.per_kategori.get('Combine', 0))}",
        f"- Rotavator : {format_rp(r.per_kategori.get('Rotavator', 0))}",
        f"- Pestisida : {format_rp(r.per_kategori.get('Pestisida', 0))}",
        f"- Oven      : {format_rp(r.per_kategori.get('Oven', 0))}",
        f"- Kredit    : {format_rp(r.kredit_masuk)}",
        "",
        f"Sisa tagihan pestisida : {format_rp(r.sisa_pestisida)}",
        f"Sisa piutang kredit    : {format_rp(r.sisa_piutang)}",
    ]
    return "\n".join(baris)


def tampilan(df: pd.DataFrame, uang: list | None = None, buang: list | None = None,
             ganti: dict | None = None) -> pd.DataFrame:
    """Siapkan tabel untuk ditampilkan: ID rapi, rupiah terformat."""
    out = df.copy()
    for col in buang or []:
        if col in out.columns:
            out = out.drop(columns=col)
    for col in ["id", "no"]:
        if col in out.columns:
            out[col] = out[col].map(clean_id).astype(str).replace({"nan": "", "None": ""})
    for col in uang or []:
        if col in out.columns:
            out[col] = out[col].map(format_rp)
    if ganti:
        out = out.rename(columns=ganti)
    return out
