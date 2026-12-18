"""
hover_kontrol.py - Mavic 2 Pro labirent kontrolcusu (Katman 1: ucus kontrolu)

Yapabildikleri:
  - 1 m yukseklikte havada sabit durma (denge + yukseklik)
  - GPS ile konum tutma
  - Hucre hucre hareket komutlari: ileri, sol, sag, geri

Klavye (3D gorunume bir kez tiklayip):
  Yukari ok / W : 1 hucre ileri
  Sol ok    / A : yerinde 90 derece sola don
  Sag ok    / D : yerinde 90 derece saga don
  Asagi ok  / S : yerinde 180 derece geri don

Webots R2025a, Python. Temel ucus kodu Webots'un Mavic 2 Pro orneginden
(Cyberbotics, Apache 2.0) uyarlanmistir.
"""

import math
import os

import karar_mantigi
from controller import Robot, Keyboard

FOTO_KLASORU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kamera_kayit")

# ================= Ayarlar =================
HEDEF_YUKSEKLIK = 1.0    # metre
HUCRE = 2.0              # labirent hucre boyu (metre)
LABIRENT_YARI = 5.0      # labirent -5..+5 arasinda (dunyadan okunur)
CIKIS = (6.0, 4.0)       # cikis hucresi (dunyadan okunur)
HEDEF_METNI = "Cikis labirentin DOGU kenarinda, (6, 4) hucresinde."
MAKS_ADIM = 200          # bu kadar hucre adiminda cikamazsa BASARISIZ

# Dronun kamerasi (sol ustteki kucuk pencere). Acmak simulasyonu biraz yavaslatir.
KAMERA_ACIK = True

# LLM'e ne kadar bilgi verilsin?
#   1 : sadece ACIK / duvar
#   2 : ACIK / duvar + o yonde kac hucre bos (mesafe sensorunden)
#   3 : seviye 2 + dronun on kamerasinin goruntusu (KAMERA_ACIK = True olmali)
#   4 : seviye 2 + kavsakta dron her acik yone donup fotograf ceker,
#       LLM tum yonlerin fotograflarini birlikte gorur (yavas)
#   5 : HIBRIT: seviye 2 + genis acili (~160 derece) kameradan TEK fotograf.
#       Donmeden on, sol ve sag ayni karede gorunur (hizli)
BILGI_SEVIYESI = 5
KAMERA_EGIM = 0.2   # kamera ne kadar asagi baksin (radyan, 0 = tam karsiya)

# ================= IYILESTIRMELER (sirayla acilacak) =================
# 1) Prompt'a "hedefe ulasmak icin bazen once uzaklasmak gerekir" uyarisi
STRATEJI_UYARISI = False
# 2) Cikmaz isaretleme: kesfedilen cikmaz bolgeleri LLM'e "CIKMAZ, girme" diye soyle
CIKMAZ_ISARETLE = True
# v2: yerel modelin kararini denetleyen salinim korumasi (karar_mantigi.salinim_korumasi)
GUVENLIK_KATMANI = True
# 3) Denemeler arasi hafiza: deneme bitince haritayi kaydet, ayni labirentte
#    bir sonraki denemede bilinen yolu ve cikmazlari LLM'e ver
DENEMELER_ARASI_HAFIZA = False
# 4) (ek) Genis kamera goruntusunu sol/orta/sag 3 parcaya bolup yon adiyla gonder
GORUNTU_BOL = False
# 5) (ek) Hedefin koordinatini LLM'e ver. False = sadece "yesil zemini bul"
HEDEF_KOORDINATI_VER = True

# LLM'e sadece kavsaklarda sor (koridor ve cikmazda tek secenek var, sormaya gerek yok)
SADECE_KAVSAKTA_SOR = True

# Calisma modu:
#   "klavye"    : sen ok tuslariyla yonetirsin
#   "liste"     : OTOMATIK_KOMUTLAR listesini sirayla uygular
#   "sag_duvar" : sag el kurali ile labirenti kendi cozer (LLM'siz referans)
#   "llm"       : her kavsakta Gemini'ye sorar (llm_karar.py, api_anahtari.txt)
MOD = "llm"

# "liste" modunda kullanilacak komutlar
OTOMATIK_KOMUTLAR = []
# Ornek (labirenti cozen yol):
# OTOMATIK_KOMUTLAR = ['sol', 'ileri', 'sag', 'ileri', 'sol', 'ileri', 'ileri',
#                      'sag', 'ileri', 'ileri', 'sag', 'ileri', 'sol', 'ileri',
#                      'sol', 'ileri', 'ileri', 'sag', 'ileri']

# Webots Mavic orneginden alinan sabitler
K_VERTICAL_THRUST = 68.5
K_VERTICAL_OFFSET = 0.6
K_VERTICAL_P = 3.0
K_ROLL_P = 50.0
K_PITCH_P = 30.0

