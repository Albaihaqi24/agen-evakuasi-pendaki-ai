# Mountain SAR Evacuation AI — Studi Kasus Gunung Arjuno (Jawa Timur)

Mini Project Artificial Intelligence • Python • Forward Chaining (R1–R5) + A* Search (Haversine) vs BFS • POV Google Maps (`tkintermapview`)

Aplikasi agen cerdas evakuasi pendaki yang diimplementasikan pada studi kasus nyata **Gunung Arjuno (3.339 mdpl, Jawa Timur)** menggunakan dataset eksternal berformat `.csv` (koordinat GPS & elevasi 11 pos pendakian + 20 segmen jalur evakuasi) dan visualisasi interaktif **Google Maps (Hybrid / Satellite / Terrain / Standar)** secara langsung tanpa memerlukan API Key.

## Mulai di Windows / VS Code

1. Instal Python **3.10 atau lebih baru** (dengan opsi **Add Python to PATH** dan **Tcl/Tk** aktif).
2. Buka folder `mountain-sar-evacuation-ai` di VS Code lalu instal dependensi:

```powershell
pip install -r requirements.txt
```

3. Jalankan dashboard interaktif Google Maps POV:

```powershell
python main.py
```

Atau klik dua kali `JALANKAN_WINDOWS.bat`.

## Cara Menggunakan Dashboard (POV Google Maps)

- **Cuaca**: Pilih `cerah`, `hujan`, `kabut`, atau `ekstrem` (default: `ekstrem`).
- **Pos Awal & Tujuan**: Default `P01 - Puncak Arjuno (Ogal-Agil)` menuju `P08 - Basecamp Tretes` (juga tersedia jalur selatan menuju `P11 - Basecamp Purwosari`).
- **Mode Rute**:
  - `Bandingkan (A* vs BFS)` (default): Menampilkan rute **A*** (hijau) dan **BFS** (oranye/amber) sekaligus di atas peta satelit.
  - `A*`: Hanya rute optimal berbobot A*.
  - `BFS`: Hanya rute jumlah langkah minimum BFS.
- **POV Peta**: Ganti tampilan peta secara langsung antara **Google Hybrid (Satelit + Label)**, **Google Satellite**, **Google Terrain (Topografi)**, **Google Maps**, dan **OpenStreetMap** tanpa API Key.
- **Interaksi Langsung di Peta**:
  - Klik **garis jalur** pada peta (atau gunakan kontrol pada tab **Forward Chaining**) untuk menutup/membuka jalur secara manual.
  - Klik **pin pos** untuk melihat detail GPS, elevasi (mdpl), dan tipe pos.
  - Scroll mouse untuk zoom, drag untuk menggeser peta, atau klik **Fokus Arjuno** untuk kembali ke pusat Gunung Arjuno.
- **Panel Analisis (3 Tab)**:
  - **Jalur**: Status setiap segmen hasil inferensi Forward Chaining R1–R5 (`Aman`, `Aman, waspada`, atau alasan penutupan) serta biaya; klik ganda untuk menutup/membuka jalur manual.
  - **Detail A***: Tabel `g(n)`, `h(n)` (Haversine km), dan `f(n) = g(n) + h(n)` selama ekspansi simpul A*.
  - **Pengujian**: Tabel pencatat pengujian manual berdasarkan input yang dipilih (cuaca, pos awal/tujuan, mode, jalur diblokir manual) yang menampilkan beban rute, persentase lebih ringan, status `Sesuai`/`Tidak sesuai`, dan waktu proses setelah menekan tombol **Jalankan** di bar atas, sekaligus menyimpan file ke folder `pengujian/`.
- **Ekspor JSON**: Menyimpan hasil simulasi lengkap beserta jejak penalaran ke file `.json`.

## Mode Terminal (CLI) & Pengujian

```powershell
python main.py --cli
python main.py --cli --scenario cerah
python main.py --cli --scenario ekstrem --start P01 --goal P08 --output hasil_tretes.json
python main.py --cli --scenario ekstrem --start P01 --goal P11 --output hasil_purwosari.json
python -m unittest discover -s tests -v
```

## Evaluasi sesuai catatan kuliah

```powershell
python main.py --evaluasi
```

Jika Python belum ada di PATH, gunakan `.\.venv\Scripts\python.exe main.py --evaluasi`.
Laporan teks dan data JSON disimpan dalam folder baru `pengujian/evaluasi_<waktu>/`.

- Evaluasi internal: 20 pengulangan A* dan 20 pengulangan BFS, input tetap ekstrem/P01/P08 tanpa penutupan manual. Lima pemanasan per algoritma tidak masuk statistik. Gunakan `--scenario`, `--start`, dan `--goal` untuk mengganti konfigurasi waktu.
- Waktu diukur terpisah dengan `perf_counter_ns`, pada graf yang sama dan urutan algoritma bergantian. Pengukuran meliputi fungsi pencarian beserta trace dan rekonstruksi rute; dataset, Forward Chaining, oracle, validasi, GUI, dan penyimpanan di luar timer.
- Statistik: mean, median, modus dengan pembulatan 0,001 ms, standar deviasi sampel, rentang, dan SD/mean. Semua modus yang memiliki frekuensi tertinggi dilaporkan; jika semua nilai pembulatan unik, dilaporkan tidak ada modus berulang. Mean, median dan SD memakai durasi asli.
- Kebenaran: 20 variasi kasus (4 cuaca x 5 kasus), termasuk rute normal, penutupan manual, pos terisolasi, dan awal sama dengan tujuan. RR sistem adalah jumlah kasus sesuai dibagi 20; kasus terisolasi benar jika sistem melaporkan tidak ada rute.
- A* dibandingkan dengan biaya minimum Dijkstra; BFS dibandingkan dengan jumlah langkah minimum Dijkstra pada graf berbobot satu. Rute juga diperiksa terhadap graf yang aman. Laporan memisahkan optimalitas biaya A* pada kasus terjangkau dari RR keseluruhan.
- Acuan catatan: halaman 3-5 untuk statistik dan pengulangan input tetap, halaman 5-7 serta 13 untuk RR dan pemilihan evaluasi proyek rute. Haversine adalah heuristic A*; penghematan biaya adalah perbandingan biaya evakuasi. Evaluasi ini tidak memerlukan similarity score tambahan.

