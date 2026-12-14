"""
ft_veri_uret.py - Fine-tuning icin egitim verisi uretir (Webots GEREKMEZ).

Ne yapar?
  1. labirent_uret.py ile AYNI algoritmayla cok sayida rastgele 7x7 labirent olusturur.
  2. Her labirentte sanal bir dron gezdirir (dronun gercekte gordugu bilgilerle:
     acik yonler, koridor uzunlugu, ziyaret sayilari, gezilen yol, cikmaz uyarisi).
  3. Her KAVSAKTA, dronun LLM'e gonderecegi metnin aynisini uretir ve yanina
     "dogru cevabi" yazar. Dogru cevap = labirentin tamamini bilen BFS'in
     soyledigi en kisa yol yonu (ogretmen / "uzman").
  4. Sonucu sohbet formatinda JSONL dosyasina yazar (her satir bir ornek).

Dron her zaman dogru gitmesin diye (yanlis yollardaki durumlari da ogrensin)
gezinti sirasinda bazen ogretmeni, bazen hatali bir "acgozlu" stratejiyi izler.
Etiket ise her zaman ogretmenin cevabidir.

Test labirentleri (tohum 1-4 = t1..t4) egitime KATILMAZ.

Kullanim (proje klasorunde):
    C:\\Python312\\python.exe araclar\\ft_veri_uret.py
    C:\\Python312\\python.exe araclar\\ft_veri_uret.py --egitim 400 --dogrulama 40
Cikti: ft_veri/egitim.jsonl, ft_veri/dogrulama.jsonl
"""
import argparse
import json
import os
import random
import sys
from collections import Counter, deque

KLASOR = os.path.dirname(os.path.abspath(__file__))
PROJE = os.path.dirname(KLASOR)
sys.path.insert(0, os.path.join(PROJE, "controllers", "hover_kontrol"))
import llm_karar  # noqa: E402  (prompt metni dronla birebir ayni olsun diye)

HUCRE = 2.0
YONLER = llm_karar.YONLER                       # dogu, kuzey, bati, guney
ADIM = {"dogu": (1, 0), "kuzey": (0, 1), "bati": (-1, 0), "guney": (0, -1)}
TERS = {"dogu": "bati", "bati": "dogu", "kuzey": "guney", "guney": "kuzey"}
TEST_TOHUMLARI = {1, 2, 3, 4}


# ---------------- Labirent (labirent_uret.py ile ayni algoritma) ----------------
def labirent_olustur(N, tohum, dongu=0.12):
    rnd = random.Random(tohum)
    dogu = [[True] * N for _ in range(N)]
    kuzey = [[True] * N for _ in range(N)]

    def kaldir(i, j, a_, b):
        if a_ == i + 1:
            dogu[i][j] = False
        elif a_ == i - 1:
            dogu[a_][j] = False
        elif b == j + 1:
            kuzey[i][j] = False
        else:
            kuzey[i][b] = False

    ziyaret = {(0, 0)}
    aktif = [(0, 0)]
    while aktif:
        idx = len(aktif) - 1 if rnd.random() < 0.5 else rnd.randrange(len(aktif))
        i, j = aktif[idx]
        komsular = [(i + di, j + dj) for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    if 0 <= i + di < N and 0 <= j + dj < N and (i + di, j + dj) not in ziyaret]
        if not komsular:
            aktif.pop(idx)
            continue
        a_, b = rnd.choice(komsular)
        kaldir(i, j, a_, b)
        ziyaret.add((a_, b))
        aktif.append((a_, b))

    ic = [("d", i, j) for i in range(N - 1) for j in range(N) if dogu[i][j]] + \
         [("k", i, j) for i in range(N) for j in range(N - 1) if kuzey[i][j]]
    rnd.shuffle(ic)
    for tur, i, j in ic[:int(len(ic) * dongu)]:
        if tur == "d":
            dogu[i][j] = False
        else:
            kuzey[i][j] = False

    c = N // 2
    secenek = [(i, j) for i in range(c - 1, c + 2) for j in range(c - 1, c + 2)
               if 0 <= i < N and 0 <= j < N and (i, j) != (0, 0)]
    hedef = rnd.choice(secenek)
    return dogu, kuzey, hedef


def acik_yonler(N, dogu, kuzey, h):
    """h=(i,j) hucresinden hangi mutlak yonler acik."""
    i, j = h
    return {
        "dogu": i + 1 < N and not dogu[i][j],
        "bati": i - 1 >= 0 and not dogu[i - 1][j],
        "kuzey": j + 1 < N and not kuzey[i][j],
        "guney": j - 1 >= 0 and not kuzey[i][j - 1],
    }


