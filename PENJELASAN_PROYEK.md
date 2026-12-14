# Penjelasan Proyek untuk Laporan dan Presentasi — Studi Kasus Gunung Arjuno

## 1. Permasalahan

Pada operasi evakuasi pendaki di **Gunung Arjuno (3.339 mdpl, Jawa Timur)**, jalur pintas dengan jumlah pos paling sedikit (misalnya melalui *Jalur Pintas Batu Besar*) sering kali memiliki beban medan berbatu yang sangat berat, sementara jalur cepat lainnya melintasi medan curam, aliran *Sungai Welirang*, atau punggungan tepi jurang yang sangat berbahaya saat hujan lebat dan kabut tebal.

Agen cerdas SAR harus:
1. Menyaring kelayakan seluruh jalur secara logis menggunakan **Forward Chaining (R1–R5)** berdasarkan fakta medan dan cuaca.
2. Mencari rute evakuasi aman dengan akumulasi beban terendah menggunakan **A* Search** berbantu heuristic geografis **Haversine (km)**, lalu membandingkannya dengan **Breadth-First Search (BFS)** di atas peta satelit **Google Maps POV**.

## 2. PEAS

| Komponen | Implementasi pada Gunung Arjuno |
|---|---|
| **Performance** | Tidak melintasi jalur tertutup (R1–R4/manual); mencapai basecamp tujuan; meminimalkan akumulasi cost evakuasi |
| **Environment** | Graf 11 pos GPS asli Gunung Arjuno (`dataset_pos_arjuno.csv`) dan 20 jalur dua arah (`dataset_jalur_arjuno.csv`) dengan elevasi, jarak km, beban medan, fakta bahaya, dan kondisi cuaca |
| **Actuators** | Visualisasi overlay rute A* & BFS serta penutupan jalur di atas Google Maps (Hybrid/Satellite/Terrain), laporan teks, dan ekspor JSON |
| **Sensors** | Input dataset CSV (GPS & medan), pemilihan skenario cuaca, pos awal/tujuan, serta penutupan jalur manual oleh operator SAR |

## 3. Dataset Eksternal CSV

1. `data/dataset_pos_arjuno.csv`: memuat 11 pos Gunung Arjuno lengkap dengan `id_pos`, `nama_pos`, `latitude`, `longitude`, `elevasi_mdpl`, dan `tipe_pos` (`puncak`, `pos_transit`, `basecamp`), meliputi koridor **Tretes (`P08`)** dan **Purwosari (`P11`)**.
2. `data/dataset_jalur_arjuno.csv`: memuat 20 segmen jalur dua arah (`id_jalur`, `pos_asal`, `pos_tujuan`, `jarak_km`, `beban_medan`, `fakta_medan`, `keterangan`) yang dibaca secara dinamis menggunakan `pandas`.

## 4. Forward Chaining (R1–R5)

Mesin inferensi menerapkan aturan positif hingga mencapai *fixed point*, kemudian mengevaluasi negasi terstratifikasi pada aturan `R5`:

| Aturan | Premis | Kesimpulan | Contoh Segmen di Gunung Arjuno |
|---|---|---|---|
| **R1** | `hujan_lebat AND medan_curam` | `risiko_longsor` | `P01 ↔ P03` (Puncak–Pondokan), `P01 ↔ P09` (Puncak–Lali Jiwo) |
| **R2** | `hujan_lebat AND jalur_sungai` | `risiko_banjir_bandang` | `P05 ↔ P06`, `P06 ↔ P07`, `P06 ↔ P08` (Jalur Sungai Welirang) |
| **R3** | `kabut_tebal AND tepi_jurang` | `risiko_tersesat_jatuh` | `P03 ↔ P04`, `P04 ↔ P05`, `P04 ↔ P06`, `P03 ↔ P09` |
| **R4** | `risiko_longsor` / `risiko_banjir_bandang` / `risiko_tersesat_jatuh` | `JALUR_DITUTUP` | Seluruh segmen berisiko dihilangkan dari graf pencarian |
| **R5** | `kabut_tebal AND NOT JALUR_DITUTUP` | `PENALTI_KECEPATAN (+1)` | Seluruh segmen aman yang tetap terbuka saat kabut |

## 5. A* Search dengan Heuristic Haversine vs BFS

- **A* Search** menggunakan priority queue dengan fungsi evaluasi $f(n) = g(n) + h(n)$, di mana $g(n)$ adalah akumulasi cost aktual (`jarak_km + beban_medan + penalti_kabut`) dan $h(n)$ adalah jarak garis lurus permukaan bumi (**Haversine** dalam km) menuju koordinat GPS tujuan.
- Karena setiap jalur pendakian memiliki `jarak_km >= Haversine(u, v)`, heuristic $h(n)$ memenuhi sifat **admissible** dan **konsisten**, sehingga A* menjamin solusi optimal (diverifikasi terhadap oracle independen Floyd–Warshall pada seluruh 11×11 pasangan pos).
- **BFS** menggunakan antrean FIFO dan hanya meminimalkan jumlah segmen (langkah) tanpa mempertimbangkan jarak maupun beban medan.

### Perbandingan pada Skenario Ekstrem (`P01` Puncak Arjuno → `P08` Basecamp Tretes)
- **Jalur Ditutup Otomatis**: 9 dari 20 jalur ditutup oleh aturan R1–R4.
- **BFS**: memilih `P01 → P04 (Jalur Pintas Batu Besar) → P08` (2 langkah), total cost = **23.7**.
- **A***: memilih `P01 → P02 (Lembah Kidang) → P03 (Pos Pondokan) → P05 (Pos Kop-Kopan) → P07 (Pos Pet Bocor) → P08 (Basecamp Tretes)` (5 langkah), total cost = **19.33**.
- **Keunggulan A***: menghemat **4.37 indeks beban (18.4%)** dibandingkan BFS pada kondisi cuaca ekstrem.

## 6. Rencana Demonstrasi Singkat

1. Jalankan `python main.py` untuk membuka dashboard **Google Hybrid** Gunung Arjuno pada skenario **Ekstrem** dalam mode **Keduanya (A* vs BFS)**.
2. Tunjukkan 9 garis merah putus-putus (jalur ditutup oleh Forward Chaining) serta perbandingan visual poliline **hijau (A*, cost 19.33)** vs **oranye (BFS, cost 23.7)**.
3. Ganti gaya peta ke **Satelit** dan **Terrain** untuk melihat kontur asli Gunung Arjuno.
4. Ganti cuaca ke **Cerah** (jalur curam & Sungai Welirang terbuka, A* turun menjadi cost **11.41** vs BFS **21.7**), lalu coba tujuan **P11 BC Purwosari**.
5. Klik garis jalur `P05 – P07` langsung di peta untuk menutupnya secara manual dan lihat agen melakukan perencanaan ulang (*re-planning*) seketika.
6. Buka tab **Jalur**, **Detail A***, dan **Pengujian** (atur input cuaca/pos/jalur diblokir manual lalu klik tombol **Jalankan** di bar atas untuk menampilkan hasil di tabel GUI sekaligus menyimpannya ke folder `pengujian/`), lalu klik **Ekspor** untuk menyimpan JSON.