# Konum tutma (PD)
K_KONUM_P = 1.0
K_KONUM_D = 1.5
MAKS_EGIM = 1.0

# Yon tutma (PD)
K_YAW_P = 1.5
K_YAW_D = 0.8
MAKS_YAW = 1.3

# Hareket bitti sayilmasi icin toleranslar
KONUM_TOL = 0.25   # metre
YAW_TOL = 0.06     # radyan (~3.5 derece)
HIZ_TOL = 0.15     # m/s
ZAMAN_ASIMI = 8.0  # saniye: bu surede hedefe varamazsa engel var say


def clamp(deger, alt, ust):
    return max(alt, min(deger, ust))


def aci_farki(hedef, simdiki):
    """Iki aci arasindaki farki -pi..pi araligina getirir."""
    return (hedef - simdiki + math.pi) % (2 * math.pi) - math.pi


def hucre_merkezi(deger):
    """Bir koordinati en yakin hucre merkezine yuvarlar (-4,-2,0,2,4,...)."""
    return round((deger + LABIRENT_YARI - HUCRE / 2) / HUCRE) * HUCRE \
        - LABIRENT_YARI + HUCRE / 2


# ================= Kurulum =================
robot = Robot()
timestep = int(robot.getBasicTimeStep())
LABIRENT_ADI = "varsayilan"

# Labirent bilgisini dunya dosyasindan (Mavic'in customData alani) oku
try:
    import json
    _bilgi = json.loads(robot.getCustomData())
    HUCRE = float(_bilgi["hucre"])
    LABIRENT_YARI = _bilgi["boyut"] * HUCRE / 2
    CIKIS = tuple(_bilgi["cikis"])
    HEDEF_METNI = _bilgi["hedef"]
    MAKS_ADIM = _bilgi["boyut"] ** 2 * 4
    LABIRENT_ADI = f"{_bilgi['boyut']}x{_bilgi['boyut']}_t{_bilgi.get('tohum', 0)}"
    print(f"Labirent: {_bilgi['boyut']}x{_bilgi['boyut']}, cikis {CIKIS}")
except (ValueError, KeyError):
    print("Labirent bilgisi yok, varsayilan 5x5 kullaniliyor.")

imu = robot.getDevice("inertial unit")
imu.enable(timestep)
gps = robot.getDevice("gps")
gps.enable(timestep)
gyro = robot.getDevice("gyro")
gyro.enable(timestep)
# Mesafe sensorleri (metre cinsinden, 4 m'ye kadar olcer)
sensorler = {}
for yon in ("on", "sol", "sag", "arka"):
    sensorler[yon] = robot.getDevice(yon + " mesafe")
    sensorler[yon].enable(timestep)
DUVAR_ESIGI = 1.5   # hucre merkezinden duvara ~0.95 m; 1.5 m'den yakinsa kapali

# Kamera ve gimbal (kamerayi sabit tutan motorlar)
kamera = robot.getDevice("camera")
if KAMERA_ACIK:
    kamera.enable(timestep)
# Genis acili kamera (seviye 5). Dunyada yoksa None olur.
genis_kamera = robot.getDevice("genis kamera")
if genis_kamera is not None and BILGI_SEVIYESI >= 5:
    genis_kamera.enable(timestep)
kamera_roll = robot.getDevice("camera roll")
kamera_pitch = robot.getDevice("camera pitch")

klavye = robot.getKeyboard()
klavye.enable(timestep)

motorlar = [robot.getDevice(isim) for isim in (
    "front left propeller", "front right propeller",
    "rear left propeller", "rear right propeller")]
for m in motorlar:
    m.setPosition(float("inf"))
    m.setVelocity(1.0)

while robot.step(timestep) != -1:
    if robot.getTime() > 1.0:
        break

x0, y0, _ = gps.getValues()
hedef_x = hucre_merkezi(x0)
hedef_y = hucre_merkezi(y0)
# Yonu 0, 90, 180, 270 dereceden birine yuvarla
hedef_yaw = round(imu.getRollPitchYaw()[2] / (math.pi / 2)) * (math.pi / 2)

print("Kalkis basliyor.")
print("Klavye: ok tuslari veya W/A/S/D  (once 3D gorunume tikla)")

komut_sirasi = list(OTOMATIK_KOMUTLAR) if MOD == "liste" else []
mesgul = True          # kalkis bitene kadar komut alma
komut_sayisi = 0
cikis_bildirildi = False
onceki_hedef = (hedef_x, hedef_y, hedef_yaw)
komut_zamani = 0.0


def acik_yonler():
    """Hangi yonlerin acik oldugunu sozluk olarak dondurur."""
    return {yon: s.getValue() > DUVAR_ESIGI for yon, s in sensorler.items()}


def durum_metni():
    a = acik_yonler()
    return "  ".join(f"{y}:{'ACIK' if a[y] else 'duvar'}" for y in ("on", "sol", "sag"))


