import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fake_gsheets as fg  # noqa: E402

sys.modules["streamlit_gsheets"] = fg.module()

from streamlit.testing.v1 import AppTest  # noqa: E402

import kas_core as core  # noqa: E402

AKTIF = "OKTOBER 2026 (Musim Rendeng)"
LAMA = "APRIL 2026 (Musim Gadu)"


# ------------------------------------------------------------------
# Rumus versi lama (disalin dari app.py sebelum perubahan) sebagai acuan
# ------------------------------------------------------------------
def old_totals(store, musim, saldo_awal):
    t = store["transaksi"].copy()
    t["jumlah"] = pd.to_numeric(t["jumlah"], errors="coerce").fillna(0)
    t = t[t["musim"].astype(str) == musim].copy()
    t["jenis"] = t["jenis"].astype(str).str.strip()
    t["kategori"] = t["kategori"].astype(str).str.strip()
    pem = t[t["jenis"] == "Pemasukan"]
    peng = t[t["jenis"] == "Pengeluaran"]
    p = store["pestisida"].copy()
    p = p[p["musim"].astype(str) == musim]
    sisa_p = (pd.to_numeric(p["jumlah_tagihan"], errors="coerce").fillna(0)
              - pd.to_numeric(p["jumlah_bayar"], errors="coerce").fillna(0)).clip(lower=0).sum()
    k = store["kredit"].copy()
    k = k[k["musim"].astype(str) == musim]
    for c in ["harga_total", "dp", "angsuran_masuk"]:
        k[c] = pd.to_numeric(k[c], errors="coerce").fillna(0)
    sisa_k = (k["harga_total"] - k["dp"] - k["angsuran_masuk"]).clip(lower=0).sum()
    return {
        "pemasukan": float(pem["jumlah"].sum()),
        "pengeluaran": float(peng["jumlah"].sum()),
        "saldo_akhir": saldo_awal + float(pem["jumlah"].sum()) - float(peng["jumlah"].sum()),
        "combine": float(pem.loc[pem["kategori"] == "Combine", "jumlah"].sum()),
        "sisa_pestisida": float(sisa_p),
        "sisa_kredit": float(sisa_k),
    }


@pytest.fixture(autouse=True)
def reset_store():
    fg.STORE.clear()
    fg.STORE.update(fg.sample_store())
    fg.WRITES.clear()
    fg.HOOKS.clear()
    yield


def run_app(admin=False, menu=None, musim=None):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.secrets["PIN_PENGURUS"] = "4321"
    at.run()
    assert not at.exception, at.exception
    if musim:
        at.sidebar.selectbox[0].select(musim).run()
    if admin:
        at.sidebar.radio[0].set_value("🔐 Pengurus").run()
        at.sidebar.text_input[0].input("4321")
        at.sidebar.button[0].click().run()
        assert not at.exception, at.exception
    if menu:
        at.sidebar.radio[-1].set_value(menu).run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("musim,saldo", [(AKTIF, 233235079), (LAMA, 150000000)])
def test_angka_sama_dengan_versi_lama(musim, saldo):
    store = fg.sample_store()
    raw = {n: core.prepare_raw(n, store[n])[0] for n in core.SCHEMAS}
    r = core.hitung_ringkasan(raw, musim, saldo)
    old = old_totals(store, musim, saldo)
    assert r.total_pemasukan == old["pemasukan"]
    assert r.total_pengeluaran == old["pengeluaran"]
    assert r.saldo_akhir == old["saldo_akhir"]
    assert r.per_kategori["Combine"] == old["combine"]
    assert r.sisa_pestisida == old["sisa_pestisida"]
    assert r.sisa_piutang == old["sisa_kredit"]


def test_semua_menu_tampil_tanpa_error_dan_tanpa_menulis():
    for admin in (False, True):
        for menu in [
            "📊 Dasbor Utama", "📒 Buku Kas", "🚜 Unit Combine", "⚙️ Unit Rotavator", "🔥 Unit Oven",
            "🧪 Pestisida & Kios", "💳 Kredit & Cicilan", "👥 Rekap Anggota", "💸 Pengeluaran",
            "✍️ Input & Koreksi Transaksi", "🔴 Tutup Buku Musim", "🛠️ Pengaturan & Cadangan",
        ]:
            run_app(admin=admin, menu=menu)
            run_app(admin=admin, menu=menu, musim=LAMA)
    assert fg.WRITES == []
    for name, df in fg.sample_store().items():
        assert core.frames_equal(fg.STORE[name], df)


def test_tanpa_pin_mode_pengurus_tertutup():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    at.sidebar.radio[0].set_value("🔐 Pengurus").run()
    assert not at.exception
    assert any("PIN pengurus belum diatur" in e.value for e in at.sidebar.error)


def test_pin_salah_dikunci():
    at = run_app()
    at.sidebar.radio[0].set_value("🔐 Pengurus").run()
    for _ in range(5):
        at.sidebar.text_input[0].input("0000")
        at.sidebar.button[0].click().run()
    assert any("dikunci" in e.value for e in at.sidebar.error)


