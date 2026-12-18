"""
ft_veri_uret_v2.py - Fine-tuning verisi, 2. surum (Webots GEREKMEZ).

1. surumden farki: ETIKETI VEREN OGRETMEN DEGISTI.
  v1: Etiket, labirentin TAMAMINI bilen BFS'in en kisa yol yonuydu. Ama modele
      giden metinde harita yok; model gormedigi bilgiyi tahmin etmeye zorlaniyordu
      (dogrulukta %59 tavan, t3'te salinim).
  v2: Etiket, SADECE METINDE YAZAN bilgiyle karar veren bir ogretmenden gelir:
        aday yonler = cikmaz uyarisi olmayan acik yonler (hepsi cikmazsa tum acik yonler)
        puan(yon)   = komsu hucrenin hedefe Manhattan uzakligi (hucre)
                      + 1.5 x komsuya daha once gidilme sayisi
                      - 0.25 (dron zaten o yone bakiyorsa, duz gitmeyi sever)
        etiket      = en dusuk puanli yon
      Ogretmenin katsayilari (1.5 ve 0.25), test labirentleri (t1-t4) DEGIL,
      ayri 300 rastgele labirentte (tohum 20000-20299) secildi.

Ayrica:
  - Ayni istem metni egitimde bir kez tutulur (tekrarlar atilir).
  - Dogrulama setinde egitimde birebir bulunan istem metni YOKTUR (sizinti yok).
  - Test labirentleri (tohum 1-4 = t1..t4) ve secim labirentleri (20000+) egitime katilmaz.

Kullanim (proje kokunde):
    python araclar/ft_veri_uret_v2.py
Cikti: ft_veri_v2/egitim.jsonl, ft_veri_v2/dogrulama.jsonl, ft_veri_v2/ozet.json
"""
import argparse
import json
import os
import random
import sys
from collections import Counter

KLASOR = os.path.dirname(os.path.abspath(__file__))
PROJE = os.path.dirname(KLASOR)
sys.path.insert(0, KLASOR)
import ft_veri_uret as V1                      # noqa: E402 (labirent, sensor, cikmaz: v1 ile ayni)
from ft_veri_uret import llm_karar, YONLER, ADIM, TERS  # noqa: E402

UZAKLIK_KATSAYI = 1.0
ZIYARET_KATSAYI = 1.5
DUZ_BONUS = 0.25
TEST_TOHUMLARI = {1, 2, 3, 4}


def komsu(hxy, yon):
    d = llm_karar.YON_ADIM[yon]
    return (hxy[0] + d[0], hxy[1] + d[1])


def aday_yonler(acik, canli):
    aciklar = [y for y in YONLER if acik[y]]
    if canli:
        return [y for y in aciklar if y in canli] or aciklar
    return aciklar


def ogretmen(acik, canli, hxy, hedef_xy, ziyaret, bakis):
    """Sadece istem metninde bulunan bilgiyle karar verir."""
    def puan(y):
        k = komsu(hxy, y)
        uzaklik = (abs(k[0] - hedef_xy[0]) + abs(k[1] - hedef_xy[1])) / 2   # hucre cinsinden
        p = UZAKLIK_KATSAYI * uzaklik + ZIYARET_KATSAYI * ziyaret.get(k, 0)
        if y == YONLER[bakis]:
            p -= DUZ_BONUS
        return (p, YONLER.index(y))
    return min(aday_yonler(acik, canli), key=puan)


