"""
llm_karar.py - Dronun kavsaklarda LLM'e (Gemini) "hangi yone gideyim?" diye sormasi.

hover_kontrol.py bu dosyayi kullanir. Ek paket gerekmez (sadece Python'un
kendi urllib modulu).

API anahtari: ayni klasordeki api_anahtari.txt dosyasina tek satir olarak yaz.
"""

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

# ================= Ayarlar =================
API_ADRESI = "https://generativelanguage.googleapis.com/v1beta"
# Bos birakilirsa hesabindaki uygun bir "flash" modelini kendisi secer.
# Istersen elle yaz, or: MODEL =MODEL = "gemini-3.5-flash-lite"
MODEL = "gemini-3.5-flash-lite"
ZAMAN_ASIMI = 60          # saniye

# ---- Hangi model? ----
# "gemini": Google Gemini API (api_anahtari.txt gerekir, kamera goruntusu de gider)
# "yerel" : bilgisayardaki Ollama'da calisan, fine-tuning yapilmis Gemma (internet/anahtar gerekmez,
#           sadece metin: kamera goruntusu gonderilmez)
MODEL_TURU = "yerel"
YEREL_MODEL = "gemma-labirent-v2"         # Ollama'daki model adi (v1: "gemma-labirent")
OLLAMA_ADRESI = "http://localhost:11434"
HEDEF_BILGISI = "Cikis labirentin DOGU kenarinda (x > 5) bir aciklik."

KLASOR = os.path.dirname(os.path.abspath(__file__))
ANAHTAR_DOSYASI = os.path.join(KLASOR, "api_anahtari.txt")
KAYIT_DOSYASI = os.path.join(KLASOR, "llm_kayit.txt")

YONLER = ["dogu", "kuzey", "bati", "guney"]          # 0, 90, 180, 270 derece
YON_ADIM = {"dogu": (2, 0), "kuzey": (0, 2), "bati": (-2, 0), "guney": (0, -2)}

# Prompt'a strateji uyarisi eklensin mi? (hover_kontrol.py bunu ayarlar)
STRATEJI_UYARISI = False

STRATEJI_METNI = (
    " DIKKAT, ONEMLI STRATEJI: Labirentlerde hedefe giden yol cogu zaman duz "
    "degildir. Hedefe dogru giden (koordinati kuculten) bir koridor cikmaz "
    "olabilir; dogru yol bazen once hedeften UZAKLASIP sonra dolasarak varir. "
    "Sadece koordinata bakarak karar verme. Hedefin hangi tarafinin acik "
    "oldugunu dusun: hedefe yakin ama hep duvarla karsilasiyorsan, o taraftan "
    "giris yoktur, baska taraftan dolasmayi dene. Bir bolgede cok adim "
    "harcadiysan, hedeften uzak gorunse bile hic denenmemis yollari sec."
)

SISTEM_TALIMATI = (
    "Sen bir labirentte ucan bir dronun navigatorusun. Labirent 2 metrelik "
    "kare hucrelerden olusan bir izgara. Dron her kavsakta sana durumunu "
    "anlatacak, sen de hangi yone gidecegine karar vereceksin. Amacin cikisi "
    "olabildigince az adimda bulmak. Kurallar: sadece ACIK olan yonlerden "
    "birini secebilirsin. Daha once cok gidilen hucrelerden kacin, cikmaz "
    "oldugunu bildigin yerlere tekrar girme, hic gidilmemis yollari ve "
    "cikisa yaklastiran yonleri tercih et. Cevabini SADECE su JSON "
    "formatinda ver, baska hicbir sey yazma: "
    '{"yon": "dogu|kuzey|bati|guney", "neden": "kisa aciklama"}'
)


# ================= Yardimcilar =================
def _anahtar_oku():
    if not os.path.exists(ANAHTAR_DOSYASI):
        raise RuntimeError(f"API anahtari bulunamadi: {ANAHTAR_DOSYASI}")
    anahtar = open(ANAHTAR_DOSYASI, encoding="utf-8").read().strip()
    if not anahtar or "BURAYA" in anahtar:
        raise RuntimeError("api_anahtari.txt bos. Icine Gemini API anahtarini yapistir.")
    return anahtar


