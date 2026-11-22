# 🕌 Jadwal Waktu Sholat — Masjid Darussalam

Aplikasi web (Streamlit) untuk menampilkan jadwal sholat masjid, bisa dibuka
dari HP, laptop, maupun TV/proyektor masjid.

## Fitur
- **Jadwal Hari Ini**: jam berjalan, tanggal Masehi & Hijriah, hitung mundur ke
  waktu sholat berikutnya, hitung mundur iqamah setelah adzan, teks pengumuman berjalan.
  Hari Jumat, Dzuhur otomatis tertulis "Jum'at".
- **Mode layar TV**: buka alamat aplikasi ditambah `?tampilan=tv`
  (contoh `https://nama-aplikasi.streamlit.app/?tampilan=tv`), lalu tekan F11.
  Jadwal berganti otomatis tiap tengah malam.
- **Jadwal Bulanan**: tabel satu bulan + unduh CSV (bisa dicetak lewat Excel).
- **Pengaturan Pengurus** (pakai PIN): lokasi/koordinat masjid, zona waktu,
  koreksi menit tiap waktu, jeda iqamah, koreksi tanggal Hijriah, pengumuman,
  dan jadwal petugas Jum'at (khatib, imam, muadzin).

Metode hitung: kriteria Kemenag RI — Subuh 20°, Isya 18°, Ashar Syafi'i,
Imsak = Subuh − 10 menit, ihtiyat 2 menit. Tidak butuh internet/API luar.

## Cara online-kan (gratis, Streamlit Community Cloud)
1. Masuk ke https://share.streamlit.io dengan akun GitHub.
2. **Create app** → pilih repo ini, branch, dan *Main file path*
   `masjid-darussalam/app.py`.
3. Di **Advanced settings → Secrets**, isi PIN pengurus:
   ```
   PIN_PENGURUS = "ganti-dengan-pin-rahasia"
   ```
   (Tanpa ini PIN bawaan adalah `1234`.)
4. Bagikan link aplikasi ke pengurus. Di HP bisa "Tambahkan ke Layar Utama"
   supaya seperti aplikasi.

## Penting: menyimpan pengaturan secara permanen
Pengaturan disimpan di file `pengaturan_masjid.json`. Di Streamlit Cloud file ini
**bisa ter-reset saat aplikasi di-restart**. Agar permanen:
setelah mengatur, klik **"Cadangkan pengaturan (JSON)"**, lalu unggah file itu ke
folder `masjid-darussalam/` di GitHub (Add file → Upload files). Aplikasi akan
memakainya sebagai pengaturan awal.

## Menjalankan di komputer sendiri
```bash
pip install -r requirements.txt
streamlit run app.py
```
