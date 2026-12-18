"""
karar_mantigi.py - Webots'a bagli olmayan karar yardimcilari (test edilebilir saf fonksiyonlar).

hover_kontrol.py bu fonksiyonlari kullanir; araclar/labirent_sim.py ve tests/ de ayni
mantigi dogrular. Koordinatlar dunya koordinati (hucre merkezi), bir hucre = 2 m.

  - komsu:             bir hucrenin verilen yondeki komsusu
  - yon_cikmaz_mi:     bilinen haritada o yon cikmaz mi (hedefe/kesfedilmemis yere cikmiyor mu)
  - canli_yonler:      acik ve cikmaz olmayan yonler
  - salinim_korumasi:  LLM kararini denetleyen guvenlik katmani (v2)
"""

YONLER = ["dogu", "kuzey", "bati", "guney"]
YON_ADIM = {"dogu": (2, 0), "kuzey": (0, 2), "bati": (-2, 0), "guney": (0, -2)}


def komsu(hucre, yon):
    d = YON_ADIM[yon]
    return (hucre[0] + d[0], hucre[1] + d[1])


def yon_cikmaz_mi(harita, hedef, hucre, yon):
    """harita: {hucre: {acik yonler}} (dronun simdiye kadar gordugu hucreler).
    Bu hucreden 'yon' tarafina gidilince, bu hucreye geri donmeden hedefe ya da
    kesfedilmemis bir hucreye ulasilamiyorsa o yon cikmazdir (True)."""
    ilk = komsu(hucre, yon)
    gorulen = {hucre, ilk}
    kuyruk = [ilk]
    while kuyruk:
        h = kuyruk.pop()
        if h == hedef or h not in harita:
            return False
        for y in harita[h]:
            k = komsu(h, y)
            if k not in gorulen:
                gorulen.add(k)
                kuyruk.append(k)
    return True


def canli_yonler(harita, hedef, hucre, acik):
    """Acik olup cikmaz olarak isaretlenmeyen yonler (YONLER sirasiyla)."""
    return [y for y in YONLER if acik[y] and not yon_cikmaz_mi(harita, hedef, hucre, y)]


def salinim_korumasi(yon, acik, canli, hucre, ziyaret):
    """Guvenlik katmani: LLM'in kararini kontrol eder, gerekirse degistirir.

    Aday yonler = canli yonler (hic yoksa tum acik yonler).
    LLM'in sectigi yon
      - gecersizse (duvar / cevap okunamadi) ya da cikmaz olarak isaretliyse, veya
      - o yondeki komsuya en az 2 kez gidilmis ve daha az gidilmis bir aday varsa
    en az gidilmis adaya cevrilir. Amac, v1'de t3'te gorulen gidip gelmeyi (salinim) kesmek.
    Donus: (yon, korumanin_devreye_girip_girmedigi)
    """
    aciklar = [y for y in YONLER if acik[y]]
    adaylar = [y for y in aciklar if y in canli] or aciklar
    say = lambda y: ziyaret.get(komsu(hucre, y), 0)  # noqa: E731
    en_az = min(adaylar, key=lambda y: (say(y), YONLER.index(y)))
    if yon not in adaylar:
        return en_az, True
    if say(yon) >= 2 and say(yon) > say(en_az):
        return en_az, True
    return yon, False