def _istek(yol, govde=None):
    """Gemini API'ye GET (govde yoksa) veya POST istegi atar, JSON dondurur."""
    adres = f"{API_ADRESI}/{yol}"
    veri = json.dumps(govde).encode("utf-8") if govde is not None else None
    istek = urllib.request.Request(adres, data=veri, method="POST" if veri else "GET")
    istek.add_header("x-goog-api-key", _anahtar_oku())
    istek.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as cevap:
        return json.loads(cevap.read().decode("utf-8"))


def _surum_puani(ad):
    sayilar = [float(s) for s in re.findall(r"\d+(?:\.\d+)?", ad)]
    return sayilar[0] if sayilar else 0.0


def model_adaylari():
    """Hesapta generateContent destekleyen 'flash' modellerini iyi->yedek sirasiyla listeler."""
    liste = _istek("models?pageSize=1000").get("models", [])
    yasak = ("tts", "live", "image", "audio", "embed", "banana", "computer",
             "native", "vision", "exp", "learnlm", "omni", "robotics")
    adaylar = []
    for m in liste:
        ad = m.get("name", "").replace("models/", "")
        if ("generateContent" in m.get("supportedGenerationMethods", [])
                and "flash" in ad and not any(y in ad for y in yasak)):
            adaylar.append((_surum_puani(ad), "lite" not in ad, "preview" not in ad, ad))
    adaylar.sort(reverse=True)
    return [a[3] for a in adaylar]


_ADAYLAR = []


def model_sec():
    """Kullanilacak modeli dondurur. Yerel modda Ollama'daki model adini,
    Gemini'de MODEL bossa en yeni flash modelini secer."""
    if MODEL_TURU == "yerel":
        return YEREL_MODEL
    global MODEL, _ADAYLAR
    if not _ADAYLAR:
        _ADAYLAR = model_adaylari()
        if MODEL and MODEL in _ADAYLAR:
            _ADAYLAR.remove(MODEL)
        if MODEL:
            _ADAYLAR.insert(0, MODEL)
    if not _ADAYLAR:
        raise RuntimeError("Uygun Gemini modeli bulunamadi. llm_karar.py icinde MODEL'i elle yaz.")
    if not MODEL:
        MODEL = _ADAYLAR[0]
    return MODEL


def _sonraki_model():
    """Simdiki model calismiyorsa listedeki bir sonrakine gecer."""
    global MODEL
    model_sec()
    i = _ADAYLAR.index(MODEL) if MODEL in _ADAYLAR else -1
    if i + 1 >= len(_ADAYLAR):
        return False
    MODEL = _ADAYLAR[i + 1]
    print(f"[LLM] Model degistiriliyor -> {MODEL}")
    return True


def yerel_sor(metin):
    """Ollama'daki fine-tuning'li Gemma'ya sorar. Egitimdeki formatin aynisi:
    sistem talimati + bos satir + durum metni, Gemma sohbet etiketleriyle."""
    istem = SISTEM_TALIMATI + (STRATEJI_METNI if STRATEJI_UYARISI else "") + "\n\n" + metin
    govde = {
        "model": YEREL_MODEL,
        "prompt": f"<start_of_turn>user\n{istem}<end_of_turn>\n<start_of_turn>model\n",
        "raw": True, "stream": False,
        "options": {"temperature": 0, "num_predict": 60, "stop": ["<end_of_turn>"]},
    }
    istek = urllib.request.Request(f"{OLLAMA_ADRESI}/api/generate",
                                   data=json.dumps(govde).encode("utf-8"), method="POST")
    istek.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as cevap:
            return json.loads(cevap.read().decode("utf-8"))["response"]
    except urllib.error.URLError as e:
        raise RuntimeError(f"Ollama'ya ulasilamadi ({OLLAMA_ADRESI}). Ollama acik mi? {e}")