# ---------- Hafiza (Adim 12) ----------
ziyaret = {}        # {(x, y): kac kez gelindi}
gezilen_yol = []    # gelinen hucrelerin sirasi


def hafizaya_yaz(hx, hy):
    hucre = (int(round(hx)), int(round(hy)))
    ziyaret[hucre] = ziyaret.get(hucre, 0) + 1
    gezilen_yol.append(hucre)
    return hucre


def hafiza_metni(hucre):
    return (f"bu hucreye {ziyaret[hucre]}. gelis, "
            f"farkli hucre: {len(ziyaret)}, adim: {len(gezilen_yol) - 1}")


# ---------- LLM (Asama 5) ----------
llm_soru_sayisi = 0
koruma_sayisi = 0   # guvenlik katmaninin LLM kararini degistirdigi sayi
if MOD == "llm":
    import llm_karar
    llm_karar.HEDEF_BILGISI = (f"{HEDEF_METNI} Labirent x ve y icin "
                               f"{-LABIRENT_YARI + HUCRE / 2:.0f} ile "
                               f"{LABIRENT_YARI - HUCRE / 2:.0f} arasinda.")
    if not HEDEF_KOORDINATI_VER:
        llm_karar.HEDEF_BILGISI = (
            "Hedef parlak YESIL bir zemin. Yeri BILINMIYOR; kamerayla ara. "
            f"Labirent x ve y icin {-LABIRENT_YARI + HUCRE / 2:.0f} ile "
            f"{LABIRENT_YARI - HUCRE / 2:.0f} arasinda.")
    llm_karar.STRATEJI_UYARISI = STRATEJI_UYARISI
    print(f"LLM modu. Model: {llm_karar.model_sec()}")
    print(f"Iyilestirmeler: strateji={STRATEJI_UYARISI}  cikmaz={CIKMAZ_ISARETLE}  "
          f"hafiza={DENEMELER_ARASI_HAFIZA}  goruntu_bol={GORUNTU_BOL}  "
          f"hedef_koord={HEDEF_KOORDINATI_VER}")
    llm_karar.kaydet(f"===== Yeni deneme ({LABIRENT_ADI}), model: {llm_karar.model_sec() if llm_karar.MODEL_TURU == 'yerel' else llm_karar.MODEL}, "
                     f"seviye {BILGI_SEVIYESI}, strateji={STRATEJI_UYARISI}, "
                     f"cikmaz={CIKMAZ_ISARETLE}, hafiza={DENEMELER_ARASI_HAFIZA}, "
                     f"goruntu_bol={GORUNTU_BOL}, hedef_koord={HEDEF_KOORDINATI_VER} =====")


def bos_hucre_sayisi(mesafe):
    """Sensor mesafesinden o yonde kac hucre bos oldugunu hesaplar.
    Duvarlar hucre merkezinden 1, 3, 5... m uzakta; sensor merkezden 0.2 m
    ileride, duvar 0.05 m yari kalinlikta. 4 m (en fazla) = 'en az' demek."""
    if mesafe >= 3.95:
        return 2, True          # en az 2 hucre (sensor daha uzagi olcemiyor)
    duvar_uzakligi = mesafe + 0.25
    return max(0, round((duvar_uzakligi - 1) / HUCRE)), False


def mutlak_acik_yonler():
    """Sensorlerden (on/sol/sag/arka) mutlak yonlere (dogu/kuzey/...) cevirir.
    Donus: (acik sozlugu, bos hucre sozlugu, yon indeksi)"""
    a = acik_yonler()
    h = round(hedef_yaw / (math.pi / 2)) % 4
    goreceli = {"on": 0, "sol": 1, "arka": 2, "sag": 3}
    acik, bos = {}, {}
    for g, k in goreceli.items():
        yon = llm_karar.YONLER[(h + k) % 4]
        acik[yon] = a[g]
        bos[yon] = bos_hucre_sayisi(sensorler[g].getValue())
    return acik, bos, h



# ---------- Harita, cikmaz ve denemeler arasi hafiza ----------
acik_harita = {}        # {(x, y): set(acik mutlak yonler)}  -- kesfedilen harita
onceki_yol = []         # denemeler arasi hafizadan: bilinen en kisa yol
HAFIZA_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              f"hafiza_{LABIRENT_ADI}.json")
_YON_ADIM = {"dogu": (2, 0), "kuzey": (0, 2), "bati": (-2, 0), "guney": (0, -2)}


def komsu(h, yon):
    return karar_mantigi.komsu(h, yon)


def cikis_hucresi():
    return (int(round(CIKIS[0])), int(round(CIKIS[1])))


