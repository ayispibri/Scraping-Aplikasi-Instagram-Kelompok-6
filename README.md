# Instagram Comment Scraper & Analytics Dashboard

Proyek pembelajaran Python + Flask + SQLite untuk mengimpor dan menganalisis komentar Instagram secara bertanggung jawab.

Aplikasi ini menyediakan login admin, ringkasan jumlah komentar dan username unik, grafik harian sederhana, tabel komentar, pencarian, filter tanggal/sumber, impor CSV, serta pengumpul komentar melalui Instagram API resmi untuk media yang akun profesional terhubung memang berwenang akses.

> **Batas akses:** tautan Reels @gibran_rakabuming pada tugas adalah unggahan akun lain. Visibilitas publik tidak membuat komentar pada unggahan itu otomatis tersedia melalui API Instagram standar. Pengumpul API di proyek ini tidak mengambil komentar dari akun tersebut. Gunakan dataset demo sintetis atau CSV yang pengguna berhak proses. Jangan mencoba mengambilnya dengan browser automation, scraping HTML, bypass login/CAPTCHA, atau menghindari pembatasan API.

## Fitur

- Login admin dengan password yang disimpan dalam bentuk hash di SQLite.
- Dashboard ringkasan, grafik jumlah komentar per tanggal, pencarian, filter tanggal dan sumber, serta pagination.
- Impor CSV dengan kolom username, komentar, tanggal, dan kolom tambahan opsional.
- Dataset **sintetis** berisi 24 baris untuk latihan; bukan komentar atau akun nyata.
- Skrip koleksi API berbatas jumlah halaman. Tidak mengulang permintaan otomatis bila API menolak atau memberi rate limit.
- Waktu disimpan dan ditampilkan dalam WIB.
- Form web dilindungi CSRF; akses lokal di 127.0.0.1.

## Persyaratan

- Windows 10/11
- Python 3.11 atau lebih baru
- VS Code (opsional, tetapi memudahkan pengeditan)
- Akses internet hanya diperlukan untuk memasang paket Python dan menggunakan Meta API; mode demo/CSV dapat dipakai tanpa token Instagram.

## Menjalankan di Windows

Buka folder proyek di VS Code, lalu pilih **Terminal → New Terminal**. Jalankan perintah berikut dari folder yang berisi app.py:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env

Buka .env dan ganti SECRET_KEY serta ADMIN_PASSWORD dengan nilai milikmu sebelum menjalankan aplikasi. Isi ADMIN_USERNAME sesuai nama login yang diinginkan. Jangan masukkan .env atau token Meta ke GitHub maupun ZIP.

Jalankan server lokal:

    .\.venv\Scripts\python.exe app.py

Buka http://127.0.0.1:5000, lalu login memakai ADMIN_USERNAME dan ADMIN_PASSWORD dari .env. Klik **Muat demo sintetis** untuk mengisi dashboard pertama kali. Tombol tersebut aman dipakai ulang; ID demo mencegah baris yang sama masuk dua kali.

Di VS Code, jika diminta memilih interpreter, pilih .venv\Scripts\python.exe di folder proyek. Server dihentikan dengan Ctrl+C di terminal.

## Impor CSV

Klik **Pilih file CSV → Impor ke dashboard**. Lihat contoh format pada data/demo_comments.csv dan penjelasan lengkap di docs/FORMAT_CSV.md. Kolom wajib:

    username,comment,created_at
    contoh_akun,"Contoh komentar",2026-12-01T10:30:00+07:00

created_at juga dapat bernama date atau timestamp; format YYYY-MM-DD, ISO 8601, dan DD/MM/YYYY didukung. Baris tanpa username, teks komentar, atau tanggal yang dikenali dilewati. ID komentar yang sudah ada tidak dimasukkan ulang.

## Jalur API Meta (opsional)

Jalur ini hanya untuk komentar pada media yang dapat diakses akun Instagram profesional yang terhubung dan memberi izin kepada aplikasi. Pengaturan saat penulisan mengikuti dokumentasi Meta yang diperiksa pada **2 Desember 2026**:

- Instagram API with Instagram Login menggunakan graph.instagram.com dan scope terbaru seperti instagram_business_basic serta instagram_business_manage_comments.
- API ditujukan untuk akun profesional Business/Creator. Izin akses, mode aplikasi, review/advanced access, jenis media, token, dan batas API dari Meta tetap berlaku.
- Media yang dapat dikoleksi perlu ID media dari akun terhubung. Skrip menerima ID numerik, bukan URL sembarang, dan menyimpan hasil CSV sebelum diimpor ke dashboard.
- Setiap halaman komentar dibatasi paling banyak 50 hasil. Pengumpul meminta komentar tingkat atas; replies/komentar bertingkat belum dikumpulkan. Username/ID atau sebagian komentar juga mungkin tidak tersedia.

