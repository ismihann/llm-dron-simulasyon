# LLM Kontrollü Otonom Labirent Dronu: Fine-Tuning Yapılmış Gemma Modeliyle

**Webots**'ta simüle edilen bir DJI Mavic 2 Pro, hangi yöne gideceğini bir dil modeline sorarak labirentten çıkışı buluyor. Projenin ana kısmı, **dizüstü bilgisayarda tamamen çevrimdışı çalışan** (Ollama ile, API anahtarı olmadan) **fine-tuning yapılmış bir Gemma 3 1B** modeli. Büyük bir bulut modeli olan **Google Gemini** (kamera görüntüsüyle) karşılaştırma için temel çizgi olarak kullanıldı.

> 🇬🇧 English: [README.md](README.md)

<!-- DEMO: docs/t2_gemma.gif eklenecek -->

**Ana sonuçlar**
- Fine-tuning, küçük modelin daha önce görmediği labirentlerdeki kavşak kararı doğruluğunu **%40'tan %59'a** çıkardı. LoRA ile 1 milyar parametrenin 13 milyonu eğitildi.
- Fine-tuning'li model yerelde çalışıyor, kamera olmadan sadece sensör metniyle **4 test labirentinin 3'ünü** çözdü ve **birinde Gemini'yi geçti**.
- Gemini temel çizgisi (sensör + geniş açılı kamera) **16 denemenin 16'sında** başarılı oldu ve **sağ el kuralından %33 daha az adım** attı.

---

## Sisteme genel bakış

```mermaid
flowchart LR
    S[4 mesafe sensörü] --> M[Harita ve çıkmaz analizi]
    C[Geniş açılı kamera] -.->|sadece Gemini| P
    M --> P[Prompt oluşturucu]
    P --> L{MODEL_TURU}
    L -->|yerel| G1[Fine-tuning'li Gemma 3 1B<br/>Ollama, yerel]
    L -->|gemini| G2[Gemini API]
    G1 -->|"yön (JSON)"| K[Hücre hareket kontrolü]
    G2 -->|"yön (JSON)"| K
    K --> F[PID uçuş kontrolü]
    F --> D((Mavic 2 Pro))
    D --> S
    D --> C
```

1. **Uçuş kontrolü.** Yükseklik, roll, pitch ve yaw için PID döngüleri (Webots Mavic 2 Pro örneğinden uyarlandı) ve GPS ile konum tutma. Her komut dronu tam bir hücre (2 m) ilerletiyor.
2. **Algılama.** Dört mesafe sensörü açık yönleri ve koridor uzunluğunu ölçüyor. Yaklaşık 160°'lik geniş açılı kamerayı Gemini temel çizgisi kullanıyor.
3. **Harita ve çıkmaz işaretleme.** Kontrolcü gezilen hücreleri kaydediyor. Her sorudan önce açık yönlerin her birini test ediyor: *Bu yöne gidersem, bulunduğum hücreye geri dönmeden hedefe ya da gidilmemiş bir hücreye ulaşabilir miyim?* Ulaşamıyorsa modele o yönün kesin olarak çıkmaz olduğu ve hâlâ keşfedilmeye değer yönlerin listesi bildiriliyor.
4. **Karar.** Modele sadece kavşaklarda soruluyor, cevap `{"yon": "...", "neden": "..."}` biçiminde geliyor.

## 1) Gemma 3 1B'ye fine-tuning (ana kısım)

<p align="center">
  <img src="docs/t4_gemma.gif" alt="Fine-tuning'li Gemma t4" width="560"><br>
  <em>t4 labirentinde tamamen çevrimdışı çalışan fine-tuning'li Gemma 3 1B (sadece metin, 52 adım). Video 24 kat hızlandırıldı.</em>
</p>

Ücretsiz Gemini API'de fine-tuning yapılamadığı için Google'ın açık modeli **Gemma 3 1B**'ye (sadece metin) fine-tuning yaptım.