def cikmazlari_hesapla():
    """Kesfedilen haritada hedefe yol olmayan (cikmaz) hucreleri bulur.
    Bir hucrenin tum komsulari biliniyorsa ve biri haric hepsi cikmazsa o da cikmazdir."""
    if not gezilen_yol:
        return set()
    baslangic = gezilen_yol[0]
    hedef = cikis_hucresi()
    olu = set()
    degisti = True
    while degisti:
        degisti = False
        for h, aciklar in acik_harita.items():
            if h in olu or h == baslangic or h == hedef:
                continue
            komsular = [komsu(h, y) for y in aciklar]
            if hedef in komsular:
                continue
            if all(k in acik_harita or k in olu for k in komsular):
                canli = [k for k in komsular if k not in olu]
                if len(canli) <= 1:
                    olu.add(h)
                    degisti = True
    return olu


def yon_cikmaz_mi(hucre, yon):
    """Bu hucreden 'yon' tarafina gidilince, bu hucreye geri donmeden hedefe ya da
    kesfedilmemis bir hucreye ulasilabiliyor mu? Ulasilamiyorsa o yon cikmazdir.
    Hesap karar_mantigi.yon_cikmaz_mi'de (kod hesaplar, LLM sadece sonucu okur)."""
    return karar_mantigi.yon_cikmaz_mi(acik_harita, cikis_hucresi(), hucre, yon)


def en_kisa_yol(baslangic, hedef):
    """Bilinen harita uzerinde BFS ile en kisa yol (bulunamazsa [])."""
    onceki = {baslangic: None}
    kuyruk = [baslangic]
    while kuyruk:
        h = kuyruk.pop(0)
        if h == hedef:
            yol = [h]
            while onceki[yol[-1]] is not None:
                yol.append(onceki[yol[-1]])
            return yol[::-1]
        for y in acik_harita.get(h, ()):
            k = komsu(h, y)
            if k not in onceki and (k in acik_harita or k == hedef):
                onceki[k] = h
                kuyruk.append(k)
    return []


