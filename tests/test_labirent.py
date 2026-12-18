"""
Otomatik testler (Webots ve GPU gerekmez):  python -m pytest -q
"""
import os
import random
import sys
from collections import Counter

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "araclar"))
sys.path.insert(0, os.path.join(KOK, "controllers", "hover_kontrol"))

import ft_veri_uret as V1          # noqa: E402
import ft_veri_uret_v2 as V2       # noqa: E402
import karar_mantigi as K          # noqa: E402
import labirent_sim as S           # noqa: E402
import llm_karar                   # noqa: E402


def ogretmen(d):
    return V2.ogretmen(d["acik"], d["canli"], d["hxy"], d["hedef_xy"], d["ziyaret"], d["bakis"])


# ---------- Labirent ve simulasyon ----------
def test_test_labirentlerinin_en_kisa_yolu():
    """t1-t4'un hedefleri ve en kisa yollari Webots dunyalariyla ayni."""
    beklenen = {1: 6, 2: 8, 3: 6, 4: 6}
    for tohum, uzunluk in beklenen.items():
        dogu, kuzey, hedef = V1.labirent_olustur(7, tohum)
        assert V1.bfs_mesafe(7, dogu, kuzey, hedef)[(0, 0)] == uzunluk


def test_simulasyon_webots_sag_el_sonuclarini_veriyor():
    """Sanal dron, Webots'ta olculen sag el adimlarini (44, 22, 14, 50) birebir verir."""
    assert [S.kos(t, S.sag_el)["adim"] for t in (1, 2, 3, 4)] == [44, 22, 14, 50]


def test_ogretmen_yeni_labirentlerde_hep_cikiyor():
    sonuc = [S.kos(t, ogretmen)["adim"] for t in range(30000, 30030)]
    assert all(a is not None for a in sonuc)


# ---------- Cikmaz isaretleme ----------
def _rastgele_harita(rnd):
    harita = {}
    for _ in range(25):
        h = (rnd.randrange(-3, 4) * 2, rnd.randrange(-3, 4) * 2)
        harita[h] = {y for y in K.YONLER if rnd.random() < 0.5}
    return harita


def test_cikmaz_kontrolu_dron_ve_veri_ureticide_ayni():
    """Dronun kullandigi karar_mantigi ile egitim verisini ureten kod ayni sonucu verir."""
    rnd = random.Random(0)
    for _ in range(200):
        harita = _rastgele_harita(rnd)
        hucre = rnd.choice(list(harita))
        for y in harita[hucre]:
            assert (K.yon_cikmaz_mi(harita, (0, 0), hucre, y)
                    == V1.yon_cikmaz_mi(harita, (0, 0), hucre, y))


def test_kapali_cep_cikmaz_sayilir():
    # (0,0) -> dogu (2,0) -> sadece geri donus var: cikmaz
    harita = {(0, 0): {"dogu", "kuzey"}, (2, 0): {"bati"}}
    assert K.yon_cikmaz_mi(harita, (6, 6), (0, 0), "dogu") is True
    assert K.yon_cikmaz_mi(harita, (6, 6), (0, 0), "kuzey") is False   # kesfedilmemis


# ---------- Guvenlik katmani ----------
ACIK = {"dogu": True, "kuzey": True, "bati": False, "guney": False}


def test_koruma_iyi_karara_dokunmaz():
    assert K.salinim_korumasi("dogu", ACIK, ["dogu", "kuzey"], (0, 0), {}) == ("dogu", False)


def test_koruma_cikmaz_ve_duvari_engeller():
    assert K.salinim_korumasi("dogu", ACIK, ["kuzey"], (0, 0), {}) == ("kuzey", True)
    assert K.salinim_korumasi("bati", ACIK, ["dogu", "kuzey"], (0, 0), {}) == ("dogu", True)
    assert K.salinim_korumasi(None, ACIK, ["dogu", "kuzey"], (0, 0), {}) == ("dogu", True)


def test_koruma_salinimi_keser():
    ziyaret = {(2, 0): 2, (0, 2): 0}
    assert K.salinim_korumasi("dogu", ACIK, ["dogu", "kuzey"], (0, 0), ziyaret) == ("kuzey", True)


# ---------- Egitim verisi (v2) ----------
def test_v2_verisinde_sizinti_yok():
    rnd = random.Random(1)
    egitim = V2.tekillestir(V2.uret(range(100, 130), rnd))
    dogr = V2.tekillestir(V2.uret(range(10000, 10010), rnd),
                          yasak=frozenset(o["metin"] for o in egitim))
    metinler = Counter(o["metin"] for o in egitim)
    assert max(metinler.values()) == 1                        # egitimde tekrar yok
    assert not any(o["metin"] in metinler for o in dogr)      # dogrulamada egitim metni yok


def test_v2_etiketi_istemdeki_bilgiden_hesaplanabilir():
    """Ogretmen yalniz acik yonleri, cikmaz uyarisini, ziyaret sayisini ve hedef koordinatini
    kullanir; secilen yon her zaman acik bir yondur."""
    rnd = random.Random(2)
    for o in V2.gezin(7, 123, rnd, 0.3):
        assert f"- {o['etiket']}: ACIK" in o["metin"]


def test_cevap_formati_dronun_cozucusuyle_okunuyor():
    cevap = V2.cevap_metni("kuzey")
    assert llm_karar.cevabi_coz(cevap)[0] == "kuzey"
