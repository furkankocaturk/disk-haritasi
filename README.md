# Disk Haritası

Disk Haritası, Windows’ta bir sürücüde veya klasörde en çok yer kaplayan dosyaları bulmaya yarayan Türkçe bir masaüstü uygulamasıdır. Klasörleri, boyutlarına göre alan kaplayan kutularla gösterir.

- Bir sürücü veya klasör seçip alt klasörlere inin.
- Dosyaları ada, türe veya boyuta göre süzün.
- Depolama kullanımını kategorilere göre inceleyin ve tarama özetini CSV olarak dışa aktarın.

## Kurulum

Windows’ta Python 3.10 veya üzeri gerekir. Depoyu indirdikten sonra proje klasöründe PowerShell ile çalıştırın.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.bat
```

İlk tarama için küçük bir klasör seçin. Bir dosyayı kaldırmak istediğinizde uygulama onay ister ve Windows Geri Dönüşüm Kutusu'nu kullanır.