def hafiza_kaydet(basarili):
    veri = {"harita": {f"{h[0]},{h[1]}": sorted(a) for h, a in acik_harita.items()},
            "cikmazlar": [list(h) for h in cikmazlari_hesapla()],
            "basarili": basarili,
            "yol": [list(h) for h in (en_kisa_yol(gezilen_yol[0], cikis_hucresi())
                                     if basarili else [])]}
    with open(HAFIZA_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(veri, f)
    print(f"[HAFIZA] Kaydedildi: {os.path.basename(HAFIZA_DOSYASI)}")


def hafiza_yukle():
    global onceki_yol
    if not os.path.exists(HAFIZA_DOSYASI):
        print("[HAFIZA] Bu labirent icin onceki deneme yok.")
        return
    with open(HAFIZA_DOSYASI, encoding="utf-8") as f:
        veri = json.load(f)
    for k, aciklar in veri.get("harita", {}).items():
        x, y = (int(v) for v in k.split(","))
        acik_harita[(x, y)] = set(aciklar)
    onceki_yol = [tuple(h) for h in veri.get("yol", [])]
    print(f"[HAFIZA] Yuklendi: {len(acik_harita)} hucre, bilinen yol {len(onceki_yol) - 1 if onceki_yol else '-'} adim")


def harita_guncelle():
    acik, _, _ = mutlak_acik_yonler()
    hucre = (int(round(hedef_x)), int(round(hedef_y)))
    acik_harita[hucre] = {y for y, a in acik.items() if a}


def ek_bilgi_metni(hucre, acik):
    """Iyilestirme 2 ve 3 icin prompt'a eklenecek satirlar."""
    satirlar = []
    if CIKMAZ_ISARETLE:
        aciklar = [y for y in llm_karar.YONLER if acik[y]]
        isaretli = [y for y in aciklar if yon_cikmaz_mi(hucre, y)]
        canli = [y for y in aciklar if y not in isaretli]
        if isaretli:
            satirlar.append("CIKMAZ UYARISI (kesin bilgi): " + ", ".join(
                f"{y.upper()} yonu {komsu(hucre, y)} tamamen gezilmis ve hedefe cikmayan bir bolgeye gidiyor, girme"
                for y in isaretli) + ".")
            if canli:
                satirlar.append("Hedefe ya da henuz kesfedilmemis yerlere giden yon(ler): "
                                + ", ".join(f"{y.upper()} {komsu(hucre, y)}" for y in canli)
                                + ". Bunlardan birini sec.")
    if DENEMELER_ARASI_HAFIZA and onceki_yol:
        satirlar.append("ONCEKI DENEMEDEN BILGI: Bu labirenti daha once cozdun. Baslangictan hedefe "
                        "bilinen en kisa yol: " + " -> ".join(str(h) for h in onceki_yol) + ".")
        if hucre in onceki_yol:
            i = onceki_yol.index(hucre)
            if i + 1 < len(onceki_yol):
                sonraki = onceki_yol[i + 1]
                for y in llm_karar.YONLER:
                    if komsu(hucre, y) == sonraki:
                        satirlar.append(f"Bu yola gore buradan sonraki adim: {y.upper()} -> {sonraki}.")
    return "\n".join(satirlar)


def png_yaz(yol, genislik, yukseklik, satirlar_rgb):
    """Ek paket olmadan PNG dosyasi yazar (satirlar_rgb: her satir icin bytes)."""
    import struct
    import zlib

    def parca(tur, veri):
        return (struct.pack(">I", len(veri)) + tur + veri
                + struct.pack(">I", zlib.crc32(tur + veri) & 0xffffffff))
    ham = b"".join(b"\x00" + s for s in satirlar_rgb)
    with open(yol, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(parca(b"IHDR", struct.pack(">IIBBBBB", genislik, yukseklik, 8, 2, 0, 0, 0)))
        f.write(parca(b"IDAT", zlib.compress(ham, 6)))
        f.write(parca(b"IEND", b""))


def genis_goruntuyu_bol(h):
    """Genis kamera goruntusunu sol/orta/sag 3 parcaya boler, {yon: png yolu} dondurur."""
    os.makedirs(FOTO_KLASORU, exist_ok=True)
    g, y = genis_kamera.getWidth(), genis_kamera.getHeight()
    ham = genis_kamera.getImage()          # BGRA
    ucte = g // 3
    hucre = (int(round(hedef_x)), int(round(hedef_y)))
    yonler = [llm_karar.YONLER[(h + 1) % 4], llm_karar.YONLER[h], llm_karar.YONLER[(h + 3) % 4]]
    sonuc = {}
    for p, yon in enumerate(yonler):        # 0 = sol, 1 = orta, 2 = sag
        satirlar = []
        for r in range(y):
            bas = (r * g + p * ucte) * 4
            bgra = ham[bas: bas + ucte * 4]
            rgb = bytearray(ucte * 3)
            rgb[0::3] = bgra[2::4]
            rgb[1::3] = bgra[1::4]
            rgb[2::3] = bgra[0::4]
            satirlar.append(bytes(rgb))
        yol = os.path.join(FOTO_KLASORU, f"adim_{len(gezilen_yol) - 1:03d}_{hucre[0]}_{hucre[1]}_{yon}.png")
        png_yaz(yol, ucte, y, satirlar)
        sonuc[yon] = yol
    return sonuc


if MOD == "llm" and DENEMELER_ARASI_HAFIZA:
    hafiza_yukle()

def yon_komutlari(yon, h):
    fark = (llm_karar.YONLER.index(yon) - h) % 4
    return {0: ["ileri"], 1: ["sol", "ileri"], 2: ["geri", "ileri"],
            3: ["sag", "ileri"]}[fark]


YON_ACISI = {"dogu": 0.0, "kuzey": math.pi / 2, "bati": math.pi, "guney": -math.pi / 2}
fotolar = {}          # seviye 4: {yon: jpg yolu}
bakis_sayisi = 0      # seviye 4: fotograf icin yapilan donusler


def foto_cek(etiket, cihaz=None):
    os.makedirs(FOTO_KLASORU, exist_ok=True)
    hucre = (int(round(hedef_x)), int(round(hedef_y)))
    yol = os.path.join(FOTO_KLASORU,
                       f"adim_{len(gezilen_yol) - 1:03d}_{hucre[0]}_{hucre[1]}_{etiket}.jpg")
    (cihaz or kamera).saveImage(yol, 85)
    return yol


def llm_karar_ver(fotolar_hazir=None):
    """Kavsakta LLM'e sorar. Seviye 4'te once etrafa bakma komutlari dondurur,
    fotograflar cekilince 'karar' komutuyla tekrar cagrilir (fotolar_hazir dolu)."""
    global llm_soru_sayisi, koruma_sayisi
    acik, bos, h = mutlak_acik_yonler()
    if BILGI_SEVIYESI < 2:
        bos = None
    hucre = (int(round(hedef_x)), int(round(hedef_y)))
    if fotolar_hazir is None and SADECE_KAVSAKTA_SOR and len(gezilen_yol) > 1:
        geldigi = llm_karar.YONLER[(h + 2) % 4]
        secenek = [y for y in llm_karar.YONLER if acik[y] and y != geldigi]
        if len(secenek) == 1:
            print(f"[KORIDOR] tek yol: {secenek[0]}")
            return yon_komutlari(secenek[0], h)
        if not secenek:
            print("[CIKMAZ] geri donuluyor")
            return ["geri", "ileri"]
    # Yerel (fine-tuning'li) model: egitimdeki gibi sadece metin + cikmaz bilgisi, kamera yok
    if getattr(llm_karar, "MODEL_TURU", "gemini") == "yerel":
        llm_soru_sayisi += 1
        ek = ek_bilgi_metni(hucre, acik)
        if ek:
            print("[EK BILGI] " + ek.replace("\n", " | "))
        print("[LLM] Soruluyor... (yerel model, sadece metin)")
        yon, neden = llm_karar.llm_karari(hucre, h, acik, ziyaret, gezilen_yol,
                                          len(gezilen_yol) - 1, bos, None, ek or None)
        if yon is None:
            print(f"[LLM] Hata: {neden}. Bu adimda sag el kurali kullaniliyor.")
            return sag_duvar_karari()
        print(f"[LLM] Karar: {yon}  |  Neden: {neden}")
        if GUVENLIK_KATMANI:
            canli = karar_mantigi.canli_yonler(acik_harita, cikis_hucresi(), hucre, acik)
            yeni, devrede = karar_mantigi.salinim_korumasi(yon, acik, canli, hucre, ziyaret)
            if devrede:
                koruma_sayisi += 1
                print(f"[KORUMA] {yon} -> {yeni} (cikmaz ya da cok gidilmis yon)")
                llm_karar.kaydet(f"KORUMA {hucre}: {yon} -> {yeni}")
                yon = yeni
        return yon_komutlari(yon, h)
    # Seviye 5 (hibrit): genis acili kameradan tek foto, donmeden
    if BILGI_SEVIYESI >= 5 and genis_kamera is not None:
        llm_soru_sayisi += 1
        on_y = llm_karar.YONLER[h]
        sol_y = llm_karar.YONLER[(h + 1) % 4]
        sag_y = llm_karar.YONLER[(h + 3) % 4]
        if GORUNTU_BOL:
            foto = genis_goruntuyu_bol(h)
            notu = (f"Ekte genis acili kameranin goruntusu 3 parcaya bolundu. Her parcanin "
                    f"ustunde hangi YONE ait oldugu yaziyor ({sol_y.upper()}, {on_y.upper()}, "
                    f"{sag_y.upper()}). Arka ({llm_karar.YONLER[(h + 2) % 4].upper()}) gorunmuyor. "
                    "Duvarlar bej, zemin kahverengi-pembe dama tahtasi, HEDEF parlak YESIL zemin. "
                    "Yesil hedefi hangi parcada goruyorsan o YONU dusun; ama o yon DUVAR ise "
                    "oraya dogrudan gidemezsin, dolasman gerekir.")
        else:
            foto = foto_cek("genis", genis_kamera)
            notu = (f"Ekte dronun GENIS ACILI (yaklasik 160 derece, balik gozu) kamerasinin "
                    f"tek bir goruntusu var. Goruntunun ORTASI burnun baktigi {on_y.upper()} "
                    f"yonu, SOL kenari {sol_y.upper()}, SAG kenari {sag_y.upper()} yonu. "
                    f"Arka ({llm_karar.YONLER[(h + 2) % 4].upper()}) gorunmuyor. Kenarlar "
                    "bukuk gorunebilir. Duvarlar bej, zemin kahverengi-pembe dama tahtasi, "
                    "HEDEF parlak YESIL zemin. Sensor bilgisiyle goruntuyu BIRLIKTE kullan: "
                    "koridorlarin uzunlugu, yan gecitler ve yesil hedef nerede?")
        ek = ek_bilgi_metni(hucre, acik)
        if ek:
            notu = ek + "\n" + notu
            print("[EK BILGI] " + ek.replace("\n", " | "))
        print("[LLM] Soruluyor... (" + ("3 parca goruntuyle" if GORUNTU_BOL else "genis acili tek fotografla") + ")")
        yon, neden = llm_karar.llm_karari(hucre, h, acik, ziyaret, gezilen_yol,
                                          len(gezilen_yol) - 1, bos, foto, notu)
        if yon is None:
            print(f"[LLM] Hata: {neden}. Bu adimda sag el kurali kullaniliyor.")
            return sag_duvar_karari()
        print(f"[LLM] Karar: {yon}  |  Neden: {neden}")
        return yon_komutlari(yon, h)

    # Seviye 4: once her acik yone donup fotograf cek, sonra 'karar' ver
    if BILGI_SEVIYESI == 4 and KAMERA_ACIK and fotolar_hazir is None:
        fotolar.clear()
        # once burnun baktigi yon (donmeden), sonra digerleri
        sira = sorted([y for y in llm_karar.YONLER if acik[y]],
                      key=lambda y: (llm_karar.YONLER.index(y) - h) % 4 != 0)
        komutlar = []
        for y in sira:
            komutlar += [f"bak:{y}", f"foto:{y}"]
        print(f"[BAKIS] Acik yonlerin fotografi cekilecek: {sira}")
        return komutlar + ["karar"]

    llm_soru_sayisi += 1
    foto = None
    if fotolar_hazir:
        foto = dict(fotolar_hazir)
    elif BILGI_SEVIYESI >= 3 and KAMERA_ACIK:
        foto = foto_cek("on")
    print("[LLM] Soruluyor..." + (f" ({len(foto) if isinstance(foto, dict) else 1} fotografla)" if foto else ""))
    yon, neden = llm_karar.llm_karari(hucre, h, acik, ziyaret, gezilen_yol,
                                      len(gezilen_yol) - 1, bos, foto)
    if yon is None:
        print(f"[LLM] Hata: {neden}. Bu adimda sag el kurali kullaniliyor.")
        return sag_duvar_karari()
    print(f"[LLM] Karar: {yon}  |  Neden: {neden}")
    return yon_komutlari(yon, h)


# ---------- Sag el kurali (Asama 4) ----------
def sag_duvar_karari():
    """Sag el kurali: once sag, sonra on, sonra sol, hicbiri yoksa geri don."""
    a = acik_yonler()
    if a["sag"]:
        return ["sag", "ileri"]
    if a["on"]:
        return ["ileri"]
    if a["sol"]:
        return ["sol", "ileri"]
    return ["geri", "ileri"]


def komut_uygula(komut):
    """Bir komutu yeni hedef konum/yone cevirir."""
    global hedef_x, hedef_y, hedef_yaw
    if komut == "ileri":
        hedef_x += HUCRE * round(math.cos(hedef_yaw))
        hedef_y += HUCRE * round(math.sin(hedef_yaw))
    elif komut == "sol":
        hedef_yaw += math.pi / 2
    elif komut == "sag":
        hedef_yaw -= math.pi / 2
    elif komut == "geri":
        hedef_yaw += math.pi
    elif komut.startswith("bak:"):
        hedef_yaw = YON_ACISI[komut[4:]]
    hedef_yaw = aci_farki(hedef_yaw, 0.0)  # -pi..pi araligina getir


TUSLAR = {
    Keyboard.UP: "ileri", ord('W'): "ileri",
    Keyboard.LEFT: "sol", ord('A'): "sol",
    Keyboard.RIGHT: "sag", ord('D'): "sag",
    Keyboard.DOWN: "geri", ord('S'): "geri",
}

# ================= Ana dongu =================
while robot.step(timestep) != -1:
    roll, pitch, yaw = imu.getRollPitchYaw()
    x, y, yukseklik = gps.getValues()
    vx, vy, _ = gps.getSpeedVector()
    roll_hiz, pitch_hiz, yaw_hiz = gyro.getValues()

    # ---------- Hareket tamamlandi mi? ----------
    konum_hata = math.hypot(hedef_x - x, hedef_y - y)
    yaw_hata = aci_farki(hedef_yaw, yaw)
    hiz = math.hypot(vx, vy)
    hazir = (konum_hata < KONUM_TOL and abs(yaw_hata) < YAW_TOL
             and hiz < HIZ_TOL and abs(yukseklik - HEDEF_YUKSEKLIK) < 0.15)

    # Hedefe uzun sure varamadiysa (or. duvara carpti) onceki hucreye don
    if mesgul and komut_sayisi > 0 and robot.getTime() - komut_zamani > ZAMAN_ASIMI:
        hedef_x, hedef_y, hedef_yaw = onceki_hedef
        komut_zamani = robot.getTime()
        print("ENGEL! Hedefe varilamadi, onceki hucreye donuluyor.")

    if mesgul and hazir:
        mesgul = False
        hucre = (int(round(hedef_x)), int(round(hedef_y)))
        if not gezilen_yol or gezilen_yol[-1] != hucre:
            hafizaya_yaz(hedef_x, hedef_y)
        if MOD == "llm":
            harita_guncelle()
        print(f"HAZIR  hucre={hucre}  yon={math.degrees(hedef_yaw):.0f} derece"
              f"  |  {durum_metni()}  |  {hafiza_metni(hucre)}")
        vardi = abs(hedef_x - CIKIS[0]) < 0.5 and abs(hedef_y - CIKIS[1]) < 0.5
        cok_uzun = len(gezilen_yol) - 1 >= MAKS_ADIM
        if (vardi or cok_uzun) and not cikis_bildirildi:
            cikis_bildirildi = True
            print("*" * 60)
            if vardi:
                print(f"*** CIKIS BULUNDU!  Mod: {MOD}")
            else:
                print(f"*** BASARISIZ: {MAKS_ADIM} adimda cikis bulunamadi. Mod: {MOD}")
            if MOD == "llm":
                print(f"*** LLM'e soru    : {llm_soru_sayisi}")
                print(f"*** Koruma        : {koruma_sayisi}")
                print(f"*** Bilgi seviyesi: {BILGI_SEVIYESI}")
                print(f"*** Iyilestirme   : strateji={STRATEJI_UYARISI} cikmaz={CIKMAZ_ISARETLE} "
                      f"hafiza={DENEMELER_ARASI_HAFIZA} goruntu_bol={GORUNTU_BOL} "
                      f"hedef_koord={HEDEF_KOORDINATI_VER}")
                if BILGI_SEVIYESI >= 4:
                    print(f"*** Bakis donusu  : {bakis_sayisi} (fotograf icin)")
            print(f"*** Komut sayisi : {komut_sayisi}")
            print(f"*** Hucre adimi  : {len(gezilen_yol) - 1}")
            print(f"*** Farkli hucre : {len(ziyaret)}")
            print(f"*** Sure         : {robot.getTime():.1f} s (simulasyon)")
            print(f"*** Yol: {gezilen_yol}")
            print("*" * 60)
            if MOD == "llm":
                hafiza_kaydet(vardi)

    # ---------- Yeni komut al ----------
    if not mesgul:
        komut = None
        if komut_sirasi:
            komut = komut_sirasi.pop(0)
        elif MOD == "sag_duvar" and not cikis_bildirildi:
            komut_sirasi = sag_duvar_karari()
            print(f"Karar (sag el): {komut_sirasi}")
            komut = komut_sirasi.pop(0)
        elif MOD == "llm" and not cikis_bildirildi:
            komut_sirasi = llm_karar_ver()
            komut = komut_sirasi.pop(0)
        elif MOD == "klavye":
            tus = klavye.getKey()
            komut = TUSLAR.get(tus)
        # Seviye 4: fotograf cek (hareket yok) / tum fotograflarla karar ver
        if komut and komut.startswith("foto:"):
            yon_adi = komut[5:]
            fotolar[yon_adi] = foto_cek(yon_adi)
            print(f"[BAKIS] {yon_adi} fotografi cekildi")
            komut = None
        elif komut == "karar":
            komut_sirasi = llm_karar_ver(fotolar_hazir=fotolar)
            komut = komut_sirasi.pop(0) if komut_sirasi else None
        # Carpma korumasi: onu duvarsa ileri gitme
        if komut == "ileri" and not acik_yonler()["on"]:
            print("Onum duvar, ileri gidemem! (on mesafe = "
                  f"{sensorler['on'].getValue():.2f} m)")
            komut = None
        if komut:
            onceki_hedef = (hedef_x, hedef_y, hedef_yaw)
            komut_zamani = robot.getTime()
            komut_uygula(komut)
            mesgul = True
            if komut.startswith("bak:"):
                bakis_sayisi += 1
            else:
                komut_sayisi += 1
                print(f"Komut {komut_sayisi}: {komut}")

    # ---------- Konum tutma (dunya hatasi -> dron ekseni) ----------
    hata_x = hedef_x - x
    hata_y = hedef_y - y
    ileri_hata = math.cos(yaw) * hata_x + math.sin(yaw) * hata_y
    sol_hata = -math.sin(yaw) * hata_x + math.cos(yaw) * hata_y
    ileri_hiz = math.cos(yaw) * vx + math.sin(yaw) * vy
    sol_hiz = -math.sin(yaw) * vx + math.cos(yaw) * vy

    # pitch_bozucu < 0 -> ileri, roll_bozucu > 0 -> sola
    pitch_bozucu = -clamp(K_KONUM_P * ileri_hata - K_KONUM_D * ileri_hiz,
                          -MAKS_EGIM, MAKS_EGIM)
    roll_bozucu = clamp(K_KONUM_P * sol_hata - K_KONUM_D * sol_hiz,
                        -MAKS_EGIM, MAKS_EGIM)
    # yaw_bozucu > 0 -> sola don
    yaw_bozucu = clamp(K_YAW_P * yaw_hata - K_YAW_D * yaw_hiz,
                       -MAKS_YAW, MAKS_YAW)

    if yukseklik < 0.3:   # kalkista yatay duzeltme yapma
        pitch_bozucu = roll_bozucu = yaw_bozucu = 0.0

    # ---------- Denge + yukseklik + motor karisimi ----------
    roll_girdi = K_ROLL_P * clamp(roll, -1.0, 1.0) + roll_hiz + roll_bozucu
    pitch_girdi = K_PITCH_P * clamp(pitch, -1.0, 1.0) + pitch_hiz + pitch_bozucu
    yaw_girdi = yaw_bozucu

    fark = clamp(HEDEF_YUKSEKLIK - yukseklik + K_VERTICAL_OFFSET, -1.0, 1.0)
    dikey_girdi = K_VERTICAL_P * fark ** 3

    on_sol = K_VERTICAL_THRUST + dikey_girdi - roll_girdi + pitch_girdi - yaw_girdi
    on_sag = K_VERTICAL_THRUST + dikey_girdi + roll_girdi + pitch_girdi + yaw_girdi
    arka_sol = K_VERTICAL_THRUST + dikey_girdi - roll_girdi - pitch_girdi + yaw_girdi
    arka_sag = K_VERTICAL_THRUST + dikey_girdi + roll_girdi - pitch_girdi - yaw_girdi

    # Gimbal: dron yatarken kamera sallanmasin (Webots Mavic orneginden)
    kamera_roll.setPosition(clamp(-0.115 * roll_hiz, -0.5, 0.5))
    kamera_pitch.setPosition(clamp(KAMERA_EGIM - 0.1 * pitch_hiz, -0.5, 1.7))

    motorlar[0].setVelocity(on_sol)
    motorlar[1].setVelocity(-on_sag)
    motorlar[2].setVelocity(-arka_sol)
    motorlar[3].setVelocity(arka_sag)
