# Peak View Detector

Deteksi peak viewer dari 4 live stream (BOG-YT, BOG-TT, MPL ID-YT, MPL ID-TT) lewat OCR screenshot, dengan segmentasi manual via tombol Next/Prev.

## Setup

OCR memakai RapidOCR (ONNX) yang ikut ter-install lewat pip, jadi tidak perlu install engine OCR terpisah.

### 1. Install Python dependencies
```powershell
pip install -r requirements.txt
```

Atau jalankan `setup.bat` untuk membuat venv otomatis (`run.bat` untuk menjalankan app).

### 2. Jalankan
```powershell
python main.py
```

## Cara Pakai

1. **Setup tampilan layar**: buka 4 tab live stream, tile/split jadi 2x2 grid agar angka viewer keempatnya kelihatan.
2. **Jalankan `python main.py`** - kalau pertama kali, window fullscreen muncul untuk kalibrasi.
3. **Kalibrasi**: drag kotak satu per satu di angka viewer:
   - Kotak 1: BOG-YouTube
   - Kotak 2: BOG-Tiktok
   - Kotak 3: MPL ID-YouTube
   - Kotak 4: MPL ID-Tiktok

   Tekan **S** untuk skip source (kalau cuma butuh 1-3 source aja), **R** untuk reset semua, **Enter** untuk simpan, **Esc** untuk batal.

   Source yang di-skip tidak akan di-OCR & tidak muncul di GUI, tapi tetap ada kolomnya di file export (isi 0) supaya match spreadsheet utama.
4. **Window kecil** muncul di pojok (always-on-top):
   - Segment aktif di atas (mulai dari "Waiting Screen")
   - Live values 4 sumber update tiap 1 detik
   - Peak yang tercatat ditampilkan
5. **Tekan `Next >`** saat segment berganti. Peak segment sebelumnya tersimpan.
   - `< Prev` untuk koreksi kalau salah pencet.
   - `Reset Current` untuk clear peak segment yang lagi aktif (kalau ke-pollute karena salah pencet Next).
6. **Auto-save**: file `output/peak_YYYY-MM-DD_HHMM.txt` otomatis di-update setiap kali pencet Next/Prev/Reset, plus tiap ~10 detik selama segment berjalan. Aman dari crash.
7. **Akhir event** tinggal buka file auto-save itu, atau pencet `Export TXT (save as)` untuk simpan snapshot dengan timestamp baru.
   - Format tab-separated, langsung paste ke Google Sheet/Excel.

### Koreksi salah pencet Next

Misal pas di "Waiting Screen" tidak sengaja pencet Next:
1. Pencet `< Prev` untuk balik ke Waiting Screen
2. Nanti pas event sampai TVC beneran, navigate ke TVC, **pencet `Reset Current`** untuk clear data yang tadi nyasar
3. Lanjut normal

## File Output

```
Segmen          BOG-YT  BOG-TT  MPL-YT  MPL-TT  TOTAL
Waiting Screen  1234    567     890     123     2814
TVC             2100    890     ...
```

## Laporan Excel

Tombol **Report** membuat `output/laporan_peak_YYYY-MM-DD_HHMM.xlsx` dari peak yang sedang aktif:

- **Ringkasan**: highlight (peak tertinggi, segmen & channel paling rame, rata-rata), tabel perbandingan channel, dan bar chart (satu warna + nama per channel).
- **Detail**: tabel peak per segmen + bar chart horizontal dengan nama segmen di tiap bar. Segmen yang semua channel-nya 0 dilewati.
- **Timeline**: kurva penonton per source sepanjang event (hanya muncul kalau ada data timeline). Periode OCR gagal tampil bolong; sesi panjang di-downsample otomatis (maks 5.000 titik).

## Timeline log & warning OCR

- Selama app jalan, nilai viewer yang sudah dibersihkan dicatat tiap 5 detik ke `output/timeline_YYYY-MM-DD_HHMM.csv` (kolom: `timestamp, segment, <source...>, flags`).
- Pembersihan memakai filter anti-spike yang sama dengan peak (median 7 sampel, cek kesepakatan ±5%, lonjakan/penurunan >1.3x harus konsisten 3 siklus). Nilai yang ditolak ditandai `held`/`gap` di kolom `flags`.
- Kalau OCR gagal baca sebentar, nilai terakhir dipertahankan (`held`). Setelah 5 detik tanpa bacaan valid, kolom source dikosongkan (`gap`), grafik dan web menampilkan bolong/`--`, dan peak yang sudah tercatat tetap.
- Label source di window berubah **kuning** kalau 5 detik tanpa bacaan valid dan **merah** setelah 15 detik (stream mati, window tertutup, atau kotak kalibrasi geser). Kembali normal otomatis saat bacaan pulih.
- Kalau source diubah atau recalibrate di tengah event, CSV baru (`..._2.csv`) dimulai; Report memakai CSV terbaru.

## Web lokal (Go to web)

Tombol **Go to web** menjalankan server kecil di dalam PeakView (tanpa internet, tanpa install tambahan), membuka dashboard di browser laptop, dan menampilkan **QR code** untuk HP.

- **Tab Kontrol** (otomatis di HP): segmen aktif, tombol Prev/Next besar, daftar segmen yang bisa di-tap, viewer per source + indikator OCR. Ganti segmen dari HP langsung mengubah GUI, dan sebaliknya.
- **Tab Dashboard** (laptop): kartu viewer & peak, grafik timeline live dengan penanda ganti segmen, tabel peak per segmen, tombol **Download Excel**.
- Port dipilih otomatis oleh OS, jadi tidak bentrok dengan program lain atau instance lain.
- Akses dilindungi **token acak per sesi** (ada di URL/QR). Request tanpa token ditolak. Token berganti setiap server dijalankan ulang.
- HP dan laptop harus di WiFi yang sama. Saat Windows Firewall bertanya, pilih **Private**. Kalau WiFi memblokir antar-perangkat, pakai hotspot HP.
- Koneksi memakai HTTP biasa (tanpa enkripsi): pakai di jaringan yang dipercaya, jangan bagikan URL/QR, dan tekan **Stop server** di dialog setelah selesai. Hilangkan centang "Akses dari HP" untuk membatasi ke laptop saja.
- Web hanya bisa **ganti segmen dan membaca data**. Kalibrasi, edit source/segment, reset, dan start/stop tetap lewat GUI.

Tes otomatis: `peakview-env\Scripts\python -m pip install -r requirements-dev.txt`, lalu `peakview-env\Scripts\python -m pytest`.

## Catatan

- Kalau angka viewer salah ke-OCR (misal "1.2K" malah jadi 12), recalibrate dan pastikan kotak benar-benar pas dengan angka (jangan ada ikon mata atau teks lain di dalam kotak).
- Format yang didukung: angka biasa (`1234`, `1,234`, `1.234`), suffix K/M (`1.2K`, `1,2K`, `1.5M`), suffix `rb`/`jt` (`850 rb`, `2 jt`), boleh diikuti label `menonton`, `penonton`, `watching`, atau `viewers` (juga kalau menempel, misalnya `5Kpenonton`).
- Angka desimal tanpa suffix (`1.5`, `1,5`) sengaja tidak dibaca, supaya tidak berubah jadi 15 kalau huruf `K`-nya hilang.
- Segment list (31 segment) untuk format BO3. Kalau perlu BO5/BO7, edit `segments.py` range loop.
