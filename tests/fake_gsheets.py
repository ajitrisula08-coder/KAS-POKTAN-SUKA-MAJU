"""Pengganti GSheetsConnection untuk pengujian (data di memori)."""

import types

import pandas as pd
from streamlit.connections import BaseConnection

STORE: dict = {}
WRITES: list = []
HOOKS: dict = {}


class GSheetsConnection(BaseConnection):
    def _connect(self, **kwargs):
        return None

    def read(self, *, spreadsheet=None, worksheet=None, ttl=None, **kw):
        hook = HOOKS.get("before_read")
        if hook:
            hook(worksheet)
        if worksheet not in STORE:
            raise KeyError(f"worksheet {worksheet} tidak ada")
        return STORE[worksheet].copy(deep=True)

    def update(self, *, spreadsheet=None, worksheet=None, data=None, **kw):
        WRITES.append(worksheet)
        STORE[worksheet] = data.copy(deep=True)
        return data


def module():
    m = types.ModuleType("streamlit_gsheets")
    m.GSheetsConnection = GSheetsConnection
    return m


def sample_store():
    """Data contoh menyerupai hasil baca gspread_dataframe."""
    return {
        "settings": pd.DataFrame({
            "key": ["musim_aktif", "saldo_awal_OKTOBER 2026 (Musim Rendeng)", "saldo_awal_APRIL 2026 (Musim Gadu)"],
            "value": ["OKTOBER 2026 (Musim Rendeng)", 233235079, 150000000],
        }),
        "transaksi": pd.DataFrame({
            "id": [1, 2, 3, 4, 5, 6, 7, 8],
            "musim": ["APRIL 2026 (Musim Gadu)"] + ["OKTOBER 2026 (Musim Rendeng)"] * 7,
            "tanggal": ["2026-05-01", "2026-10-02", "2026-10-03", "2026-10-05", None, "2026-10-07",
                        "2026-10-08", "2026-10-09"],
            "jenis": ["Pemasukan", "Pemasukan", "Pemasukan ", "Pengeluaran", "Pemasukan", "Pemasukan",
                      "Pengeluaran", "Pemasukan"],
            "kategori": ["Combine", "Combine", "Rotavator", "Bahan Bakar", "Pestisida", "Kredit Barang",
                         "Belanja Modal", "Oven"],
            "keterangan": ["lama", "Panen Pak Budi 1 ha", "Bajak", "Solar", "Bayar - Siti", "DP kredit - Andi",
                           "Beli terpal", "Teks"],
            "jumlah": [1000000, 3500000, 750000.0, 400000, 150000, 500000, 9000000000, "Rp 50.000"],
        }),
        "pestisida": pd.DataFrame({
            "id": [1, 2, 3],
            "musim": ["APRIL 2026 (Musim Gadu)", "OKTOBER 2026 (Musim Rendeng)", "OKTOBER 2026 (Musim Rendeng)"],
            "no": [1, 2, 3],
            "nama": ["Siti", "Siti ", "budi"],
            "jumlah_tagihan": [300000, 200000, 100000],
            "jumlah_bayar": [100000, 150000, 0],
            "status": ["Belum Lunas", "Belum Lunas", "Belum Lunas"],
        }),
        "kredit": pd.DataFrame({
            "id": [1, 2],
            "musim": ["APRIL 2026 (Musim Gadu)", "OKTOBER 2026 (Musim Rendeng)"],
            "no": [1, 2],
            "nama_anggota": ["Andi", "Andi"],
            "nama_barang": ["Sprayer", "Pompa"],
            "harga_total": [2000000, 1500000],
            "dp": [500000, 500000],
            "angsuran_masuk": [500000, 0],
            "status": ["Berjalan", "Berjalan"],
        }),
    }