def llm_sor(metin, foto=None):
    """Tek bir soru sorar, modelin yazdigi metni dondurur.
    Yerel modda Ollama'ya (sadece metin), Gemini'de foto verilirse (jpg dosya yolu)
    goruntu de sorunun icine eklenir. Model yogunsa (503) once biraz bekler,
    olmazsa bir sonraki modele gecer."""
    if MODEL_TURU == "yerel":
        return yerel_sor(metin)
    parcalar = [{"text": metin}]
    # foto: tek bir dosya yolu ya da {yon: dosya yolu} sozlugu
    if isinstance(foto, dict):
        fotolar = list(foto.items())
    elif foto:
        fotolar = [(None, foto)]
    else:
        fotolar = []
    for etiket, yol in fotolar:
        if not os.path.exists(yol):
            continue
        with open(yol, "rb") as f:
            veri = base64.b64encode(f.read()).decode("ascii")
        if etiket:
            parcalar.append({"text": f"{etiket.upper()} yonune bakan kamera goruntusu:"})
        tur = "image/png" if yol.lower().endswith(".png") else "image/jpeg"
        parcalar.append({"inlineData": {"mimeType": tur, "data": veri}})
    govde = {
        "systemInstruction": {"parts": [{"text": SISTEM_TALIMATI
                                         + (STRATEJI_METNI if STRATEJI_UYARISI else "")}]},
        "contents": [{"role": "user", "parts": parcalar}],
    }
    son_hata = ""
    while True:
        for deneme in range(2):
            try:
                cevap = _istek(f"models/{model_sec()}:generateContent", govde)
                parcalar = cevap["candidates"][0]["content"]["parts"]
                return "".join(p.get("text", "") for p in parcalar if not p.get("thought"))
            except urllib.error.HTTPError as h:
                son_hata = f"HTTP {h.code}: " + h.read().decode("utf-8", "replace")[:200]
                if h.code in (429, 500, 503) and deneme == 0:
                    print(f"[LLM] {MODEL} mesgul ({h.code}), 5 s bekleniyor...")
                    time.sleep(5)
                    continue
                if h.code in (400, 401, 403):
                    raise RuntimeError(son_hata)   # anahtar/istek hatasi: model degistirmek fayda etmez
                break                              # 404/429/5xx: sonraki modele gec
        if not _sonraki_model():
            raise RuntimeError("Hicbir model cevap vermedi. Son hata: " + son_hata)


# ================= Prompt =================
def prompt_olustur(hucre, yon_indeksi, acik, ziyaret, gezilen_yol, adim, bos=None):
    """
    hucre: (x, y)   yon_indeksi: 0=dogu 1=kuzey 2=bati 3=guney
    acik: {"dogu": True, ...} mutlak yonlere gore
    bos : {"dogu": (hucre_sayisi, en_az_mi), ...} verilirse koridor uzunlugu da yazilir
    """
    satirlar = [
        f"Adim {adim}. Simdiki hucren: {hucre}. Burnun {YONLER[yon_indeksi].upper()} yonune bakiyor.",
        f"Hedef: {HEDEF_BILGISI}",
        "Etrafindaki yonler:",
    ]
    for yon in YONLER:
        dx, dy = YON_ADIM[yon]
        komsu = (hucre[0] + dx, hucre[1] + dy)
        if acik[yon]:
            n = ziyaret.get(komsu, 0)
            bilgi = "hic gidilmedi" if n == 0 else f"daha once {n} kez gidildi"
            uzunluk = ""
            if bos is not None:
                sayi, en_az = bos[yon]
                if en_az:
                    uzunluk = f", en az {sayi} hucre bos (koridor devam ediyor)"
                else:
                    uzunluk = f", {sayi} hucre sonra duvar"
            satirlar.append(f"  - {yon}: ACIK{uzunluk} -> {komsu} ({bilgi})")
        else:
            satirlar.append(f"  - {yon}: duvar")
    satirlar.append(f"Bu hucreye {ziyaret.get(hucre, 0)}. gelisin.")
    son = gezilen_yol[-15:]
    satirlar.append("Gezdigin yol (son 15 hucre): " + " -> ".join(str(c) for c in son))
    tekrarli = [str(c) for c, n in ziyaret.items() if n >= 2]
    if tekrarli:
        satirlar.append("Birden fazla gidilen hucreler: " + ", ".join(tekrarli))
    satirlar.append("Hangi yone gideyim? Sadece JSON ver.")
    return "\n".join(satirlar)


