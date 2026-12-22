# compare

İki Python (`.py`) dosyasını **Lokal ↔ GitHub** veya **Lokal ↔ Lokal** olarak karşılaştıran Tkinter masaüstü uygulaması.

## Özellikler

- **Lokal ↔ GitHub** ve **Lokal ↔ Lokal** karşılaştırma modları
- Normal `github.com/.../blob/...` bağlantılarını otomatik olarak `raw.githubusercontent.com/...` biçimine çevirme
- Arayüzü dondurmayan arka plan indirme (`threading`)
- Renkli **Unified Diff** ve senkronize kaydırmalı **Yan Yana (Side-by-Side)** görünüm
- Satır başı/sonu boşluk farklarını yok sayma seçeneği
- Tek tıkla **Diff Kopyala** ve tarayıcıda **HTML Rapor Aç**
- İsteğe bağlı komut satırı (`--cli`) modu

## Kurulum ve Çalıştırma

```powershell
uv sync
uv run compare
```

Başlangıç alanlarını doldurarak açmak veya doğrudan terminalde çalıştırmak için:

```powershell
# Arayüzü dolu alanlarla aç
uv run compare C:\projeler\ornek.py https://github.com/KULLANICI/REPO/blob/main/ornek.py

# Komut satırından çalıştır
uv run compare --cli C:\projeler\ornek.py https://raw.githubusercontent.com/KULLANICI/REPO/main/ornek.py

# İki lokal dosyayı karşılaştır
uv run compare --local dosya1.py dosya2.py
```

## Testler

```powershell
uv run python -m unittest discover -s tests -v
```
