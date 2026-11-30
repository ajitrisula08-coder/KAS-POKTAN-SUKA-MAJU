# KAS POKTAN SUKA MAJU

Aplikasi kas & unit usaha Kelompok Tani Suka Maju (Streamlit + Google Sheets).

## Menu
| Menu | Isi |
|---|---|
| 📊 Dasbor Utama | Saldo akhir, pemasukan/pengeluaran, piutang, grafik, laba per unit, unduh Excel/PDF, kirim ringkasan ke WhatsApp |
| 📒 Buku Kas | Semua transaksi + saldo berjalan, filter tanggal/jenis/kategori, pencarian |
| 🚜 Combine · ⚙️ Rotavator · 🔥 Oven | Pendapatan, biaya unit, laba unit; input pendapatan & biaya |
| 🧪 Pestisida & Kios | Tagihan, pembayaran (termasuk tagihan musim lalu), koreksi/hapus tagihan |
| 💳 Kredit & Cicilan | Kredit barang, angsuran (termasuk kredit musim lalu), koreksi/hapus |
| 👥 Rekap Anggota | Total utang pestisida & kredit per anggota, seluruh musim |
| 💸 Pengeluaran | Rincian pengeluaran per kategori |
| ✍️ Input & Koreksi Transaksi | Transaksi baru (dengan tanggal), koreksi & hapus |
| 🔴 Tutup Buku Musim | Pindah ke musim baru; selisih saldo wajib diberi alasan |
| 🛠️ Pengaturan & Cadangan | Unduh cadangan, saldo awal, log aktivitas, cek kualitas data |

## Pengaturan Secrets (Streamlit Cloud → App → Settings → Secrets)
```toml
PIN_PENGURUS = "ganti-dengan-pin-rahasia"

[connections.gsheets]
# kredensial service account Google (seperti yang sudah dipakai sekarang)
```
Tanpa `PIN_PENGURUS`, mode pengurus **tidak bisa dibuka** (PIN bawaan 1234 sudah dihapus).
Opsional: `SPREADSHEET_URL = "..."` untuk memakai spreadsheet lain.

## Struktur Google Sheets
| Worksheet | Kolom baris pertama |
|---|---|
| settings | key, value |
| transaksi | id, musim, tanggal, jenis, kategori, keterangan, jumlah |
| pestisida | id, musim, no, nama, jumlah_tagihan, jumlah_bayar, status |
| kredit | id, musim, no, nama_anggota, nama_barang, harga_total, dp, angsuran_masuk, status |
| log *(opsional)* | waktu, musim, aksi, detail |

Buat worksheet `log` bila ingin mencatat siapa mengubah apa.

## Keamanan data
* Aplikasi hanya mengubah baris yang Anda edit; baris lain ditulis kembali persis seperti dibaca.
* Sebelum menyimpan, data dibaca ulang. Bila sudah diubah orang lain, penyimpanan dibatalkan.
* Musim arsip hanya bisa dilihat.
* Biaya unit dicatat dengan kategori `Combine - Bahan Bakar`, `Rotavator - Perawatan`, dst.

## Pengembangan
```bash
pip install -r requirements.txt pytest
python -m pytest tests
streamlit run app.py
```
