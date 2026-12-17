# Site Yönetim Sistemi (Apartis)

Modern, **Mobile-First Responsive**, **Çoklu Site (Multi-Tenant)** ve **Açık / Koyu Tema (Dark Mode)** destekli, rol tabanlı (**Yönetici**, **Site Sakini**, **Güvenlik**, **Apartman Görevlisi**) Site Yönetim Sistemi web uygulaması.

---

## Öne Çıkan Özellikler

### Çoklu Site (Multi-Tenant) ve İlk Kurulum Sihirbazı
* **Tam Veri İzolasyonu (`site_id`):** Her siteye ait kullanıcılar, daireler, aidatlar, yıllık planlar, arızalar, duyurular, güvenlik kayıtları ve araç plakaları birbirinden tamamen izoledir.
* **İlk Kurulum Sihirbazı (`/admin/kurulum`):** Henüz sitesi tanımlanmamış (`site_id = NULL`) bir yönetici giriş yaptığında otomatik olarak kurulum sihirbazına yönlendirilir; site adını ve dinamik blok/daire sayılarını girerek boş dairelerini tek tıkla oluşturur.

### Tasarım ve Koyu Mod (Dark Mode)
* **Yumuşak Alabaster & Adaçayı Ormanı** açık tema (`#F8F6F0` / `#FFFFFF` / `#2D5A41`) ve **Koyu Gece Ormanı & Adaçayı Slate** koyu tema (`#14221A` / `#1D2B22` / `#447D5B`).
* Bootstrap 5 `data-bs-theme` entegrasyonu, tarayıcı/sistem tema otomatik algılama, `localStorage` kalıcılığı ve grafiklerde (Chart.js) anlık tema uyumu.
* `Plus Jakarta Sans` tipografi, sayısal sütunlarda `tabular-nums` hizalaması ve mobilde alt navigasyon barı.

### Rol Bazlı Paneller

#### 1. Yönetici Paneli (`Admin`)
* **Kontrol Paneli:** 3 özet KPI kartı (*Açık Arıza*, *Aktif Duyuru*, *Anlık İçerideki Misafir/Araç*), interaktif **Aidat Durum Pasta Grafiği** (Chart.js) ve gizlilik korumalı anlık içeridekiler özeti.
* **Aidat ve Finans (Yıllık Plan & Otomatik Tahakkuk):**
  * **Yıllık Plan Sihirbazı:** Seçilen yıl (içinde bulunulan yıl veya sonraki yıl) için 12 aylık otomatik aidat tahakkuku (`UNIQUE(site_id, year)`).
  * **Ara Zam:** Yıl içinde tutar güncellendiğinde yalnızca **ödenmemiş gelecek aylar** güncellenir; geçmiş ve ödenmiş aylar korunur.
  * **Tek Seferlik Ek Aidat (Masraf / Demirbaş):** Asansör, peyzaj, bakım gibi özel giderler tüm dairelere veya seçilen daireye açıklamasıyla yansıtılır.
  * **Filtreli PDF Dışa Aktarma:** Aktif durum, dönem ve daire filtrelerine göre Türkçe karakter destekli (`reportlab` + DejaVuSans) PDF rapor ve genel toplam özeti.
* **Arıza ve Talep Yönetimi:** Durum/kategori filtreleme ve **tek seferlik görevli atama** (atama sonrası kilitlenir).
* **Duyuru Yönetimi:** Sadeleştirilmiş **"Acil mi?"** seçeneği, doğrudan yayınlama, düzenleme, yayından kaldırma ve güncel tarihle **Tekrar Yayınla**.
* **Güvenlik Kayıtları (Salt Okunur & Gizlilik Korumalı):** Ziyaretçi Ad-Soyad bilgisi gizlenir; yalnızca **Ziyaretçi Kategorisi** (`Misafir`, `Kargo/Kurye`, `Servis`, `Site Sakini`), plaka, daire ve giriş-çıkış saatleri görünür.
* **Kullanıcı ve Daire Yönetimi:** Yeni sakin/personel oluşturma, salt okunur plaka görünümü ve atomik transaction ile **Güvenli Site Sakini Silme** (plakaları temizler, geçmiş aidat/arıza kayıtlarını korur, daireyi silmeden **Boş** durumuna döndürür).

#### 2. Site Sakini Paneli (`Sakin`)
* **Daire İzolasyonu:** Yalnızca kendi dairesine ait aidat, arıza, fotoğraf ve ön bildirim kayıtlarına erişir.
* **12 Aylık Aidat Takvimi & Ek Aidatlar:** Yıl seçicili 12 aylık ödeme takvimi, tek seferlik ek aidatlar ve tam ödeme geçmişi.
* **Kayıtlı Araçlarım:** Güvenlik tarafından üzerine tanımlanmış araç plakalarını salt okunur görüntüler.
* **Arıza / Talep Bildirimi:** 9 net kategori (`Elektrik`, `Su/Tesisat`, `Doğalgaz/Isıtma`, `Asansör`, `İnternet/İnterkom`, `Otopark/Kapı`, `Temizlik`, `Bahçe/Peyzaj`, `Ortak Alan/Yapı`), opsiyonel fotoğraf yükleme ve canlı çözüm notu takibi.
* **Duyurular & Misafir Ön Bildirimi:** Gelecek misafir/kurye/araçları önceden güvenlik ekranına iletme.

