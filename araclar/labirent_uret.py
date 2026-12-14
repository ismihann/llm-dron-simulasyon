"""
labirent_uret.py - Webots icin rastgele labirent dunyasi uretir.

Kullanim (cmd'de, proje klasorunde):
    C:\\Python312\\python.exe araclar\\labirent_uret.py
    C:\\Python312\\python.exe araclar\\labirent_uret.py --boyut 7 --tohum 3 --dongu 0.15 --cikis orta

Parametreler:
    --boyut  : labirentin bir kenarindaki hucre sayisi (varsayilan 7)
    --tohum  : rastgelelik tohumu. Ayni tohum = ayni labirent (varsayilan 1)
    --dongu  : ic duvarlarin ne kadarinin kaldirilacagi, 0 = dongu yok (varsayilan 0.12)
    --cikis  : "orta" (hedef icerde bir hucre) veya "kenar" (dis duvarda aciklik)

Cikti: worlds/labirent_<boyut>x<boyut>_t<tohum>.wbt
"""
import argparse
import json
import os
import random

HUCRE = 2.0
YUKSEKLIK = 1.6
KALINLIK = 0.1

ap = argparse.ArgumentParser()
ap.add_argument("--boyut", type=int, default=7)
ap.add_argument("--tohum", type=int, default=1)
ap.add_argument("--dongu", type=float, default=0.12)
ap.add_argument("--cikis", choices=["orta", "kenar"], default="orta")
a = ap.parse_args()

N = a.boyut
rnd = random.Random(a.tohum)
YARI = N * HUCRE / 2

# dogu[i][j]: (i,j) ile (i+1,j) arasinda duvar var mi; kuzey[i][j]: (i,j) ile (i,j+1)
dogu = [[True] * N for _ in range(N)]
kuzey = [[True] * N for _ in range(N)]


def duvar_kaldir(i, j, a_, b):
    if a_ == i + 1: dogu[i][j] = False
    elif a_ == i - 1: dogu[a_][j] = False
    elif b == j + 1: kuzey[i][j] = False
    else: kuzey[i][b] = False


# "Growing tree": %50 en yeni hucre (uzun koridor), %50 rastgele hucre (cok dal = cok cikmaz)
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
    duvar_kaldir(i, j, a_, b)
    ziyaret.add((a_, b))
    aktif.append((a_, b))

# Donguler: kalan ic duvarlarin bir kismini kaldir
ic_duvarlar = [("d", i, j) for i in range(N - 1) for j in range(N) if dogu[i][j]] + \
              [("k", i, j) for i in range(N) for j in range(N - 1) if kuzey[i][j]]
rnd.shuffle(ic_duvarlar)
for tur, i, j in ic_duvarlar[:int(len(ic_duvarlar) * a.dongu)]:
    if tur == "d": dogu[i][j] = False
    else: kuzey[i][j] = False


def merkez(i):
    return -YARI + HUCRE * i + HUCRE / 2


# Cikis
if a.cikis == "orta":
    c = N // 2
    secenekler = [(i, j) for i in range(c - 1, c + 2) for j in range(c - 1, c + 2)
                  if 0 <= i < N and 0 <= j < N and (i, j) != (0, 0)]
    ci, cj = rnd.choice(secenekler)
    cikis = (merkez(ci), merkez(cj))
    hedef_metni = f"Hedef (yesil zemin) labirentin ICINDE, ({cikis[0]:.0f}, {cikis[1]:.0f}) hucresinde."
