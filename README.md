# LLM Kontrollü Otonom Labirent Dronu: Fine-Tuning Yapılmış Gemma Modeliyle

**Webots**'ta simüle edilen bir DJI Mavic 2 Pro, hangi yöne gideceğini bir dil modeline sorarak labirentten çıkışı buluyor. Projenin ana kısmı, **dizüstü bilgisayarda tamamen çevrimdışı çalışan** (Ollama ile, API anahtarı olmadan) **fine-tuning yapılmış bir Gemma 3 1B** modeli. Her kavşakta kararı bu model veriyor. Büyük bir bulut modeli olan **Google Gemini** (kamera görüntüsüyle) karşılaştırma için temel çizgi olarak kullanıldı.

**Ana sonuçlar (fine-tuning v2)**
- Fine-tuning, modelin eğitimde görmediği labirentlerdeki kavşak kararlarında öğretmenle uyuşmasını **%39'dan %96'ya** çıkardı (200 sızıntısız doğrulama örneği).
- Hiç görmediği **30 yeni labirentin 30'unu** çözdü, ortalama **21,2 adım**. Sağ el kuralı aynı labirentlerin 23'ünü çözebildi, ortalama 30,1 adım.
- 4 test labirentinin **hepsini** çözdü (v1 t3'te döngüye giriyordu), toplam **120 adım** (sağ el kuralı 130).
- Bu sonuçlara **model tek başına** ulaşıyor: güvenlik katmanı kapalıyken de 30/30 (ort. 21,1 adım) ve t1–t4'te aynı adımlar. 324 kararın hiçbiri geçersiz değildi.
- Gemini temel çizgisi (sensör + geniş açılı kamera) 16 denemenin 16'sında başarılı oldu, toplam ortalama 87,5 adım.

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
    G1 -->|"yön (JSON)"| GK[Güvenlik katmanı<br/>salınım koruması]
    GK --> K[Hücre hareket kontrolü]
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
  <em>t4 labirentinde tamamen çevrimdışı çalışan fine-tuning'li Gemma 3 1B (v1, sadece metin). Video 24 kat hızlandırıldı.</em>
</p>

Ücretsiz Gemini API'de fine-tuning yapılamadığı için Google'ın açık modeli **Gemma 3 1B**'ye (sadece metin) LoRA ile fine-tuning yaptım. İki sürüm var: v1'in neden yetersiz kaldığını bulup v2'de düzelttim.

### Akış (v2)
1. **Veri:** `araclar/ft_veri_uret_v2.py`, 800 rastgele 7×7 labirent üretiyor (test labirentleri t1–t4 hariç) ve içlerinde sanal bir dron gezdiriyor. Her kavşakta **gerçek dronun modele gönderdiği metnin birebir aynısını** kaydediyor ve yanına öğretmenin seçtiği yönü yazıyor. Aynı metin bir kez tutuluyor; doğrulama setinde eğitimdeki metinlerin hiçbiri yok (sızıntı 0). Sonuç: **8335 eğitim** ve 544 doğrulama örneği.
2. **Öğretmen:** Sadece metinde yazan bilgiyle karar veriyor. Aday yönler çıkmaz olmayan açık yönler; her biri için *hedefe Manhattan uzaklığı + 1,5 × o yöne gidilme sayısı − 0,25 (düz gidiyorsa)* hesaplanıyor, en düşük puanlı yön etiket oluyor. Katsayılar test labirentlerinde değil, ayrı 300 rastgele labirentte seçildi.
3. **Eğitim:** `gemma_labirent_finetune_v2.ipynb`, Kaggle T4 GPU'sunda **Unsloth** ile çalışıyor. LoRA (r = 16), 1 epoch, kayıp yalnız cevap kısmından hesaplanıyor. 1 milyar parametrenin yaklaşık 13 milyonu (%1,3) eğitiliyor. 551 adımda loss 0,69'dan 0,006'ya indi (`egitim_log.json`); eğitim T4'te yaklaşık 3,5 saat sürdü. Defter aynı zamanda modeli sanal dronda deniyor ve sonuçları `degerlendirme.json`'a yazıyor.
4. **Kullanım:** Model GGUF Q8_0 biçiminde (1,07 GB, [Releases](https://github.com/ismihann/llm-dron-simulasyon/releases)). `ollama create gemma-labirent-v2 -f Modelfile_v2` ile yükleniyor, `MODEL_TURU = "yerel"` ile seçiliyor.
5. **Güvenlik katmanı:** `karar_mantigi.salinim_korumasi`, modelin seçtiği yön duvarsa, çıkmaz olarak işaretliyse ya da en az 2 kez gidilmişken daha az gidilmiş bir yol varsa kararı en az gidilmiş yöne çeviriyor. Dron her değişikliği `[KORUMA]` olarak yazıyor.

### Sonuçlar (v2)

**Karar doğruluğu** (öğretmenle uyuşma, eğitimde görülmemiş labirentlerden 200 örnek)

| Model | Doğruluk |
|---|---|
| Ham Gemma 3 1B | %39,0 |
| **Fine-tuning'li Gemma 3 1B (v2)** | **%96,0** |

**Labirentte** (hücre adımı). t1–t4 **Webots'ta** koşuldu; yeni 30 labirent, Webots'taki kuralların aynısıyla çalışan sanal dronda (`araclar/labirent_sim.py`) denendi. Sanal dron, v2 modelin Webots'taki dört sonucunu da (14, 60, 40, 6) ve sağ el kuralınınkileri (44, 22, 14, 50) birebir veriyor.

| | t1 | t2 | t3 | t4 | **Toplam** | 30 yeni labirent |
|---|---|---|---|---|---|---|
| En kısa yol | 6 | 8 | 6 | 6 | 26 | |
| Sağ el kuralı | 44 | 22 | 14 | 50 | **130** | 23/30, ort. 30,1 |
| Sol el kuralı (sanal dron) | 32 | 54 | 48 | 24 | 158 | 23/30, ort. 30,7 |
| Öğretmen (taklit edilen kural) | 12 | 28 | 40 | 6 | 86 | 30/30, ort. 23,2 |
| v1 Gemma (BFS öğretmen) | 66 | 42 | döngü | 52 | başarısız | |
| **v2 Gemma (Webots, tek başına)** | 14 | 60 | 40 | 6 | **120** | **30/30, ort. 21,1** |
| v2 Gemma + güvenlik katmanı | 14 | 60 | 40 | 6 | 120 | 30/30, ort. 21,2 (koruma 328 kararda 4 kez devreye girdi) |
| Gemini, kamera + sensör (4 deneme ort.) | 10 | 53,5 | 18 | 6 | 87,5 | |

- Yeni labirentlerde model sağ el kuralından hem daha güvenilir (30/30'a karşı 23/30; sağ el kuralı döngülü labirentlerde dönüp duruyor) hem de ortalamada %30 daha kısa.
- Webots'ta 4 labirentte toplam 48 kavşak kararının hiçbiri geçersiz değildi, güvenlik katmanı hiç devreye girmedi (0). t4'ü en kısa yoldan (6 adım) çözdü.
- Duvar takibi hedefe bakmıyor; sonucu labirente göre şansa bağlı. Sağ el kuralı t2 ve t3'te iyi, sol el kuralı aynı labirentlerde 54 ve 48 adım atıyor. Hedef dış duvara bağlı olmayan bir bölgedeyse ikisi de hiç çıkamıyor (yeni labirentlerin 7'si).
- t2 zayıf nokta: model 60 adım atıyor, öğretmen 28. İkisi 21. adıma kadar aynı gidiyor; (0, 2) kavşağına ikinci gelişte öğretmenin puanları güney 3,5, batı 3,75. Model bu çok yakın seçimde batıyı seçip yaklaşık 32 adımlık bir tura giriyor. %96 doğrulukla bile tek bir kavşak hatası yolu ikiye katlayabiliyor.
- Kamerası olan Gemini hâlâ t1–t4'te daha kısa yol buluyor; küçük model yalnız metin görüyor.

### v1 → v2: neyi, neden değiştirdim?

v1'de etiketi **haritanın tamamını bilen BFS** veriyordu. Ama modele giden metinde harita yok; model görmediği bilgiyi tahmin etmeye zorlandı. Sonuç: %59,2 doğruluk (basit "hedefe yaklaş" kuralı kadar), t3'te iki kavşak arasında salınım ve 4 labirentin hepsinde sağ el kuralından uzun yollar (66/44, 42/22, döngü/14, 52/50). Ayrıca v1'de doğruluğun ölçüldüğü 120 örneğin 60'ı eğitim verisinde birebir vardı, yani %59,2 olduğundan iyimserdi.

v2'de:
1. Öğretmen **yalnız metindeki bilgiyle** karar veriyor, yani etiket girdiden öğrenilebilir.
2. Tekrarlanan metinler atılıyor, doğrulama setinde eğitim metni yok.
3. Salınıma karşı kural tabanlı bir güvenlik katmanı eklendi.
4. Model, eğitim defterinin içinde kapalı döngüde de deneniyor: sadece "doğru cevap oranı" değil, labirenti gerçekten çözüp çözmediği ölçülüyor.

**Öğrendiklerim**
- Taklit öğrenmesinde öğretmenin, öğrencinin göremediği bilgiye dayanması tavanı belirliyor. v1'de sorun model değil, etiketti.
- Doğruluk yüksek olsa da asıl ölçü kapalı döngü: %96 doğrulukla bile bir kavşaktaki hata (t2) yolu ikiye katlayabiliyor.
- Webots'suz sanal dron, Webots sonuçlarını birebir verdiği için yüzlerce labirentte hızlı deneme yapmayı mümkün kıldı.
- Kamera olmadan, hedefin tam karşıda olduğu ya da iki yönün eşit göründüğü yerlerde küçük model Gemini'nin gerisinde kalıyor.

**t4 labirentinde yan yana (v1)**

| Gemini (kamera + sensör): 6 adım, 3 kat hızlı | Fine-tuning'li Gemma v1 (sadece metin): 52 adım, 24 kat hızlı |
|---|---|
| <img src="docs/t4_gemini.gif" width="320"> | <img src="docs/t4_gemma.gif" width="320"> |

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
- Fine-tuning'li model sadece metin görüyor, Gemini temel çizgisi kamera görüntüsünü de görüyor.
- v2'nin öğretmeni bir kural; model bu kuralı taklit ediyor, ondan daha iyi bir strateji keşfetmiyor. Yeni labirentlerde öğretmenden biraz kısa yol bulması (21,2'ye karşı 23,2) küçük farklardan geliyor.
- Model hedefin koordinatını biliyor, sağ el kuralı bilmiyor.
- Ücretsiz Gemini API kullanıldı: meşgul (503) ve kota (429) hataları daha küçük bir modele geçişe neden olabiliyor.

## Klasör yapısı

```
llm_labirent_dron/
├── worlds/
│   ├── labirent.wbt                 # 5x5 labirent
│   └── labirent_7x7_t1..t4.wbt      # 7x7 test labirentleri
├── controllers/hover_kontrol/
│   ├── hover_kontrol.py             # uçuş kontrolü, sensörler, harita, karar akışı
│   ├── karar_mantigi.py             # çıkmaz hesabı ve güvenlik katmanı (Webots'suz, test edilebilir)
│   ├── llm_karar.py                 # prompt, Gemini API ve yerel Ollama modeli
│   └── llm_test.py                  # Gemini anahtarı ve model kontrolü
├── araclar/
│   ├── labirent_uret.py             # rastgele labirent üretici (growing tree + döngüler)
│   ├── ft_veri_uret.py              # v1 veri üretici (BFS öğretmen)
│   ├── ft_veri_uret_v2.py           # v2 veri üretici (metindeki bilgiyle karar veren öğretmen)
│   └── labirent_sim.py              # Webots'suz sanal dron (kapalı döngü deneme)
├── tests/test_labirent.py           # otomatik testler (pytest)
├── gemma_labirent_finetune.ipynb    # v1 Kaggle defteri
└── gemma_labirent_finetune_v2.ipynb # v2 Kaggle defteri (çıktılarıyla)
```

## Kurulum ve çalıştırma

**Gerekenler:** [Webots R2025a](https://cyberbotics.com/), Python 3.10+ (3.12 ile test edildi). Dron için ek bir Python paketi gerekmiyor.

**A) Fine-tuning'li yerel model (varsayılan)**
1. [Ollama](https://ollama.com/download)'yı kur.
2. [Releases](https://github.com/ismihann/llm-dron-simulasyon/releases) sayfasından `gemma-3-1b-it.Q8_0.gguf` ve `Modelfile_v2` dosyalarını aynı klasöre indir, o klasörde `ollama create gemma-labirent-v2 -f Modelfile_v2` komutunu çalıştır.
3. `llm_karar.py` içinde `MODEL_TURU = "yerel"` olsun, Webots'ta `worlds/labirent_7x7_t1.wbt` dosyasını aç (**Tools → Preferences → Python command** kısmına Python yolunu yaz) ve ▶'ye bas. Ollama kapalıysa dron o adımda sağ el kuralına geçer ve bunu konsola yazar.

**Modeli kendin eğitmek istersen:** `gemma_labirent_finetune_v2.ipynb` defterini Kaggle'a aktar, GPU T4 ve Internet'i aç, *Save & Run All* de (toplam yaklaşık 4 saat). Defter veriyi kendisi üretir; çıktı sekmesinden `.gguf` ve `Modelfile_v2` iner.

**Testler:** `pip install pytest` ve proje kökünde `python -m pytest -q` (Webots ve GPU gerekmez).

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
| `GUVENLIK_KATMANI` | Yerel modelin kararını denetleyen salınım koruması açık/kapalı |
| `STRATEJI_UYARISI` | Genel strateji tavsiyesi açık/kapalı (sonucu kötüleştirdi) |

**Yeni labirent üretmek:** `python araclar/labirent_uret.py --boyut 7 --tohum 5 --dongu 0.12 --cikis orta`

## Kaynaklar

- Uçuş kontrolcüsü, Cyberbotics Ltd.'nin **Webots Mavic 2 Pro örnek kontrolcüsünden** uyarlanmıştır (Apache License 2.0).
- **Gemma 3**, Google'a aittir (Gemma Kullanım Şartları). Fine-tuning **Kaggle**'da **Unsloth** ile yapıldı, yerelde **Ollama** ile çalıştırıldı.
- Temel çizgi kararları **Google Gemini API** ile verildi.

## Lisans

MIT. Bkz. [LICENSE](LICENSE). Webots örneğinden türetilen kısımlar orijinal Apache 2.0 bildirimini korur. Fine-tuning yapılmış model ağırlıkları depoya dahil değildir ve Gemma Kullanım Şartları'na tabidir.