**Akış**
1. **Veri:** `araclar/ft_veri_uret.py`, aynı üreticiyle 1000 yeni rastgele 7×7 labirent oluşturuyor (4 test labirenti hariç) ve içlerinde sanal bir dron gezdiriyor. Her kavşakta **gerçek dronun gönderdiği metnin birebir aynısını** kaydediyor (sensörler, ziyaret sayıları, gezilen yol, çıkmaz uyarısı, hedef koordinatı). Bu metni, **haritanın tamamını bilen BFS** algoritmasının seçeceği yönle etiketliyor. Buna ayrıcalıklı öğretmenden taklit öğrenmesi (imitation learning) deniyor. Sanal dron zaman zaman hatalı, açgözlü bir stratejiyle de geziyor ki model hatadan sonra toparlanma durumlarını da görsün. Sonuç: **5587 eğitim** ve 222 doğrulama örneği. Webots gerektirmiyor, bir saniyeden kısa sürüyor.
2. **Eğitim:** `gemma_labirent_finetune.ipynb`, ücretsiz Kaggle T4 GPU'sunda **Unsloth** ile çalışıyor. LoRA (r = 16), 1 epoch, kayıp sadece cevap kısmından hesaplanıyor. **1 milyar parametrenin 13 milyonu (%1,3)** eğitildi, loss 0,68'den 0,03'e düştü.
3. **Kullanım:** Model GGUF Q8_0 biçimine (1,07 GB) aktarıldı, `ollama create gemma-labirent -f Modelfile` ile yüklendi ve `MODEL_TURU = "yerel"` ile seçiliyor. Kontrolcü modele eğitimdekiyle aynı formatta soruyor. İnternet ya da API anahtarı gerekmiyor.

**Kavşak kararı doğruluğu** (eğitimde görülmemiş labirentler)

| Model | Doğruluk |
|---|---|
| Rastgele seçim | ~%35 |
| Ham Gemma 3 1B | %40,0 |
| "Hedefe yaklaşan yön" kuralı | %59 |
| **Fine-tuning'li Gemma 3 1B** | **%59,2** |

**Labirentte** (hücre adımı; model her seferinde aynı kararı verdiği için labirent başına tek deneme)

| Labirent | En kısa | Sağ el kuralı | Gemini (kamera + sensör, 4 deneme ort.) | **Fine-tuning'li Gemma (sadece metin)** |
|---|---|---|---|---|
| t1 | 6 | 44 | **10** | 66 |
| t2 | 8 | **22** | 53,5 | **42** |
| t3 | 6 | **14** | 18 | döngü (başarısız) |
| t4 | 6 | 50 | **6** | 52 |

**t4 labirentinde yan yana**

| Gemini (kamera + sensör): 6 adım, 3 kat hızlı | Fine-tuning'li Gemma (sadece metin): 52 adım, 24 kat hızlı |
|---|---|
| <img src="docs/t4_gemini.gif" width="320"> | <img src="docs/t4_gemma.gif" width="320"> |

Kamera olmadığı için küçük model tam karşıdaki yeşil hedefi göremiyor ve önce labirentin sağ yarısını geziyor.

