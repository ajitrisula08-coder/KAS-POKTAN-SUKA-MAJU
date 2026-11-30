"""Ekspor laporan ke Excel dan PDF."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

from kas_core import Ringkasan, buku_kas, clean_id, format_rp, laba_unit


def _sheet_name(name: str) -> str:
    for ch in "[]:*?/\\":
        name = name.replace(ch, "-")
    return name[:31]


def excel_laporan(r: Ringkasan) -> bytes:
    buf = io.BytesIO()
    ringkas = pd.DataFrame({
        "Uraian": [
            "Musim", "Saldo Awal", "Total Pemasukan", "Total Pengeluaran", "Saldo Akhir",
            "Pemasukan Combine", "Pemasukan Rotavator", "Pemasukan Pestisida",
            "Pemasukan Oven", "Pemasukan Kredit (DP + Cicilan)", "Pemasukan Lainnya",
            "Sisa Tagihan Pestisida", "Sisa Piutang Kredit",
        ],
        "Nilai": [
            r.musim, r.saldo_awal, r.total_pemasukan, r.total_pengeluaran, r.saldo_akhir,
            r.per_kategori.get("Combine", 0), r.per_kategori.get("Rotavator", 0),
            r.per_kategori.get("Pestisida", 0), r.per_kategori.get("Oven", 0),
            r.kredit_masuk, r.pemasukan_lain, r.sisa_pestisida, r.sisa_piutang,
        ],
    })
    buku = buku_kas(r)
    if not buku.empty:
        buku = buku[["id", "tanggal", "jenis", "kategori", "keterangan", "masuk", "keluar", "saldo"]]
        buku["id"] = buku["id"].map(clean_id)
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        ringkas.to_excel(xw, sheet_name="Ringkasan", index=False)
        buku.to_excel(xw, sheet_name="Buku Kas", index=False)
        if not r.pestisida.empty:
            r.pestisida.to_excel(xw, sheet_name="Pestisida", index=False)
        if not r.kredit.empty:
            r.kredit.to_excel(xw, sheet_name="Kredit", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col) + 2
                ws.column_dimensions[col[0].column_letter].width = min(width, 60)
                for c in col:
                    if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                        if abs(c.value) >= 1000:
                            c.number_format = '#,##0'
    return buf.getvalue()


def excel_cadangan(raw: dict) -> bytes:
    """Salinan apa adanya seluruh worksheet (untuk cadangan)."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in raw.items():
            df.to_excel(xw, sheet_name=_sheet_name(name), index=False)
    return buf.getvalue()


def _latin(text) -> str:
    return str(text).encode("latin-1", "replace").decode("latin-1")


def pdf_laporan(r: Ringkasan, nama_poktan="POKTAN SUKA MAJU") -> bytes:
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_fill_color(10, 25, 47)
    pdf.rect(0, 0, 210, 28, "F")
    pdf.set_text_color(34, 211, 238)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_xy(10, 7)
    pdf.cell(0, 8, _latin(f"LAPORAN KAS {nama_poktan}"))
    pdf.set_text_color(220, 230, 240)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(10, 16)
    pdf.cell(0, 6, _latin(f"Musim: {r.musim}   |   Dicetak: {datetime.now():%d-%m-%Y %H:%M}"))
    pdf.set_text_color(20, 20, 20)
    pdf.set_y(34)

    def judul(teks):
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(8, 145, 178)
        pdf.cell(0, 7, _latin(teks), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(20, 20, 20)

    def baris(label, nilai, tebal=False):
        pdf.set_font("Helvetica", "B" if tebal else "", 10)
        pdf.cell(110, 7, _latin(label), border="B")
        pdf.cell(80, 7, _latin(nilai), border="B", align="R", new_x="LMARGIN", new_y="NEXT")

    judul("Ringkasan Kas")
    baris("Saldo awal musim", format_rp(r.saldo_awal))
    baris("Total pemasukan", format_rp(r.total_pemasukan))
    baris("Total pengeluaran", format_rp(r.total_pengeluaran))
    baris("SALDO AKHIR KAS", format_rp(r.saldo_akhir), tebal=True)

    judul("Pemasukan per Sumber")
    for k in ["Combine", "Rotavator", "Pestisida", "Oven"]:
        baris(k, format_rp(r.per_kategori.get(k, 0)))
    baris("Kredit barang & cicilan", format_rp(r.kredit_masuk))
    baris("Pemasukan lainnya", format_rp(r.pemasukan_lain))

    judul("Laba per Unit Usaha")
    for unit in ["Combine", "Rotavator", "Oven"]:
        lu = laba_unit(r, unit)
        baris(f"{unit}: pendapatan {format_rp(lu['pendapatan'])} - biaya {format_rp(lu['biaya'])}",
              format_rp(lu["laba"]))

    judul("Tagihan & Piutang")
    baris("Sisa tagihan pestisida", format_rp(r.sisa_pestisida))
    baris("Sisa piutang kredit barang", format_rp(r.sisa_piutang))

    buku = buku_kas(r)
    judul("Buku Kas")
    pdf.set_font("Helvetica", "B", 8)
    widths = [20, 70, 32, 32, 36]
    heads = ["Tanggal", "Keterangan", "Masuk", "Keluar", "Saldo"]
    pdf.set_fill_color(224, 247, 250)
    for w, h in zip(widths, heads):
        pdf.cell(w, 6, h, border=1, fill=True, align="C")
    pdf.ln()
    pdf.set_font("Helvetica", "", 7.5)
    for _, row in buku.iterrows():
        ket = f"{row['kategori']}: {row['keterangan']}"
        if len(ket) > 52:
            ket = ket[:50] + ".."
        vals = [
            str(row["tanggal"])[:10], ket,
            format_rp(row["masuk"]) if row["masuk"] else "",
            format_rp(row["keluar"]) if row["keluar"] else "",
            format_rp(row["saldo"]),
        ]
        for i, (w, v) in enumerate(zip(widths, vals)):
            pdf.cell(w, 5.5, _latin(v), border=1, align="L" if i < 2 else "R")
        pdf.ln()

    pdf.ln(10)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(95, 6, "Ketua,", align="C")
    pdf.cell(95, 6, "Bendahara,", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(18)
    pdf.cell(95, 6, "(..............................)", align="C")
    pdf.cell(95, 6, "(..............................)", align="C")
    return bytes(pdf.output())
