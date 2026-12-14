"""
llm_test.py - Webots'a girmeden once Gemini baglantisini test eder.

Calistirmak icin cmd'de:
    cd C:\\webots\\llm_labirent_dron\\controllers\\hover_kontrol
    C:\\Python312\\python.exe llm_test.py
"""
import llm_karar

print("1) API anahtari okunuyor...")
llm_karar._anahtar_oku()
print("   Tamam.")

print("2) Model seciliyor...")
print("   Secilen model:", llm_karar.model_sec())
print("   Yedek modeller:", ", ".join(llm_karar._ADAYLAR[1:6]))

print("3) Ornek bir labirent sorusu soruluyor...")
acik = {"dogu": True, "kuzey": True, "bati": False, "guney": True}
ziyaret = {(-4, -4): 1, (-4, -2): 1, (-2, -2): 1, (0, -2): 2, (0, 0): 1}
yol = [(-4, -4), (-4, -2), (-2, -2), (0, -2), (0, 0), (0, -2)]
print("-" * 50)
print(llm_karar.prompt_olustur((0, -2), 3, acik, ziyaret, yol, 5))
print("-" * 50)
yon, neden = llm_karar.llm_karari((0, -2), 3, acik, ziyaret, yol, 5)
if yon is None:
    print("\n   HATA:", neden)
    print("\nTest BASARISIZ. Bu ekranin goruntusunu gonder.")
else:
    print("   Kullanilan model:", llm_karar.MODEL)
    print("   LLM'in karari  :", yon)
    print("   Nedeni         :", neden)
    print("\nHer sey calisiyor! Simdi hover_kontrol.py icinde MOD = \"llm\" yapabilirsin.")
