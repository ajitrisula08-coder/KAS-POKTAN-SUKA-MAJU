"""Perhitungan waktu sholat dan kalender Hijriah.

Metode mengikuti kriteria Kementerian Agama RI:
- Subuh  : matahari 20 derajat di bawah ufuk
- Isya   : matahari 18 derajat di bawah ufuk
- Ashar  : panjang bayangan = 1 x tinggi benda + bayangan saat zawal (Syafi'i)
- Imsak  : 10 menit sebelum Subuh
- Dhuha  : matahari 4,5 derajat di atas ufuk
- Ihtiyat: +2 menit (Terbit -2 menit), dibulatkan ke menit
"""

import math
from datetime import date, datetime, timedelta

NAMA_WAKTU = ["Imsak", "Subuh", "Terbit", "Dhuha", "Dzuhur", "Ashar", "Maghrib", "Isya"]
WAKTU_SHOLAT = ["Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya"]

BULAN_HIJRIAH = [
    "Muharram", "Safar", "Rabiul Awal", "Rabiul Akhir", "Jumadil Awal",
    "Jumadil Akhir", "Rajab", "Syaban", "Ramadhan", "Syawal",
    "Dzulqaidah", "Dzulhijjah",
]
BULAN_MASEHI = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
    "Agustus", "September", "Oktober", "November", "Desember",
]
NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Ahad"]


# ------------------------------------------------------------
# Trigonometri dalam derajat
# ------------------------------------------------------------
def _sin(d): return math.sin(math.radians(d))
def _cos(d): return math.cos(math.radians(d))
def _tan(d): return math.tan(math.radians(d))
def _asin(x): return math.degrees(math.asin(max(-1.0, min(1.0, x))))
def _acos(x): return math.degrees(math.acos(max(-1.0, min(1.0, x))))
def _atan2(y, x): return math.degrees(math.atan2(y, x))
def _acot(x): return math.degrees(math.atan(1.0 / x))
def _fix(a, b): return a - b * math.floor(a / b)


def _julian(y, m, d):
    if m <= 2:
        y -= 1
        m += 12
    a = math.floor(y / 100)
    b = 2 - a + math.floor(a / 4)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


def _posisi_matahari(jd):
    """Kembalikan (deklinasi, equation of time dalam jam)."""
    d = jd - 2451545.0
    g = _fix(357.529 + 0.98560028 * d, 360)
    q = _fix(280.459 + 0.98564736 * d, 360)
    lam = _fix(q + 1.915 * _sin(g) + 0.020 * _sin(2 * g), 360)
    e = 23.439 - 0.00000036 * d
    ra = _fix(_atan2(_cos(e) * _sin(lam), _cos(lam)) / 15.0, 24)
    eqt = q / 15.0 - ra
    decl = _asin(_sin(e) * _sin(lam))
    return decl, eqt


def hitung_waktu(tanggal: date, lintang: float, bujur: float, zona: float,
                 ketinggian: float = 0.0, koreksi: dict | None = None,
                 ihtiyat: int = 2) -> dict:
    """Hitung waktu sholat untuk satu tanggal.

    Hasil berupa dict {nama_waktu: "HH:MM"}.
    `koreksi` = koreksi tambahan dalam menit per waktu (boleh negatif).
    """
    koreksi = koreksi or {}
    jd0 = _julian(tanggal.year, tanggal.month, tanggal.day) - bujur / (15.0 * 24.0)

    def tengah_hari(t):
        _, eqt = _posisi_matahari(jd0 + t)
        return _fix(12 - eqt, 24)

    def waktu_sudut(sudut, t, sebelum_zawal):
        decl, _ = _posisi_matahari(jd0 + t)
        noon = tengah_hari(t)
        nilai = (-_sin(sudut) - _sin(decl) * _sin(lintang)) / (_cos(decl) * _cos(lintang))
        selisih = _acos(nilai) / 15.0
        return noon - selisih if sebelum_zawal else noon + selisih

    def waktu_ashar(faktor, t):
        decl, _ = _posisi_matahari(jd0 + t)
        sudut = -_acot(faktor + _tan(abs(lintang - decl)))
        return waktu_sudut(sudut, t, False)

    sudut_terbit = 0.833 + 0.0347 * math.sqrt(max(ketinggian, 0))

    # Perkiraan awal (jam lokal matahari), lalu diperhalus dua kali.
    t = {"Subuh": 5, "Terbit": 6, "Dhuha": 6.5, "Dzuhur": 12,
         "Ashar": 13, "Maghrib": 18, "Isya": 18}
    for _ in range(2):
        p = {k: v / 24.0 for k, v in t.items()}
        t = {
            "Subuh": waktu_sudut(20.0, p["Subuh"], True),
            "Terbit": waktu_sudut(sudut_terbit, p["Terbit"], True),
            "Dhuha": waktu_sudut(-4.5, p["Dhuha"], True),
            "Dzuhur": tengah_hari(p["Dzuhur"]),
            "Ashar": waktu_ashar(1, p["Ashar"]),
            "Maghrib": waktu_sudut(sudut_terbit, p["Maghrib"], False),
            "Isya": waktu_sudut(18.0, p["Isya"], False),
        }

    # Konversi ke jam lokal zona waktu.
    lokal = {k: v + zona - bujur / 15.0 for k, v in t.items()}
    menit = {}
    for nama, jam in lokal.items():
        m = jam * 60.0
        if nama == "Terbit":
            m = math.floor(m - ihtiyat)
        else:
            m = math.ceil(m + ihtiyat)
        menit[nama] = m
    menit["Imsak"] = menit["Subuh"] - 10

    hasil = {}
    for nama in NAMA_WAKTU:
        m = int(menit[nama] + int(koreksi.get(nama, 0) or 0)) % (24 * 60)
        hasil[nama] = f"{m // 60:02d}:{m % 60:02d}"
    return hasil


# ------------------------------------------------------------
# Kalender Hijriah (algoritma aritmetika / tabular)
# ------------------------------------------------------------
def ke_hijriah(tanggal: date, koreksi_hari: int = 0):
    """Konversi tanggal Masehi ke Hijriah (tahun, bulan 1-12, hari)."""
    tanggal = tanggal + timedelta(days=koreksi_hari)
    jdn = tanggal.toordinal() + 1721425
    l = jdn - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    bulan = (24 * l) // 709
    hari = l - (709 * bulan) // 24
    tahun = 30 * n + j - 30
    return tahun, bulan, hari


def format_hijriah(tanggal: date, koreksi_hari: int = 0) -> str:
    th, bl, hr = ke_hijriah(tanggal, koreksi_hari)
    return f"{hr} {BULAN_HIJRIAH[bl - 1]} {th} H"


def format_masehi(tanggal: date) -> str:
    return (f"{NAMA_HARI[tanggal.weekday()]}, {tanggal.day} "
            f"{BULAN_MASEHI[tanggal.month - 1]} {tanggal.year}")


def jam_ke_menit(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def waktu_berikutnya(jadwal: dict, sekarang: datetime):
    """Kembalikan nama waktu sholat berikutnya pada hari ini, atau None."""
    menit_now = sekarang.hour * 60 + sekarang.minute
    for nama in WAKTU_SHOLAT:
        if jam_ke_menit(jadwal[nama]) > menit_now:
            return nama
    return None