def bfs_mesafe(N, dogu, kuzey, hedef):
    """Her hucrenin hedefe gercek (duvarli) uzakligi."""
    mes = {hedef: 0}
    q = deque([hedef])
    while q:
        h = q.popleft()
        for y, a in acik_yonler(N, dogu, kuzey, h).items():
            if a:
                k = (h[0] + ADIM[y][0], h[1] + ADIM[y][1])
                if k not in mes:
                    mes[k] = mes[h] + 1
                    q.append(k)
    return mes


# ---------------- Dronun gordugu bilgiler ----------------
def xy(N, h):
    """Hucre indeksinden dunya koordinatina: (0,0) -> (-6,-6) (7x7 icin)."""
    yari = N * HUCRE / 2
    return (int(round(-yari + HUCRE * h[0] + HUCRE / 2)), int(round(-yari + HUCRE * h[1] + HUCRE / 2)))


def bos_hucre(N, dogu, kuzey, h, yon):
    """Sensorun soyledigi: (hucre_sayisi, en_az_mi). Sensor en fazla ~2 hucre gorur."""
    k = 0
    c = h
    while k < 2 and acik_yonler(N, dogu, kuzey, c)[yon]:
        c = (c[0] + ADIM[yon][0], c[1] + ADIM[yon][1])
        k += 1
    if k >= 2:
        return 2, True
    return k, False


def yon_cikmaz_mi(harita, hedef_xy, hucre, yon):
    """hover_kontrol.yon_cikmaz_mi ile ayni: bilinen haritada, bu hucreye geri
    donmeden hedefe ya da kesfedilmemis bir hucreye ulasilamiyorsa cikmaz."""
    d = llm_karar.YON_ADIM[yon]
    ilk = (hucre[0] + d[0], hucre[1] + d[1])
    gorulen = {hucre, ilk}
    kuyruk = [ilk]
    while kuyruk:
        h = kuyruk.pop()
        if h == hedef_xy or h not in harita:
            return False
        for y in harita[h]:
            dd = llm_karar.YON_ADIM[y]
            k = (h[0] + dd[0], h[1] + dd[1])
            if k not in gorulen:
                gorulen.add(k)
                kuyruk.append(k)
    return True


def ek_bilgi_metni(harita, hedef_xy, hucre, acik):
    """hover_kontrol.ek_bilgi_metni (CIKMAZ_ISARETLE=True) ile ayni metin."""
    aciklar = [y for y in YONLER if acik[y]]
    isaretli = [y for y in aciklar if yon_cikmaz_mi(harita, hedef_xy, hucre, y)]
    canli = [y for y in aciklar if y not in isaretli]
    satirlar = []
    if isaretli:
        satirlar.append("CIKMAZ UYARISI (kesin bilgi): " + ", ".join(
            f"{y.upper()} yonu {(hucre[0] + llm_karar.YON_ADIM[y][0], hucre[1] + llm_karar.YON_ADIM[y][1])}"
            " tamamen gezilmis ve hedefe cikmayan bir bolgeye gidiyor, girme"
            for y in isaretli) + ".")
        if canli:
            satirlar.append("Hedefe ya da henuz kesfedilmemis yerlere giden yon(ler): "
                            + ", ".join(f"{y.upper()} {(hucre[0] + llm_karar.YON_ADIM[y][0], hucre[1] + llm_karar.YON_ADIM[y][1])}"
                                        for y in canli)
                            + ". Bunlardan birini sec.")
    return "\n".join(satirlar), canli


def hedef_bilgisi(N, hedef_xy):
    yari = N * HUCRE / 2
    return (f"Hedef (yesil zemin) labirentin ICINDE, ({hedef_xy[0]}, {hedef_xy[1]}) hucresinde. "
            f"Labirent x ve y icin {-yari + HUCRE / 2:.0f} ile {yari - HUCRE / 2:.0f} arasinda.")