**Fine-tuning'den öğrendiklerim**
- **Kendi görevinde işe yarıyor:** %40'tan %59'a çıktı, rastgele seçimin epey üstünde. Ama bu, basit açgözlü kuralın seviyesi. Öğretmenin seçimi çoğu zaman dronun göremediği bilgiye, yani haritanın geri kalanına dayanıyor. Bu da bu girdiyle herhangi bir modelin öğrenebileceklerini sınırlıyor.
- **Görüntünün eksikliği pahalıya patlıyor:** İki yönün koordinat olarak eşit göründüğü yerde (t1'in başlangıcı) ya da hedefin tam karşıda olduğu yerde (t4), Gemini kameradaki yeşil hedeften faydalandı. Sadece metin gören model bunu yapamadı.
- **t2'de Gemini'yi geçti** (42'ye karşı 53,5): Gemini'nin bir denemede yaptığı ziyaret geçmişini yanlış okuma hatasını hiç yapmadı.
- **Yeni hata türü, salınım:** t3'te, iki yönü de hâlâ gezilmemiş yerlere çıkan iki kavşak arasında gidip geldi. Çıkmaz işaretleme bunu engelleyemiyor, deterministik çıktı da aynı kararı tekrarlıyor. Sonraki adım olarak basit bir salınım koruması ya da daha fazla gidip-gelme durumu içeren eğitim verisi denenebilir.

## 2) Gemini temel çizgisi (sensör + geniş açılı kamera)

<p align="center">
  <img src="docs/t4_gemini.gif" alt="Gemini t4" width="560"><br>
  <em>t4 labirentinde Gemini temel çizgisi (en kısa yol, 6 adım). Video 3 kat hızlandırıldı.</em>
</p>

Fine-tuning'den önce sistemi `gemini-3.5-flash-lite` ile kurup geliştirdim. Dört 7×7 labirent, her birinde 4 deneme.

| Labirent | En kısa | Sağ el kuralı | LLM temel | **Son sistem (4 deneme)** | **Ortalama** |
|---|---|---|---|---|---|
| t1 | 6 | 44 | 10 | 10, 10, 10, 10 | **10** |
| t2 | 8 | **22** | 56 | 82, 44, 44, 44 | 53,5 |
| t3 | 6 | 14 | 78 | 30, 14, 14, 14 | 18 |
| t4 | 6 | 50 | 6 | 6, 6, 6, 6 | **6** |
| **Toplam** | 26 | 130 | 150 | | **87,5** |

| Sürüm | Toplam adım | Sonuç |
|---|---|---|
| LLM temel | 150 | Bazı labirentlerde neredeyse en iyi, bazılarında çok kötü |
| + prompt'a genel strateji tavsiyesi | 2 labirentin 2'sinde kötüleşti | Bırakıldı |
| + çıkmaz işaretleme (ilk sürüm) | 118 | İşe yaradı ama bir hata içeriyordu (aşağıda) |
| **+ çıkmaz işaretleme (düzeltilmiş) + açık yön listesi** | **87,5** (4 deneme ort.) | Son sistem |

Ayrıca beş bilgi seviyesini karşılaştırdım. "Sensör + tek geniş açılı fotoğraf", her yöne dönüp fotoğraf çekmekle aynı sonucu verdi ve yaklaşık %30 daha hızlıydı.

**Bulgular**
- **Kesin bilgi, genel tavsiyeden iyi.** Genel bir strateji tavsiyesi modeli kötüleştirdi. Somut ve doğrulanmış bir bilgiye ("doğu tamamen gezilmiş bir çıkmaza gidiyor") ise her seferinde uydu.
- **Yanlış "kesin bilgiye" de uyuyor.** Çıkmaz hesabının ilk sürümü, keşfedilmemiş bölgeye dönen tek yolu da çıkmaz olarak işaretledi ve dron sonsuz döngüye girdi. Sembolik ön işleme güçlü, ama içindeki hata doğrudan modelin kararına geçiyor.
- **Açgözlü koordinat yanılgısı.** t2'de hedefin koordinatı kuzeyi gösteriyor ama tek giriş güneyden. Daha büyük bir Gemini modeli de dahil, bütün modeller ilk olarak kuzeyi seçti.
- **İki modlu sonuçlar.** Tek bir kritik kavşak sonucu belirliyor (t2: ya 44 ya 82, arası yok). Tek denemeyle sonuç vermek yanıltıcı olabilir.

## Sınırlılıklar

- Sadece simülasyon, 7×7 labirentler.
- Modeller hedefin koordinatını biliyor, sağ el kuralı bilmiyor.
- Fine-tuning'li model sadece metin görüyor, Gemini temel çizgisi kamera görüntüsünü de görüyor.
- Ücretsiz Gemini API kullanıldı: meşgul (503) ve kota (429) hataları daha küçük bir modele geçişe neden olabiliyor.

## Klasör yapısı

```
llm_labirent_dron/
├── worlds/
│   ├── labirent.wbt                 # 5x5 labirent
│   └── labirent_7x7_t1..t4.wbt      # 7x7 test labirentleri
├── controllers/hover_kontrol/
│   ├── hover_kontrol.py             # uçuş kontrolü, sensörler, harita, çıkmaz işaretleme
│   ├── llm_karar.py                 # prompt, Gemini API ve yerel Ollama modeli
│   └── llm_test.py                  # Gemini anahtarı ve model kontrolü
├── araclar/
│   ├── labirent_uret.py             # rastgele labirent üretici (growing tree + döngüler)
│   └── ft_veri_uret.py              # fine-tuning veri üretici (BFS öğretmen)
└── gemma_labirent_finetune.ipynb    # Kaggle notebook'u: LoRA fine-tuning + GGUF
```

## Kurulum ve çalıştırma

**Gerekenler:** [Webots R2025a](https://cyberbotics.com/), Python 3.10+ (3.12 ile test edildi). Dron için ek bir Python paketi gerekmiyor.

**A) Fine-tuning'li yerel model (varsayılan)**
1. [Ollama](https://ollama.com/download)'yı kur.
2. Veriyi üret: `python araclar/ft_veri_uret.py` komutu `ft_veri/` klasörünü oluşturur.
3. `ft_veri/*.jsonl` dosyalarını Kaggle'a dataset olarak yükle, `gemma_labirent_finetune.ipynb` notebook'unu içeri aktar, GPU ve Internet'i aç, dataset'i bağla ve *Run All*'a bas.
4. `.gguf` dosyasını ve `Modelfile`'ı `model/` klasörüne indir, o klasörde `ollama create gemma-labirent -f Modelfile` komutunu çalıştır.
5. `llm_karar.py` içinde `MODEL_TURU = "yerel"` yap, Webots'ta `worlds/labirent_7x7_t1.wbt` dosyasını aç (**Tools → Preferences → Python command** kısmına Python yolunu yaz) ve ▶'ye bas.

**B) Gemini temel çizgisi**
1. Ücretsiz bir [Gemini API anahtarı](https://aistudio.google.com/apikey) al ve `controllers/hover_kontrol/api_anahtari.txt` dosyasına yapıştır. Bu dosya `.gitignore` içinde, asla depoya gönderme.
2. `MODEL_TURU = "gemini"` yap ve ▶'ye bas.

**Ayarlar**

| Ayar | Anlamı |
|---|---|
| `MODEL_TURU` (`llm_karar.py`) | `"yerel"` (Ollama'daki fine-tuning'li Gemma) ya da `"gemini"` (API) |
| `MOD` | `"llm"`, `"sag_duvar"` (sağ el kuralı), `"klavye"`, `"liste"` (sabit komutlar) |
| `BILGI_SEVIYESI` | Gemini'ye gönderilen bilgi, 1–5 (5 = sensör + tek geniş açılı foto) |
| `CIKMAZ_ISARETLE` | Çıkmaz işaretleme açık/kapalı |
| `STRATEJI_UYARISI` | Genel strateji tavsiyesi açık/kapalı (sonucu kötüleştirdi) |

**Yeni labirent üretmek:** `python araclar/labirent_uret.py --boyut 7 --tohum 5 --dongu 0.12 --cikis orta`

## Teşekkür ve kaynaklar

- Uçuş kontrolcüsü, Cyberbotics Ltd.'nin **Webots Mavic 2 Pro örnek kontrolcüsünden** uyarlanmıştır (Apache License 2.0).
- **Gemma 3**, Google'a aittir (Gemma Kullanım Şartları). Fine-tuning **Kaggle**'da **Unsloth** ile yapıldı, yerelde **Ollama** ile çalıştırıldı.
- Temel çizgi kararları **Google Gemini API** ile verildi.

## Lisans

MIT. Bkz. [LICENSE](LICENSE). Webots örneğinden türetilen kısımlar orijinal Apache 2.0 bildirimini korur. Fine-tuning yapılmış model ağırlıkları depoya dahil değildir ve Gemma Kullanım Şartları'na tabidir.
