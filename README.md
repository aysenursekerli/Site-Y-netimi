# Site Yönetim Sistemi

Mobile-First Responsive, rol tabanlı (**Yönetici**, **Site Sakini**, **Güvenlik**, **Apartman Görevlisi**) **Site Yönetim Sistemi** web uygulaması.

## Özellikler

- **Tek Ortak Giriş ve Rol Yönlendirmesi:** Giriş sonrası kullanıcı rolüne göre otomatik panel yönlendirmesi ve yetkisiz sayfalara erişim engeli (403).
- **Yönetici Paneli:** 4 özet KPI kartı, tekil/toplu aidat tanımlama ve tahsilat onayı, arıza görevli atama, duyuru yönetimi, salt okunur güvenlik denetim logları, kullanıcı & daire yönetimi.
- **Site Sakini Paneli:** Sıkı daire bazlı veri gizliliği, mobil alt navigasyon barı, aidat takibi, fotoğraflı arıza bildirimi, duyurular ve güvenlik ekranına düşen misafir/araç ön bildirimi.
- **Güvenlik Paneli:** Tek dokunuşla yaya/araç girişi, sakin ön bildirimlerini tek tuşla içeri alma, canlı aramalı aktif içeridekiler listesi ve tek tuşla çıkış kaydı.
- **Apartman Görevlisi Paneli:** Özet sayaçlar, atanan ve ortak havuzdaki arıza kartları, işleme alma ve çözüm notuyla kapatma.
- **PostgreSQL %100 Uyumlu Şema:** Varsayılan olarak SQLite ile anında çalışır; `DATABASE_URL` tanımlanarak PostgreSQL'e geçiş yapılabilir (`schema_postgres.sql`).

## Kurulum ve Çalıştırma

```bash
pip install -r requirements.txt
python run.py
```

Uygulama `http://127.0.0.1:5000` adresinde çalışır ve ilk başlatmada test verilerini otomatik oluşturur.

## Örnek Test Hesapları

| Rol | Kullanıcı Adı | Şifre |
| :--- | :--- | :--- |
| Yönetici | `admin` | `Admin123!` |
| Site Sakini | `sakin1` | `Sakin123!` |
| Güvenlik | `guvenlik` | `Guvenlik123!` |
| Apartman Görevlisi | `gorevli` | `Gorevli123!` |

## Testler

```bash
python -m unittest discover -s tests -v
```
