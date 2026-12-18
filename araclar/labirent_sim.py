"""
labirent_sim.py - Webots olmadan labirent kosusu (kapali dongu degerlendirme).

Dron, hover_kontrol.py ile ayni kurallarla hucre hucre ilerler:
  - Koridorda (tek secenek) kendisi devam eder, cikmaza girince geri doner.
  - Kavsakta karar fonksiyonuna sorar (LLM, ogretmen ya da sag el kurali).
Webots'taki sag el kosulari (t1-t4: 44, 22, 14, 50 adim) bu simulasyonla birebir tutuyor.
"""
from collections import Counter

import ft_veri_uret as V1
from ft_veri_uret import llm_karar, YONLER, ADIM, TERS
from karar_mantigi import komsu, salinim_korumasi  # noqa: F401  (dronla ayni guvenlik katmani)


def sag_el(durum):
    b = durum["bakis"]
    for i in ((b - 1) % 4, b, (b + 1) % 4, (b + 2) % 4):
        if durum["acik"][YONLER[i]]:
            return YONLER[i]


def kos(tohum, karar, N=7, en_fazla=200):
    """karar(durum) -> yon. durum: metin, acik, canli, hxy, hedef_xy, ziyaret, bakis.
    Donus: {"adim": int ya da None (basarisiz), "soru": kavsak sayisi, "yol": [...]}"""
    dogu, kuzey, hedef = V1.labirent_olustur(N, tohum)
    hedef_xy = V1.xy(N, hedef)
    llm_karar.HEDEF_BILGISI = V1.hedef_bilgisi(N, hedef_xy)
    h, bakis = (0, 0), 0
    yol = [V1.xy(N, h)]
    ziyaret = Counter({V1.xy(N, h): 1})
    harita, soru = {}, 0
    for adim in range(en_fazla):
        if h == hedef:
            return {"adim": adim, "soru": soru, "yol": yol}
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
            soru += 1
            bos = {y: V1.bos_hucre(N, dogu, kuzey, h, y) for y in YONLER}
            metin = llm_karar.prompt_olustur(hxy, bakis, acik, dict(ziyaret), list(yol),
                                             len(yol) - 1, bos)
            ek, canli = V1.ek_bilgi_metni(harita, hedef_xy, hxy, acik)
            if ek:
                metin += "\n" + ek
            yon = karar({"metin": metin, "acik": acik, "canli": canli, "hxy": hxy,
                         "hedef_xy": hedef_xy, "ziyaret": ziyaret, "bakis": bakis})
            if yon not in YONLER or not acik[yon]:
                yon = sag_el({"acik": acik, "bakis": bakis})   # dronun kendi yedegi
        bakis = YONLER.index(yon)
        h = (h[0] + ADIM[yon][0], h[1] + ADIM[yon][1])
        yol.append(V1.xy(N, h))
        ziyaret[V1.xy(N, h)] += 1
    return {"adim": None, "soru": soru, "yol": yol}