def gezin(N, tohum, rnd, p_hata, en_fazla=250):
    """Labirentte sanal dron gezdirir; her kavsakta (istem, ogretmen etiketi) kaydeder.
    Farkli durumlar gorulsun diye p_hata olasilikla rastgele acik bir yone gider."""
    dogu, kuzey, hedef = V1.labirent_olustur(N, tohum)
    hedef_xy = V1.xy(N, hedef)
    llm_karar.HEDEF_BILGISI = V1.hedef_bilgisi(N, hedef_xy)

    h = (0, 0)
    bakis = 0
    yol = [V1.xy(N, h)]
    ziyaret = Counter({V1.xy(N, h): 1})
    harita = {}
    ornekler = []
    for _ in range(en_fazla):
        if h == hedef:
            break
        acik = V1.acik_yonler(N, dogu, kuzey, h)
        hxy = V1.xy(N, h)
        harita[hxy] = {y for y, a in acik.items() if a}
        yon = None
        if len(yol) > 1:
            geldigi = TERS[YONLER[bakis]]
            secenek = [y for y in YONLER if acik[y] and y != geldigi]
            if len(secenek) == 1:
                yon = secenek[0]
            elif not secenek:
                yon = geldigi
        if yon is None:
            bos = {y: V1.bos_hucre(N, dogu, kuzey, h, y) for y in YONLER}
            metin = llm_karar.prompt_olustur(hxy, bakis, acik, dict(ziyaret), list(yol),
                                             len(yol) - 1, bos)
            ek, canli = V1.ek_bilgi_metni(harita, hedef_xy, hxy, acik)
            if ek:
                metin += "\n" + ek
            etiket = ogretmen(acik, canli, hxy, hedef_xy, ziyaret, bakis)
            ornekler.append({"metin": metin, "etiket": etiket, "tohum": tohum})
            yon = etiket
            if rnd.random() < p_hata:
                yon = rnd.choice([y for y in YONLER if acik[y]])
        bakis = YONLER.index(yon)
        h = (h[0] + ADIM[yon][0], h[1] + ADIM[yon][1])
        yol.append(V1.xy(N, h))
        ziyaret[V1.xy(N, h)] += 1
    return ornekler


def cevap_metni(yon):
    return json.dumps({"yon": yon, "neden": f"Hedefe yaklastiran ve az gidilen yon {yon}."},
                      ensure_ascii=False)


def sohbet(o):
    return {"messages": [
        {"role": "system", "content": llm_karar.SISTEM_TALIMATI},
        {"role": "user", "content": o["metin"]},
        {"role": "assistant", "content": cevap_metni(o["etiket"])},
    ]}


def uret(tohumlar, rnd):
    tum = []
    for t in tohumlar:
        tum += gezin(7, t, rnd, rnd.choice([0.0, 0.15, 0.3, 0.5]))
    return tum


def tekillestir(ornekler, yasak=frozenset()):
    goruldu, cikti = set(yasak), []
    for o in ornekler:
        if o["metin"] not in goruldu:
            goruldu.add(o["metin"])
            cikti.append(o)
    return cikti


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--egitim", type=int, default=1200)
    ap.add_argument("--dogrulama", type=int, default=60)
    ap.add_argument("--tohum", type=int, default=2026)
    ap.add_argument("--cikti", default=os.path.join(PROJE, "ft_veri_v2"))
    a = ap.parse_args()

    rnd = random.Random(a.tohum)
    egitim_t = [t for t in range(100, 100 + a.egitim) if t not in TEST_TOHUMLARI]
    dogr_t = list(range(10000, 10000 + a.dogrulama))
    ham_egitim = uret(egitim_t, rnd)
    ham_dogr = uret(dogr_t, rnd)
    egitim = tekillestir(ham_egitim)
    dogr = tekillestir(ham_dogr, yasak=frozenset(o["metin"] for o in egitim))

    os.makedirs(a.cikti, exist_ok=True)
    for ad, veri in (("egitim.jsonl", egitim), ("dogrulama.jsonl", dogr)):
        with open(os.path.join(a.cikti, ad), "w", encoding="utf-8") as f:
            for o in veri:
                f.write(json.dumps(sohbet(o), ensure_ascii=False) + "\n")
    ozet = {
        "egitim_labirent": len(egitim_t), "dogrulama_labirent": len(dogr_t),
        "egitim_ham": len(ham_egitim), "egitim_tekil": len(egitim),
        "dogrulama_ham": len(ham_dogr), "dogrulama_sizintisiz": len(dogr),
        "etiket_egitim": dict(Counter(o["etiket"] for o in egitim)),
        "etiket_dogrulama": dict(Counter(o["etiket"] for o in dogr)),
    }
    with open(os.path.join(a.cikti, "ozet.json"), "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=2)
    print(json.dumps(ozet, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
