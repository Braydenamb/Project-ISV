# Validasi awal satu foto — 23 November 2026

## Tujuan dan sumber

Pemeriksaan awal kesesuaian jumlah deteksi pada satu foto asli. Ini **bukan validasi statistik, validasi batas segmentasi, atau kalibrasi fisik**. Foto: `../../foto/WhatsApp Image 2026-11-17 at 19.27.38.jpeg` (3056 × 3056 px). Pemeriksaan visual oleh AI melihat satu butir di dalam foto; acuan ini belum dikonfirmasi oleh pengamat manusia. Tidak tampak penggaris atau acuan ukuran fisik.

## Metode

Analisis dilakukan dengan `particle_counter.py` pada seluruh gambar, tanpa inversi, Gaussian blur 5 × 5, luas minimum 374 px². Threshold tersimpan 150 diuji bersama nilai 140 dan 160. Hash foto, hash kode, parameter dan hasil berada di `../outputs/validation_2026-11-23_single_grain/validation.json`. Direktori `outputs/` diabaikan Git; pindahkan/simpan bukti secara terpisah sebelum membersihkan keluaran atau memindahkan proyek.

## Hasil

| Threshold | Deteksi | Kontur ditolak di batas | Ditolak filter bentuk/latar | Luas kontur diterima |
| ---: | ---: | ---: | ---: | ---: |
| 140 | 1 | 0 | 0 | 12.338,5 px² |
| 150 | 1 | 0 | 0 | 12.247,5 px² |
| 160 | 1 | 0 | 0 | 12.152,5 px² |

Pada threshold 150, jumlah terdeteksi 1 sesuai dengan pengamatan visual AI atas 1 butir; selisih hitung pada contoh ini 0. Dashboard memperlihatkan mask yang secara umum berada pada posisi dan berbentuk seperti butir yang terlihat, tanpa false positive latar yang jelas pada tampilan tersebut. Tampilan kecil ini tidak cukup untuk menilai akurasi batas piksel.

Jumlah tetap 1 pada tiga threshold. Luas berubah 186 px² antara kedua ujung rentang, sekitar 1,52% dari luas pada threshold 150; ini mengukur sensitivitas threshold pada foto yang sama, **bukan** pengulangan pengambilan gambar atau galat terhadap luas fisik sebenarnya.

## Batas dan pekerjaan lanjutan

- Verifikasi manusia atas foto dan jumlah referensi masih diperlukan; belum ada anotasi mask acuan.
- Satu butir terpisah tidak menguji butir bertumpuk, akurasi pada foto padat, atau performa keseluruhan. Foto padat 19.10.09 tampak memiliki butir bersentuhan/bertumpuk, sehingga jumlah pasti sulit ditentukan dari citra itu.
- Belum ada skala fisik, pengukuran galat ukuran, uji pengulangan, atau variasi nyata pencahayaan dan posisi kamera. Jangan melaporkan mm² atau mengklaim seluruh rubrik terpenuhi.
- Untuk eksperimen berikutnya: letakkan butir berjarak dalam satu lapisan, catat jumlah manual, sertakan acuan panjang sebidang, pertahankan kamera dan jarak, lalu rekam pengukuran berulang dan variasi pencahayaan/posisi. Catat kondisi dan parameter pada tiap pengambilan; untuk perubahan resolusi atau jarak, kalibrasi ulang atau verifikasi skala.
- Ekspor percobaan ini (`dashboard.png`, mask, CSV, histogram, `summary.json`) terpisah dari `outputs/manual_photos`; hasil lama tidak ditimpa.