#### 3. Güvenlik Paneli (`Guvenlik`)
* **Plaka Öncelikli Akıllı Araç Girişi:** Plaka yazılırken anlık sorgu yapılır; kayıtlı sakin aracıysa isim/daire açılmadan tek tıkla **"Sakin Girişini Kaydet"** çıkar, kayıtlı değilse ziyaretçi alanları otomatik açılır.
* **Yaya Girişi Sakin Doğrulaması:** Yalnızca dışarıdan gelen misafir/kurye/servisler içindir; ad-soyad yazılırken anlık kayıtlı sakin kontrolü yapılır.
* **Çoklu Sakin Araç Plakası (3NF 1:N):** Bir sakine birden fazla plaka tanımlama (otomatik büyük harf + boşluksuz normalizasyon ve site bazlı mükerrer engel).
* **Beklenen Misafirler & Aktif İçeridekiler:** Ön bildirimli misafirleri tek tuşla içeri alma, canlı arama ve tek dokunuşla çıkış saati kaydetme.

#### 4. Apartman Görevlisi Paneli (`Gorevli`)
* `Bekleyen İşler`, `İşlemdekiler` ve `Bugün Çözülenler` sayaçları.
* `Aktif Görevlerim`, `Havuz (Atanmamış)` ve `Çözülenler` sekmeleri; **"İşleme Al"** ve zorunlu çözüm notuyla **"Çözüldü Olarak İşaretle"**.

---

## Teknoloji Yığını

* **Backend:** Python 3, Flask 3.1, Werkzeug, Jinja2, ReportLab (PDF)
* **Frontend:** HTML5, CSS3, Bootstrap 5, Bootstrap Icons, Chart.js, Vanilla JavaScript
* **Veritabanı:** SQLite (varsayılan, anında çalışır) ve %100 PostgreSQL uyumlu şema ([schema_postgres.sql](schema_postgres.sql))

---

## Kurulum ve Çalıştırma

### Windows (En Kolay Yol)
Klasör içindeki **`baslat.bat`** dosyasına çift tıklayın; sunucu başlar ve tarayıcı `http://127.0.0.1:5000` adresini otomatik açar.

### Terminalden Manuel Çalıştırma
```bash
pip install -r requirements.txt
python run.py
```

Uygulama `http://127.0.0.1:5000` adresinde başlar ve ilk çalıştırmada **Güneşli Bahçe Sitesi** (A ve B Blok 5'er katlı 20 daire, 2 yönetici, 2 güvenlik, 5 görevli, 16 sakin, 18 araç plakası, aidatlar, arızalar ve duyurular) ile boş kurulum yöneticisini otomatik oluşturur.

### PostgreSQL ile Çalıştırma (Opsiyonel)
`psycopg[binary]` paketini kurup `DATABASE_URL` ortam değişkenini tanımlamanız yeterlidir:
```bash
set DATABASE_URL=postgresql://kullanici:sifre@localhost:5432/site_yonetim
python run.py
```

---

## Örnek Test Hesapları

### Senaryo A — Mevcut Dolu Site (`Güneşli Bahçe Sitesi`)
| Rol | Kullanıcı Adı | E-posta | Şifre |
| :--- | :--- | :--- | :--- |
| **Yönetici** | `admin` / `admin2` | `admin@siteyonetim.com` | `Admin123!` |
| **Site Sakini** | `sakin1` – `sakin16` | `ayse.demir@siteyonetim.com` | `Sakin123!` |
| **Güvenlik** | `guvenlik` / `guvenlik2` | `guvenlik@siteyonetim.com` | `Guvenlik123!` |
| **Apartman Görevlisi** | `gorevli` – `gorevli5` | `gorevli@siteyonetim.com` | `Gorevli123!` |

### Senaryo B — Yeni Site Kurulum Sihirbazı (Boş Yönetici)
| Rol | Kullanıcı Adı | E-posta | Şifre |
| :--- | :--- | :--- | :--- |
| **Yeni Yönetici (Onboarding)** | `yeniyonetici` | `yeni.yonetici@siteyonetim.com` | `Admin123!` |

---

## Otomatik Testler

Proje, yetkilendirme (RBAC), CSRF koruması, sakin gizliliği, çoklu site izolasyonu, kurulum sihirbazı, yıllık aidat planı, ara zam, tek seferlik ek aidat, filtreli PDF, plaka normalizasyonu/tanıma ve güvenli sakin silme senaryolarını kapsayan **17 otomatik test** içerir:

```bash
python -m unittest discover -s tests -v
```