Objektif project adalah **minimum bobot evakuasi** (jarak + beban medan + penalti kabut). Kesimpulan waktu dibatasi perangkat dan sesi pengukuran; laporan tidak mengasumsikan stabilitas sebelum melihat variasinya. Setiap eksekusi menyimpan hasil baru dan mengembalikan kode keluar 1 jika ada pemeriksaan kebenaran yang tidak sesuai.

## Ringkasan Hasil Simulasi (`P01` Puncak Arjuno → `P08` Basecamp Tretes)

| Skenario | Jalur Ditutup (R1–R4) | Rute A* (Optimal) | Cost A* | Rute BFS (Langkah Min) | Cost BFS | Hemat A* |
|---|---|---|---:|---|---:|---:|
| Cerah | 0 jalur | `P01 → P03 → P05 → P06 → P07 → P08` (5 langkah) | **11.41** | `P01 → P04 → P08` (2 langkah) | 21.70 | **47.4%** |
| Hujan | 5 jalur (R1 & R2) | `P01 → P02 → P03 → P05 → P07 → P08` (5 langkah) | **14.33** | `P01 → P04 → P08` (2 langkah) | 21.70 | **34.0%** |
| Kabut | 4 jalur (R3) | `P01 → P03 → P05 → P06 → P08` (4 langkah) | **15.55** | `P01 → P04 → P08` (2 langkah) | 23.70 | **34.4%** |
| Ekstrem | 9 jalur (R1, R2, R3) | `P01 → P02 → P03 → P05 → P07 → P08` (5 langkah) | **19.33** | `P01 → P04 → P08` (2 langkah) | 23.70 | **18.4%** |

Pada kondisi **ekstrem**, BFS memilih jalur pintas berbatu berat `P01 → P04 (Jalur Pintas Batu Besar) → P08` hanya karena jumlah segmennya paling sedikit (2 langkah), namun total bebannya mencapai `23.7`. Sebaliknya, A* memilih jalur aman `P01 → P02 → P03 → P05 → P07 → P08` (5 langkah) dengan total beban `19.33` (**hemat 18.4%**).

> Sumber koordinat dan geometri jalur (dicek `2026-12-04`): OpenStreetMap (`openstreetmap.org` `relation/17256644` dan node pos jalur Tretes–Arjuno), GunungBagging (`gunungbagging.com/arjuno/`), serta `data/geometri_jalur.geojson` (`osm_gpx` untuk segmen `J03`–`J07` dan `lurus` untuk segmen lainnya). Hasil pengujian tersimpan otomatis di folder `pengujian/` (`pengujian N.txt`) dan tampil di tabel tab **Pengujian** di dashboard GUI.

## Struktur Proyek

```text
mountain-sar-evacuation-ai/
  main.py
  JALANKAN_WINDOWS.bat
  requirements.txt
  README.md
  PENJELASAN_PROYEK.md
  HASIL_PENGUJIAN.txt
  data/
    dataset_pos_arjuno.csv     11 pos Gunung Arjuno (koordinat, elevasi, sumber, status verifikasi)
    dataset_jalur_arjuno.csv   20 segmen jalur dua arah (jarak km, medan, bahaya, tipe geometri)
    geometri_jalur.geojson     poliline segmen jalur (osm_gpx & lurus) untuk overlay peta
  examples/                    hasil JSON empat skenario cuaca Gunung Arjuno
  pengujian/                   file teks hasil tiap pengujian manual GUI (`pengujian N.txt`)
  src/
    knowledge_base.py          loader CSV & GeoJSON + heuristic Haversine (km)
    reasoning_engine.py        Forward Chaining R1–R5 (stratified negation)
    search_agent.py            A* Search (reopen + stale-entry) & BFS
    simulation.py              integrasi reasoning dan search
    pengujian.py               evaluasi kasus pengujian manual (5 syarat minimal + simpan ke pengujian/)
    route_anim.py              helper animasi poliline & easing rute
    visualizer.py              dashboard Tkinter + POV Google Maps + tab Pengujian
  tests/
    test_agent.py              pengujian dataset, aturan FC, A* vs BFS, & oracle Floyd-Warshall
    test_route_anim.py         pengujian helper animasi poliline multi-titik
```

## Bobot & Heuristic Haversine

- **Bobot Segmen**: `cost(u, v) = jarak_km + beban_medan + penalti_kabut` (kabut menambah `+1` pada setiap jalur terbuka via aturan `R5`; jalur berbahaya ditutup penuh via `R1–R4`).
- **Heuristic A***: `h(n) = Haversine(lat_n, lon_n, lat_goal, lon_goal)` dalam satuan kilometer.
- Seluruh 20 segmen pada `data/dataset_jalur_arjuno.csv` memenuhi syarat fisik `jarak_km >= Haversine(u, v)` karena jalur gunung berbelok-belok lebih panjang dari jarak garis lurus. Dengan ketaksamaan segitiga pada permukaan bola, `h(n)` **terbukti admissible dan konsisten** untuk seluruh 11×11 pasangan pos dan semua skenario cuaca.