Dokumentasi Meta:

- [Instagram API with Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login)
- [Panduan memulai Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started)
- [Webhooks Instagram dan cakupan komentar](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-instagram/)
- [Referensi IG Media](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/)
- [IG Media Comments edge — izin, batas halaman, dan replies](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-media/comments)
- [IG Comment fields — username, ID, waktu, dan likes](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-comment)

Langkah ringkas:

1. Siapkan aplikasi Meta dengan produk Instagram API dan akun **Business/Creator** yang kamu kelola. Ikuti alur Business Login/akses token di Meta App Dashboard.
2. Minta izin minimum yang diperlukan, termasuk instagram_business_manage_comments; izin dasar akun juga dibutuhkan untuk menemukan media. Berikan izin hanya pada akun milikmu atau akun yang memang memberi akses. Kebutuhan persetujuan Meta berbeda antara pengujian, penggunaan sendiri, dan aplikasi untuk pengguna lain.
3. Cari ID media dari akun terhubung melalui alur resmi Meta. Jangan tempel token ke source code, screenshot, video, chat publik, atau GitHub.
4. Masukkan token ke INSTAGRAM_ACCESS_TOKEN pada .env. Pastikan META_API_VERSION masih tersedia pada dokumentasi Meta.
5. Jalankan kolektor dengan ID media yang sah:

       .\.venv\Scripts\python.exe collect_instagram_comments.py --media-id 17900000000000000 --output data\api_comments.csv

   Angka di atas hanya contoh format, bukan ID media yang bisa dipakai. Opsi --post-url hanya mencatat URL ke CSV; skrip tidak mengambil data dari URL tersebut.
6. Di dashboard, impor data/api_comments.csv. Kolom sumber META_API akan terlihat sebagai **Meta API**.

Jika akses ditolak, token habis masa berlaku, jenis media/akun tidak didukung, atau Meta memberi rate limit, baca pesan kesalahan, cek izin dan dokumentasi, lalu berhenti dulu. Jangan mengganti jalur dengan scraping halaman Instagram atau mengulang permintaan agresif.

## Struktur proyek

    instagram-comment-dashboard/
    ├── app.py                         # Login, dashboard, impor CSV, SQLite
    ├── config_utils.py                # Membaca konfigurasi lokal dari .env
    ├── collect_instagram_comments.py  # Kolektor API resmi
    ├── requirements.txt
    ├── .env.example
    ├── data/
    │   └── demo_comments.csv          # 24 komentar sintetis berlabel
    ├── docs/
    │   ├── DOKUMENTASI_PROYEK.md
    │   ├── FORMAT_CSV.md
    │   ├── PANDUAN_VIDEO.md
    │   └── PANDUAN_GITHUB_DAN_PENGUMPULAN.md
    ├── static/style.css
    ├── templates/                     # Login dan dashboard
    └── tests/test_app.py

## Pengujian dasar

Dari folder proyek, jalankan:

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

Pemeriksaan ini menguji login, halaman yang dilindungi login, pemuatan data demo, filter pencarian/tanggal, dan impor CSV. Untuk pemeriksaan cepat di browser, login, muat demo, cari akun_demo_01, pilih sumber **Demo sintetis**, lalu coba keluar dan masuk kembali.

## Dokumentasi dan pengumpulan

- [Dokumentasi proyek](docs/DOKUMENTASI_PROYEK.md): latar belakang, tujuan, arsitektur, tabel, dan penjelasan kode.
- [Format CSV](docs/FORMAT_CSV.md): daftar kolom dan format tanggal.
- [Panduan video](docs/PANDUAN_VIDEO.md): naskah dan urutan rekaman; video final perlu direkam sendiri dan dimasukkan ke ZIP tugas.
- [GitHub dan pengumpulan](docs/PANDUAN_GITHUB_DAN_PENGUMPULAN.md): unggah source code, undang akun sesuai instruksi tugas, dan cek ZIP.

Database lokal dibuat otomatis pada data/comments.db saat aplikasi pertama kali dibuka. Hapus file database hanya jika ingin mengulang dari awal; tindakan itu menghapus login tersimpan dan komentar yang sudah diimpor.