def cevabi_coz(metin):
    """LLM metninden {'yon':..., 'neden':...} cikarir."""
    eslesme = re.search(r"\{.*\}", metin, re.S)
    if not eslesme:
        raise ValueError("JSON bulunamadi")
    veri = json.loads(eslesme.group(0))
    yon = str(veri.get("yon", "")).lower().strip()
    yon = yon.replace("ğ", "g").replace("ü", "u").replace("ı", "i")
    if yon not in YONLER:
        raise ValueError(f"gecersiz yon: {yon}")
    return yon, str(veri.get("neden", ""))


def kaydet(satir):
    with open(KAYIT_DOSYASI, "a", encoding="utf-8") as f:
        f.write(satir + "\n")


# ================= Ana fonksiyon =================
def llm_karari(hucre, yon_indeksi, acik, ziyaret, gezilen_yol, adim, bos=None, foto=None,
               foto_notu=None):
    """
    LLM'den mutlak bir yon ister. Gecersiz cevapta bir kez daha sorar.
    Donus: (yon, neden)  ya da hata olursa (None, hata_mesaji)
    """
    metin = prompt_olustur(hucre, yon_indeksi, acik, ziyaret, gezilen_yol, adim, bos)
    if foto_notu:
        metin += "\n" + foto_notu
    elif isinstance(foto, dict):
        metin += (f"\nEkte dronun bu kavsakta her ACIK yone donup cektigi kamera "
                  f"goruntuleri var ({', '.join(y.upper() for y in foto)}). Her goruntunun "
                  "ustunde hangi yone baktigi yaziyor. Duvarlar bej renkli, zemin "
                  "kahverengi-pembe dama tahtasi, HEDEF parlak YESIL zemin. Goruntuleri "
                  "KARSILASTIR: hangi koridor daha uzun, hangisi cikmaz gibi gorunuyor, "
                  "hangisinde yan gecitler var, yesil hedef herhangi birinde gorunuyor mu?")
    elif foto:
        metin += (f"\nEkte dronun on kamerasinin goruntusu var: burnunun baktigi "
                  f"{YONLER[yon_indeksi].upper()} yonunu gosteriyor. Duvarlar bej renkli, "
                  "zemin kahverengi-pembe dama tahtasi, HEDEF parlak YESIL zemin. "
                  "Goruntuye bakarak koridorun ne kadar uzadigini, ilerideki yan "
                  "gecitleri ve gorunuyorsa yesil hedefi degerlendir.")
    for deneme in range(2):
        try:
            baslangic = time.time()
            cevap = llm_sor(metin, foto)
            sure = time.time() - baslangic
            yon, neden = cevabi_coz(cevap)
            if not acik[yon]:
                metin += f"\nUYARI: '{yon}' yonu DUVAR. Sadece ACIK yonlerden birini sec."
                kaydet(f"ADIM {adim} {hucre}: GECERSIZ (duvar) -> {cevap.strip()}")
                continue
            foto_adi = (", ".join(os.path.basename(v) for v in foto.values())
                        if isinstance(foto, dict) else (os.path.basename(foto) if foto else ""))
            kaydet(f"ADIM {adim} {hucre}: {yon} | {neden} | {sure:.1f} s"
                   + (f" | foto: {foto_adi}" if foto_adi else ""))
            return yon, neden
        except Exception as e:  # noqa: BLE001
            kaydet(f"ADIM {adim} {hucre}: HATA {e}")
            if deneme == 1:
                return None, str(e)
            metin += "\nUYARI: Cevabin okunamadi. SADECE istenen JSON'u yaz."
    return None, "LLM gecerli bir yon vermedi"
