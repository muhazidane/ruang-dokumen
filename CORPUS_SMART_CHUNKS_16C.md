# Inspeksi chunking 16C sebelum evaluation

Strategi dibekukan pada inspeksi ini; belum ada evaluation AFTER.

| Index | Chunk | Rata-rata karakter | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: |
| old | 141 | 447.79 | 101 | 500 |
| new | 80 | 673.26 | 316 | 1172 |

Section metadata: 80/80.
Target 900; soft max 1200; gabungkan tail <250 dalam section; overlap satu kalimat utuh <=160 karakter, hanya bila muat.
Semua konten dipertahankan dan chunk tetap per halaman. Header/preface digabung ke section pertama, bukan dibuang.

## Contoh lama yang dimulai di tengah kalimat/kata

### 01_SOP_Cuti_dan_Kehadiran.pdf|1|2

```text
an, keterlambatan, pola kerja dari kantor maupun dari rumah,
serta kondisi khusus yang dapat memengaruhi jadwal kerja karyawan tetap dan kontrak.
Definisi Kunci
• Cuti terencana: cuti yang tanggalnya dapat diketahui dan diajukan sebelum hari pelaksanaan.
 
• Cuti darurat: ketidakhadiran mendadak karena kondisi yang tidak dapat direncanakan.
 
• WFH reguler: pola kerja dari rumah yang dijadwalkan, bukan pengganti cuti sakit ketika karyawan tidak
 mampu bekerja.
Prinsip Utama
Hak cuti tahunan teta
```

### 01_SOP_Cuti_dan_Kehadiran.pdf|1|3

```text
bukan pengganti cuti sakit ketika karyawan tidak
 mampu bekerja.
Prinsip Utama
Hak cuti tahunan tetap 12 hari kerja setelah masa kerja 3 bulan. Pengajuan terencana minimal 3 hari
kerja sebelumnya. WFH reguler maksimal 2 hari kerja per minggu dan tetap membutuhkan persetujuan
atasan langsung.

```

### 01_SOP_Cuti_dan_Kehadiran.pdf|2|2

```text
ersetujuan tambahan Head of Division.
 
• Cuti setengah hari diperbolehkan untuk blok pagi atau sore dan tetap mengurangi saldo cuti sebesar 0,5
 hari.
• Sisa cuti maksimal 5 hari dapat dibawa ke tahun berikutnya dan harus digunakan paling lambat 31 Maret;
 sisanya hangus kecuali diwajibkan lain oleh hukum.
2.2 Cuti Sakit dan Darurat
• Cuti darurat dapat diajukan pada hari yang sama dengan pemberitahuan kepada atasan sebelum pukul
 09.00.
• Cuti sakit lebih dari 2 hari kerja berturut-turut memer
```

## Lima contoh baru: aturan/exception, prosedur, lintas dokumen

### 02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf|2|2 — 2.2 Perjalanan Dinas

```text
2.2 Perjalanan Dinas • Domestik: minimal 5 hari kerja sebelum keberangkatan.

• Internasional: minimal 10 hari kerja sebelum keberangkatan.

• Semua perjalanan disetujui atasan langsung dan Head of Division.

• Perjalanan internasional darurat kurang dari 10 hari kerja diperbolehkan jika ada alasan bisnis tertulis dan persetujuan Director.

• Uang muka dipertanggungjawabkan maksimal 7 hari kalender setelah kembali.
```

### 06_SOP_Pengadaan_dan_Vendor.pdf|2|2 — 2.2 Vendor Onboarding dan Evaluasi

```text
2.2 Vendor Onboarding dan Evaluasi • Vendor baru harus melalui verifikasi sebelum menerima PO.

• Verifikasi minimal mencakup identitas legal, rekening pembayaran, konflik kepentingan, dan kesesuaian layanan.

• Evaluasi vendor dilakukan minimal satu kali setiap tahun untuk vendor aktif.

• Vendor dapat berstatus Approved, Conditional, Suspended, atau Inactive.

• Vendor dengan akses sistem juga harus memenuhi persyaratan akses vendor pada dokumen keamanan.
```

### 09_Kebijakan_Remote_Work_dan_BYOD.pdf|2|2 — 2.2 BYOD dan Keamanan

```text
2.2 BYOD dan Keamanan • Perangkat pribadi harus terdaftar di IT sebelum mengakses email/VPN perusahaan.

• MFA dan VPN wajib untuk akses jarak jauh ke sistem internal.

• Data sensitif tidak boleh disimpan permanen di storage lokal pribadi; gunakan storage perusahaan.

• Public Wi-Fi hanya boleh digunakan dengan VPN aktif.

• Perangkat tidak boleh dipinjamkan kepada anggota keluarga saat profile kerja masih aktif.
```

### 10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf|2|3 — 2.3 Offboarding

```text
2.3 Offboarding • Knowledge handover ditargetkan selesai minimal 5 hari kerja sebelum hari terakhir jika notice period memungkinkan.

• Akses standar dan VPN dicabut paling lambat akhir hari kerja terakhir.

• Privileged access dapat dicabut lebih awal setelah handover kritis selesai.

• Laptop, kartu akses, dan aset perusahaan dikembalikan paling lambat hari kerja terakhir; karyawan remote dapat menggunakan kurir resmi maksimal 3 hari kerja setelah hari terakhir.

• Klaim biaya bisnis yang masih terbuka tetap mengikuti batas reimbursement 30 hari dari tanggal transaksi, tetapi HR dapat meminta penyelesaian sebelum final clearance.

Akses vs Aset Pencabutan akses dan pengembalian perangkat adalah dua proses berbeda. Keduanya harus selesai agar offboarding dianggap lengkap.
```

### 05_SOP_Komunikasi_dan_Etika_Kerja.pdf|2|3 — 2.3 Konflik Kepentingan dan Hadiah

```text
2.3 Konflik Kepentingan dan Hadiah • Potensi konflik kepentingan dilaporkan ke atasan langsung dan HR sebelum terlibat dalam keputusan terkait.

• Hadiah vendor di atas Rp500.000 wajib dilaporkan kepada HR.

• Selama tender atau pemilihan vendor aktif, hadiah dari vendor peserta tidak boleh diterima tanpa memandang nilai dan harus dilaporkan.

• Pelecehan, intimidasi, diskriminasi, dan pembalasan terhadap pelapor dilarang.

Tender Aktif Aturan hadiah saat tender lebih ketat daripada threshold Rp500.000. Bahkan hadiah bernilai kecil dari vendor peserta harus ditolak/dilaporkan agar keputusan procurement tetap independen.
```