# ---------------- Gezinti + ornek toplama ----------------
def gezin(N, tohum, rnd, p_ogretmen, en_fazla=250):
    dogu, kuzey, hedef = labirent_olustur(N, tohum)
    mes = bfs_mesafe(N, dogu, kuzey, hedef)
    hedef_xy = xy(N, hedef)
    llm_karar.HEDEF_BILGISI = hedef_bilgisi(N, hedef_xy)

    h = (0, 0)
    bakis = 0                               # 0 = dogu (dron basta doguya bakiyor)
    yol = [xy(N, h)]
    ziyaret = Counter({xy(N, h): 1})
    harita = {}
    ornekler = []

    for _ in range(en_fazla):
        if h == hedef:
            break
        acik = acik_yonler(N, dogu, kuzey, h)
        hxy = xy(N, h)
        harita[hxy] = {y for y, a in acik.items() if a}

        # Kavsak degilse dron LLM'e sormaz (hover_kontrol ile ayni kural)
        yon = None
        if len(yol) > 1:
            geldigi = TERS[YONLER[bakis]]
            secenek = [y for y in YONLER if acik[y] and y != geldigi]
            if len(secenek) == 1:
                yon = secenek[0]
            elif not secenek:
                yon = geldigi
        if yon is None:
            # --- KAVSAK: LLM'e gidecek metin + ogretmenin cevabi ---
            bos = {y: bos_hucre(N, dogu, kuzey, h, y) for y in YONLER}
            metin = llm_karar.prompt_olustur(hxy, bakis, acik, dict(ziyaret), list(yol),
                                             len(yol) - 1, bos)
            ek, canli = ek_bilgi_metni(harita, hedef_xy, hxy, acik)
            if ek:
                metin += "\n" + ek
            en_iyi = min(mes[(h[0] + ADIM[y][0], h[1] + ADIM[y][1])] for y in YONLER if acik[y])
            dogrular = [y for y in YONLER if acik[y]
                        and mes[(h[0] + ADIM[y][0], h[1] + ADIM[y][1])] == en_iyi]
            etiket = rnd.choice(dogrular)
            ornekler.append({"metin": metin, "etiket": etiket, "tohum": tohum,
                             "acik": [y for y in YONLER if acik[y]]})

            # --- Gezinti icin hangi yone gidilecek ---
            if rnd.random() < p_ogretmen:
                yon = etiket
            else:
                yon = acgozlu_secim(acik, canli, hxy, hedef_xy, ziyaret, rnd)
        bakis = YONLER.index(yon)
        h = (h[0] + ADIM[yon][0], h[1] + ADIM[yon][1])
        yol.append(xy(N, h))
        ziyaret[xy(N, h)] += 1
    return ornekler


def acgozlu_secim(acik, canli, hxy, hedef_xy, ziyaret, rnd):
    """Gemini'nin tipik davranisina benzeyen hatali strateji: cikmaz uyarisina uyar,
    az gidilen ve hedef koordinatina yaklastiran yonu sever, biraz da rastgele."""
    adaylar = [y for y in YONLER if acik[y]]
    if canli:
        adaylar = [y for y in adaylar if y in canli] or adaylar

    def puan(y):
        d = llm_karar.YON_ADIM[y]
        k = (hxy[0] + d[0], hxy[1] + d[1])
        uzaklik = abs(k[0] - hedef_xy[0]) + abs(k[1] - hedef_xy[1])
        return uzaklik + 3 * ziyaret.get(k, 0) + rnd.random() * 2
    return min(adaylar, key=puan)


def cevap_metni(yon):
    return json.dumps({"yon": yon, "neden": f"Bu durumda en uygun yon {yon}."}, ensure_ascii=False)


def sohbet(ornek):
    return {"messages": [
        {"role": "system", "content": llm_karar.SISTEM_TALIMATI},
        {"role": "user", "content": ornek["metin"]},
        {"role": "assistant", "content": cevap_metni(ornek["etiket"])},
    ]}


def uret(tohumlar, rnd):
    tum = []
    for t in tohumlar:
        p = rnd.choice([0.3, 0.5, 0.7, 0.9])      # her labirentte farkli hata orani
        tum += gezin(7, t, rnd, p)
    return tum


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--egitim", type=int, default=1000, help="egitim labirenti sayisi")
    ap.add_argument("--dogrulama", type=int, default=40, help="dogrulama labirenti sayisi")
    ap.add_argument("--tohum", type=int, default=2026)
    a = ap.parse_args()

    rnd = random.Random(a.tohum)
    egitim_t = [t for t in range(100, 100 + a.egitim) if t not in TEST_TOHUMLARI]
    dogr_t = [t for t in range(10000, 10000 + a.dogrulama)]
    egitim = uret(egitim_t, rnd)
    dogr = uret(dogr_t, rnd)

    cikti = os.path.join(PROJE, "ft_veri")
    os.makedirs(cikti, exist_ok=True)
    for ad, veri in (("egitim.jsonl", egitim), ("dogrulama.jsonl", dogr)):
        with open(os.path.join(cikti, ad), "w", encoding="utf-8") as f:
            for o in veri:
                f.write(json.dumps(sohbet(o), ensure_ascii=False) + "\n")

    # Kisa ozet
    print(f"Egitim  : {len(egitim)} ornek ({len(egitim_t)} labirent)")
    print(f"Dogrulama: {len(dogr)} ornek ({len(dogr_t)} labirent)")
    print("Etiket dagilimi (egitim):", dict(Counter(o['etiket'] for o in egitim)))
    print(f"Dosyalar: {cikti}")


if __name__ == "__main__":
    main()