else:
    cj = rnd.randrange(N // 2, N)
    dogu[N - 1][cj] = False                       # dogu dis duvarinda aciklik
    cikis = (YARI + HUCRE / 2, merkez(cj))
    hedef_metni = f"Cikis labirentin DOGU kenarinda, ({cikis[0]:.0f}, {cikis[1]:.0f}) hucresinde."

# Duvarlar
duvarlar = []
for j in range(N):
    duvarlar.append((-YARI, merkez(j), KALINLIK, HUCRE + KALINLIK))
    for i in range(N):
        if dogu[i][j]:
            duvarlar.append((-YARI + HUCRE * (i + 1), merkez(j), KALINLIK, HUCRE + KALINLIK))
for i in range(N):
    duvarlar.append((merkez(i), -YARI, HUCRE + KALINLIK, KALINLIK))
    for j in range(N):
        if kuzey[i][j]:
            duvarlar.append((merkez(i), -YARI + HUCRE * (j + 1), HUCRE + KALINLIK, KALINLIK))

bilgi = {"boyut": N, "hucre": HUCRE, "cikis": [round(cikis[0], 2), round(cikis[1], 2)],
         "hedef": hedef_metni, "tohum": a.tohum}
custom = json.dumps(bilgi).replace('"', '\\"')

R = "https://raw.githubusercontent.com/cyberbotics/webots/R2025a/projects"
out = [f'''#VRML_SIM R2025a utf8

EXTERNPROTO "{R}/objects/backgrounds/protos/TexturedBackground.proto"
EXTERNPROTO "{R}/objects/backgrounds/protos/TexturedBackgroundLight.proto"
EXTERNPROTO "{R}/objects/floors/protos/RectangleArena.proto"
EXTERNPROTO "{R}/robots/dji/mavic/protos/Mavic2Pro.proto"

WorldInfo {{
  info [ "LLM labirent dronu - {N}x{N}, tohum {a.tohum}, cikis {a.cikis}" ]
  title "LLM Labirent {N}x{N} t{a.tohum}"
  basicTimeStep 8
  defaultDamping Damping {{
    linear 0.5
    angular 0.5
  }}
}}
Viewpoint {{
  orientation 0 1 0 1.1
  position {-N * 1.2:.1f} 0 {N * 2.6:.1f}
}}
TexturedBackground {{
}}
TexturedBackgroundLight {{
}}
RectangleArena {{
  floorSize {N * HUCRE + 6:.0f} {N * HUCRE + 6:.0f}
  floorTileSize 2 2
  wallHeight 0.05
}}
DEF CIKIS Solid {{
  translation {cikis[0]:.2f} {cikis[1]:.2f} 0.005
  children [
    Shape {{
      appearance PBRAppearance {{ baseColor 0 0.8 0 roughness 1 metalness 0 }}
      geometry Box {{ size 1.8 1.8 0.01 }}
    }}
  ]
  name "cikis"
}}
''']
for k, (x, y, sx, sy) in enumerate(duvarlar):
    out.append(f'''Solid {{
  translation {x:.2f} {y:.2f} {YUKSEKLIK / 2:.2f}
  children [
    Shape {{
      appearance PBRAppearance {{ baseColor 0.75 0.7 0.6 roughness 1 metalness 0 }}
      geometry Box {{ size {sx:.2f} {sy:.2f} {YUKSEKLIK:.2f} }}
    }}
  ]
  name "duvar{k}"
  boundingObject Box {{ size {sx:.2f} {sy:.2f} {YUKSEKLIK:.2f} }}
}}
''')


def sensor(ad, rot, tr):
    return f'''    DistanceSensor {{
      translation {tr}
      rotation 0 0 1 {rot}
      name "{ad}"
      lookupTable [
        0 0 0
        4 4 0
      ]
    }}
'''


out.append(f'''DEF DRON Mavic2Pro {{
  translation {merkez(0):.2f} {merkez(0):.2f} 0.1
  controller "hover_kontrol"
  customData "{custom}"
  bodySlot [
    Camera {{
      translation 0.12 0 0.04
      rotation 0 1 0 0.12
      name "genis kamera"
      fieldOfView 2.8
      width 512
      height 256
      projection "spherical"
    }}
{sensor("on mesafe", 0, "0.2 0 0")}{sensor("sol mesafe", 1.5708, "0 0.2 0")}{sensor("sag mesafe", -1.5708, "0 -0.2 0")}{sensor("arka mesafe", 3.1416, "-0.2 0 0")}  ]
}}
''')

klasor = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "worlds")
ad = f"labirent_{N}x{N}_t{a.tohum}.wbt"
with open(os.path.join(klasor, ad), "w", encoding="utf-8") as f:
    f.write("".join(out))

# En kisa yol (BFS) - rapordaki karsilastirma icin referans
def gecilir(i, j, a_, b):
    if a_ == i + 1: return not dogu[i][j]
    if a_ == i - 1: return not dogu[a_][j]
    if b == j + 1: return not kuzey[i][j]
    return not kuzey[i][b]


hedef_h = (round((cikis[0] + YARI - HUCRE / 2) / HUCRE), round((cikis[1] + YARI - HUCRE / 2) / HUCRE))
mesafe = {(0, 0): 0}
kuyruk = [(0, 0)]
while kuyruk:
    i, j = kuyruk.pop(0)
    for a_, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
        if (a_, b) in mesafe:
            continue
        ic = 0 <= a_ < N and 0 <= b < N
        if (ic or (a_, b) == hedef_h) and 0 <= i < N and 0 <= j < N and gecilir(i, j, a_, b):
            mesafe[(a_, b)] = mesafe[(i, j)] + 1
            if ic:
                kuyruk.append((a_, b))

# Ekrana kucuk bir harita ciz (S = baslangic, E = cikis)
print(f"Olusturuldu: worlds/{ad}")
print(f"Boyut {N}x{N}, tohum {a.tohum}, dongu {a.dongu}, cikis {a.cikis} {tuple(bilgi['cikis'])}")
ci_ = round((cikis[0] + YARI - HUCRE / 2) / HUCRE)
cj_ = round((cikis[1] + YARI - HUCRE / 2) / HUCRE)
for j in reversed(range(N)):
    print("+" + "".join("---+" if kuzey[i][j] or j == N - 1 else "   +" for i in range(N)))
    satir = "|"
    for i in range(N):
        isaret = " S " if (i, j) == (0, 0) else (" E " if (i, j) == (ci_, cj_) else "   ")
        satir += isaret + ("|" if dogu[i][j] else " ")
    print(satir + (" E" if (N, j) == (ci_, cj_) else ""))
print("+" + "---+" * N)
print(f"En kisa yol: {mesafe.get(hedef_h, '?')} hucre adimi")