def test_tambah_pengeluaran_unit_tidak_mengubah_baris_lama():
    before = fg.sample_store()["transaksi"]
    at = run_app(admin=True, menu="✍️ Input & Koreksi Transaksi")
    at.radio(key="jenis_baru").set_value("Pengeluaran").run()
    form_sb = [s for s in at.selectbox if s.label == "Unit / kategori"][0]
    assert "Combine - Bahan Bakar" in form_sb.options
    form_sb.select("Combine - Bahan Bakar")
    [t for t in at.text_input if t.label == "Keterangan"][0].input("Solar combine")
    [n for n in at.number_input if n.label == "Jumlah (Rp)"][0].set_value(250000)
    [b for b in at.button if b.label == "Simpan Pengeluaran"][0].click().run()
    assert not at.exception, at.exception
    after = fg.STORE["transaksi"]
    assert len(after) == len(before) + 1
    assert core.frames_equal(after.iloc[: len(before)], before)  # baris lama identik (termasuk "Rp 50.000")
    new = after.iloc[-1]
    assert new["kategori"] == "Combine - Bahan Bakar" and new["jenis"] == "Pengeluaran"
    assert new["jumlah"] == 250000 and new["musim"] == AKTIF and int(new["id"]) == 9


def test_bayar_kredit_musim_lalu():
    at = run_app(admin=True, menu="💳 Kredit & Cicilan")
    sb = at.selectbox(key="krd_pay_sel")
    opt = [o for o in sb.options if "Sprayer" in o][0]
    sb.select(opt).run()
    nominal = [n for n in at.number_input if n.label == "Nominal angsuran (Rp)"][0]
    assert nominal.max == 1000000  # batas mengikuti kredit yang dipilih
    nominal.set_value(1000000)
    [b for b in at.button if b.label == "Simpan Angsuran"][0].click().run()
    assert not at.exception, at.exception
    k = fg.STORE["kredit"]
    assert float(k.loc[0, "angsuran_masuk"]) == 1500000 and k.loc[0, "status"] == "Lunas"
    assert core.frames_equal(k.iloc[[1]], fg.sample_store()["kredit"].iloc[[1]])
    t = fg.STORE["transaksi"].iloc[-1]
    assert t["musim"] == AKTIF and t["kategori"] == "Kredit Cicilan Barang" and t["jumlah"] == 1000000
    assert "musim APRIL 2026" in t["keterangan"]


def test_simpan_dibatalkan_bila_data_berubah():
    at = run_app(admin=True, menu="✍️ Input & Koreksi Transaksi")
    [t for t in at.text_input if t.label == "Keterangan"][0].input("x")
    reads = {"n": 0}

    def ubah(worksheet):
        # Baca ke-1 = saat halaman dimuat; baca ke-2 = pemeriksaan sebelum simpan.
        if worksheet == "transaksi":
            reads["n"] += 1
            if reads["n"] == 2:
                df = fg.STORE["transaksi"].copy()
                df.loc[len(df)] = [99, AKTIF, "2026-10-10", "Pemasukan", "Oven", "orang lain", 1]
                fg.STORE["transaksi"] = df

    fg.HOOKS["before_read"] = ubah
    [b for b in at.button if b.label == "Simpan Pemasukan"][0].click().run()
    assert not at.exception, at.exception
    assert reads["n"] == 2
    assert "transaksi" not in fg.WRITES
    assert any("DIBATALKAN" in e.value for e in at.error)
    assert len(fg.STORE["transaksi"]) == 9  # data orang lain tetap ada


def test_simpan_berhasil_bila_tidak_ada_perubahan_lain():
    at = run_app(admin=True, menu="✍️ Input & Koreksi Transaksi")
    [t for t in at.text_input if t.label == "Keterangan"][0].input("Jasa oven")
    [b for b in at.button if b.label == "Simpan Pemasukan"][0].click().run()
    assert not at.exception, at.exception
    assert fg.WRITES == ["transaksi"]
    assert fg.STORE["transaksi"].iloc[-1]["keterangan"] == "Jasa oven"


def test_koreksi_transaksi_hanya_ubah_baris_terpilih():
    before = fg.sample_store()["transaksi"]
    at = run_app(admin=True, menu="✍️ Input & Koreksi Transaksi")
    sb = at.selectbox(key="trx_sel")
    opt = [o for o in sb.options if "Beli terpal" in o][0]
    sb.select(opt).run()
    at.selectbox(key=f"trx_k_7").select("Combine - Suku Cadang")
    [b for b in at.button if b.label == "Simpan Koreksi"][0].click().run()
    assert not at.exception, at.exception
    after = fg.STORE["transaksi"]
    assert after.loc[6, "kategori"] == "Combine - Suku Cadang"
    assert after.loc[6, "jumlah"] == 9000000000
    others = [i for i in range(len(before)) if i != 6]
    assert core.frames_equal(after.iloc[others], before.iloc[others])


def test_tutup_buku_saldo_minus_tidak_error():
    at = run_app(admin=True, menu="🔴 Tutup Buku Musim")
    assert not at.exception
    assert any(n.label.startswith("Saldo yang dialihkan") for n in at.number_input)


def test_ekspor():
    from kas_export import excel_cadangan, excel_laporan, pdf_laporan
    store = fg.sample_store()
    raw = {n: core.prepare_raw(n, store[n])[0] for n in core.SCHEMAS}
    r = core.hitung_ringkasan(raw, AKTIF, 233235079)
    assert excel_laporan(r)[:2] == b"PK"
    assert excel_cadangan(raw)[:2] == b"PK"
    assert pdf_laporan(r)[:4] == b"%PDF"


def test_rekap_anggota_gabung_nama():
    store = fg.sample_store()
    raw = {n: core.prepare_raw(n, store[n])[0] for n in core.SCHEMAS}
    rek = core.rekap_anggota(raw)
    siti = rek[rek["Nama"].str.lower() == "siti"]
    assert len(siti) == 1 and siti.iloc[0]["Sisa Pestisida"] == 250000
