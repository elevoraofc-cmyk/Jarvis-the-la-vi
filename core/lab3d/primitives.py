"""Geradores de malha. Cada um devolve (V (n,3), F (m,4) int, dupla_face).
Faces são sempre quadriláteros; triângulos repetem o último vértice."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

MAX_FACES_PER_OBJ = 12000


def _tri(a, b, c):
    return [a, b, c, c]


def box(w=1.0, h=1.0, d=1.0, **_):
    x, y, z = w / 2, h / 2, d / 2
    V = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z],
                  [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]], float)
    F = np.array([[0, 3, 2, 1], [4, 5, 6, 7], [0, 4, 7, 3], [1, 2, 6, 5], [3, 7, 6, 2], [0, 1, 5, 4]])
    return V, F, False


def sphere(raio=1.0, seg=14, **_):
    lon = max(6, int(seg))
    lat = max(4, lon // 2)
    V = [[0, raio, 0]]
    for i in range(1, lat):
        th = math.pi * i / lat
        for j in range(lon):
            ph = 2 * math.pi * j / lon
            V.append([raio * math.sin(th) * math.cos(ph), raio * math.cos(th), raio * math.sin(th) * math.sin(ph)])
    V.append([0, -raio, 0])
    F = []
    for j in range(lon):
        F.append(_tri(0, 1 + (j + 1) % lon, 1 + j))
    for i in range(lat - 2):
        for j in range(lon):
            a = 1 + i * lon + j
            b = 1 + i * lon + (j + 1) % lon
            F.append([a, b, b + lon, a + lon])
    last = len(V) - 1
    base = 1 + (lat - 2) * lon
    for j in range(lon):
        F.append(_tri(last, base + j, base + (j + 1) % lon))
    return np.array(V, float), np.array(F), False


def cylinder(raio=0.5, altura=1.0, seg=16, tampas=True, raio_topo=None, **_):
    n = max(5, int(seg))
    rt = raio if raio_topo is None else raio_topo
    h = altura / 2
    V, F = [], []
    for j in range(n):
        a = 2 * math.pi * j / n
        V.append([raio * math.cos(a), -h, raio * math.sin(a)])
    for j in range(n):
        a = 2 * math.pi * j / n
        V.append([rt * math.cos(a), h, rt * math.sin(a)])
    for j in range(n):
        k = (j + 1) % n
        F.append([j, n + j, n + k, k])
    if tampas:
        V.append([0, -h, 0])
        V.append([0, h, 0])
        cb, ct = 2 * n, 2 * n + 1
        for j in range(n):
            k = (j + 1) % n
            F.append(_tri(cb, j, k))
            if rt > 1e-9:
                F.append(_tri(ct, n + k, n + j))
    return np.array(V, float), np.array(F), False


def cone(raio=0.5, altura=1.0, seg=16, **_):
    return cylinder(raio=raio, altura=altura, seg=seg, raio_topo=0.0, tampas=True)


def torus(raio=1.0, tubo=0.25, seg=20, seg2=8, **_):
    n, m = max(8, int(seg)), max(4, int(seg2))
    V, F = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(m):
            b = 2 * math.pi * j / m
            r = raio + tubo * math.cos(b)
            V.append([r * math.cos(a), tubo * math.sin(b), r * math.sin(a)])
    for i in range(n):
        for j in range(m):
            a = i * m + j
            b = ((i + 1) % n) * m + j
            c = ((i + 1) % n) * m + (j + 1) % m
            d = i * m + (j + 1) % m
            F.append([a, d, c, b])
    return np.array(V, float), np.array(F), False


def plane(w=1.0, d=1.0, **_):
    x, z = w / 2, d / 2
    V = np.array([[-x, 0, -z], [x, 0, -z], [x, 0, z], [-x, 0, z]], float)
    return V, np.array([[0, 1, 2, 3]]), True


def disc(raio=1.0, seg=24, **_):
    n = max(6, int(seg))
    V = [[0, 0, 0]] + [[raio * math.cos(2 * math.pi * j / n), 0, raio * math.sin(2 * math.pi * j / n)] for j in range(n)]
    F = [_tri(0, 1 + j, 1 + (j + 1) % n) for j in range(n)]
    return np.array(V, float), np.array(F), True


def pyramid(w=1.0, d=1.0, h=1.0, **_):
    x, z = w / 2, d / 2
    V = np.array([[-x, 0, -z], [x, 0, -z], [x, 0, z], [-x, 0, z], [0, h, 0]], float)
    F = np.array([[0, 1, 2, 3], _tri(0, 4, 1), _tri(1, 4, 2), _tri(2, 4, 3), _tri(3, 4, 0)])
    return V, F, False



def capsule(raio=0.5, altura=1.5, seg=32, rings=8, **_):
    """Malha suave de cápsula vertical; altura total inclui as duas semiesferas."""
    n = max(12, int(seg)); r = max(2, int(rings)); radius = float(raio)
    straight = max(0.0, float(altura) - 2 * radius)
    half = straight / 2
    profile = []
    # hemisfério inferior, trecho cilíndrico e hemisfério superior
    for i in range(r + 1):
        a = -math.pi / 2 + (math.pi / 2) * i / r
        profile.append((radius * math.cos(a), -half + radius * math.sin(a)))
    if straight > 1e-8:
        profile.append((radius, half))
    for i in range(1, r + 1):
        a = (math.pi / 2) * i / r
        profile.append((radius * math.cos(a), half + radius * math.sin(a)))
    V, F = [], []
    for rr, y in profile:
        for j in range(n):
            a = 2 * math.pi * j / n
            V.append([rr * math.cos(a), y, rr * math.sin(a)])
    for i in range(len(profile) - 1):
        for j in range(n):
            a = i * n + j; b = i * n + (j + 1) % n
            F.append([a, b, b + n, a + n])
    return np.asarray(V, float), np.asarray(F, int), False


def superellipsoid(raio=1.0, expoente=0.7, seg=32, **_):
    """Superelipsoide suave, útil para formas orgânicas e carenagens."""
    n = max(12, int(seg)); lat = max(8, n // 2); e = max(0.18, min(2.5, float(expoente)))
    spow = lambda x, p: math.copysign(abs(x) ** p, x)
    V = [[0.0, raio, 0.0]]
    for i in range(1, lat):
        th = -math.pi / 2 + math.pi * i / lat
        ct, st = spow(math.cos(th), e), spow(math.sin(th), e)
        for j in range(n):
            ph = 2 * math.pi * j / n
            V.append([raio * ct * spow(math.cos(ph), e), raio * st, raio * ct * spow(math.sin(ph), e)])
    V.append([0.0, -raio, 0.0])
    F = []
    for j in range(n): F.append(_tri(0, 1 + j, 1 + (j + 1) % n))
    for i in range(lat - 2):
        for j in range(n):
            a = 1 + i*n + j; b = 1 + i*n + (j+1)%n
            F.append([a, b, b+n, a+n])
    last = len(V)-1; base = 1 + (lat-2)*n
    for j in range(n): F.append(_tri(last, base+(j+1)%n, base+j))
    return np.asarray(V, float), np.asarray(F, int), False


def lathe(perfil=None, seg=40, **_):
    """Gira um perfil [[raio,y], ...] em torno do eixo Y para criar superfícies de revolução."""
    prof = [(max(0.0, float(a)), float(b)) for a, b in (perfil or [])]
    if len(prof) < 2:
        raise ValueError("lathe exige perfil com pelo menos dois pontos [raio,y]")
    n = max(12, int(seg)); V, F = [], []
    for rr, y in prof:
        for j in range(n):
            a = 2 * math.pi * j / n
            V.append([rr * math.cos(a), y, rr * math.sin(a)])
    for i in range(len(prof)-1):
        for j in range(n):
            a=i*n+j; b=i*n+(j+1)%n
            F.append([a,b,b+n,a+n])
    return np.asarray(V,float), np.asarray(F,int), False


def _ear_clip(poly):
    idx = list(range(len(poly)))
    area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in idx)
    if area < 0:
        idx.reverse()
    tris = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= 0 and cross(b, c, p) >= 0 and cross(c, a, p) >= 0

    guard = 0
    while len(idx) > 3 and guard < 5000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if cross(a, b, c) <= 0:
                continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def prism(poligono=None, altura=1.0, **_):
    """Extrusão de um polígono [[x,z],...] (côncavo ok) do y=0 até y=altura."""
    poly = [list(map(float, p[:2])) for p in (poligono or [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])]
    n = len(poly)
    V = [[p[0], 0, p[1]] for p in poly] + [[p[0], altura, p[1]] for p in poly]
    F = [[j, n + j, n + (j + 1) % n, (j + 1) % n] for j in range(n)]
    for a, b, c in _ear_clip(poly):
        F.append(_tri(n + a, n + c, n + b))
        F.append(_tri(a, b, c))
    return np.array(V, float), np.array(F), False


def custom(vertices=None, faces=None, **_):
    V = np.array(vertices or [], float).reshape(-1, 3)
    F = []
    for f in faces or []:
        f = [int(i) for i in f]
        if len(f) == 3:
            F.append(_tri(*f))
        elif len(f) == 4:
            F.append(f)
        elif len(f) > 4:
            for k in range(1, len(f) - 1):
                F.append(_tri(f[0], f[k], f[k + 1]))
    if len(V) == 0 or not F:
        raise ValueError("malha sem vértices/faces")
    F = np.array(F)
    if F.max() >= len(V) or F.min() < 0:
        raise ValueError("índice de face fora dos vértices")
    return V, F, True



def loft(secoes=None, seg=32, **_):
    """Superfície orgânica por seções elípticas sucessivas."""
    sections = list(secoes or [])
    if len(sections) < 2: raise ValueError("loft exige pelo menos duas seções")
    n=max(8,int(seg)); V=[]; F=[]
    for sec in sections:
        c=np.asarray(sec.get("centro",[0,0,0]),dtype=float)
        rx=max(.005,float(sec.get("rx",.25))); rz=max(.005,float(sec.get("rz",rx)))
        a=math.radians(float(sec.get("giro",0))); ca,sa=math.cos(a),math.sin(a)
        for j in range(n):
            t=2*math.pi*j/n; x,z=rx*math.cos(t),rz*math.sin(t)
            V.append([c[0]+x*ca-z*sa,c[1],c[2]+x*sa+z*ca])
    for i in range(len(sections)-1):
        for j in range(n):
            a=i*n+j; b=i*n+(j+1)%n; F.append([a,b,b+n,a+n])
    for ring,rev in ((0,True),(len(sections)-1,False)):
        ci=len(V); V.append(np.mean(np.asarray(V[ring*n:(ring+1)*n]),axis=0).tolist())
        for j in range(n):
            a=ring*n+j; b=ring*n+(j+1)%n; F.append(_tri(ci,b if rev else a,a if rev else b))
    return np.asarray(V,float),np.asarray(F,int),False

def sweep(caminho=None, raio=.1, raios=None, seg=12, **_):
    """Tubo suave ao longo de um caminho 3D, com raio constante ou variável."""
    pts=np.asarray(caminho or [],dtype=float)
    if len(pts)<2 or pts.shape[1]!=3: raise ValueError("sweep exige caminho com pelo menos dois pontos 3D")
    n=max(6,int(seg)); rr=np.asarray(raios if raios is not None else [raio]*len(pts),dtype=float).reshape(-1)
    if len(rr)==1: rr=np.repeat(rr,len(pts))
    if len(rr)!=len(pts): raise ValueError("sweep: raios deve ter um valor por ponto")
    V=[]; F=[]
    for i,pt in enumerate(pts):
        tangent=pts[min(i+1,len(pts)-1)]-pts[max(i-1,0)]; tangent/=max(1e-9,float(np.linalg.norm(tangent)))
        ref=np.array([0.,1.,0.]) if abs(float(tangent[1]))<.9 else np.array([1.,0.,0.])
        u=np.cross(tangent,ref); u/=max(1e-9,float(np.linalg.norm(u))); v=np.cross(tangent,u); v/=max(1e-9,float(np.linalg.norm(v)))
        r=max(.003,float(rr[i]))
        for j in range(n):
            a=2*math.pi*j/n; V.append((pt+r*(math.cos(a)*u+math.sin(a)*v)).tolist())
    for i in range(len(pts)-1):
        for j in range(n):
            a=i*n+j; b=i*n+(j+1)%n; F.append([a,b,b+n,a+n])
    return np.asarray(V,float),np.asarray(F,int),False

def load_obj(caminho: str, tamanho: float = 2.0, **_):
    """Importa um .obj (v/f). Normaliza para caber em 'tamanho' unidades."""
    p = Path(caminho).expanduser()
    if not p.exists():
        raise ValueError(f"arquivo não encontrado: {p}")
    V, F = [], []
    for line in p.read_text(errors="ignore").splitlines():
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            ids = [int(t.split("/")[0]) for t in line.split()[1:]]
            ids = [i - 1 if i > 0 else len(V) + i for i in ids]
            for k in range(1, len(ids) - 1):
                F.append(_tri(ids[0], ids[k], ids[k + 1]))
    V = np.array(V, float)
    if len(V) == 0 or not F:
        raise ValueError("OBJ vazio")
    V -= (V.max(0) + V.min(0)) / 2
    V *= tamanho / max(1e-9, float(np.abs(V).max() * 2))
    return V, np.array(F[:60000]), True


BUILDERS = {
    "caixa": box, "esfera": sphere, "cilindro": cylinder, "cone": cone, "torus": torus,
    "plano": plane, "disco": disc, "piramide": pyramid, "prisma": prism, "malha": custom, "obj": load_obj,
    "capsula": capsule, "superelipsoide": superellipsoid, "lathe": lathe, "loft": loft, "sweep": sweep,
}
ALIASES = {"cubo": "caixa", "box": "caixa", "sphere": "esfera", "cylinder": "cilindro", "anel": "torus",
           "toro": "torus", "capsule": "capsula", "ellipsoid": "superelipsoide", "superellipsoid": "superelipsoide", "revolucao": "lathe", "varredura": "sweep", "tubo_curvo": "sweep", "superelipsoide": "superelipsoide", "pyramid": "piramide", "pirâmide": "piramide", "plane": "plano", "chao": "plano",
           "chão": "plano", "circulo": "disco", "círculo": "disco", "poligono": "prisma", "polígono": "prisma"}


def build(forma: dict, seg_mult: float = 1.0):
    tipo = str(forma.get("tipo", "caixa")).lower()
    tipo = ALIASES.get(tipo, tipo)
    if tipo not in BUILDERS:
        raise ValueError(f"forma desconhecida: {tipo}")
    kw = {k: v for k, v in forma.items() if k != "tipo"}
    if "tamanho" in kw and tipo in ("caixa", "piramide", "plano"):
        t = kw.pop("tamanho")
        t = t if isinstance(t, (list, tuple)) else [t] * 3
        kw.setdefault("w", t[0]); kw.setdefault("h", t[1] if len(t) > 1 else t[0]); kw.setdefault("d", t[2] if len(t) > 2 else t[0])
        if tipo == "plano":
            kw["d"] = t[2] if len(t) > 2 else t[1] if len(t) > 1 else t[0]
    if "seg" in kw:
        # Respeita a resolução escolhida pelo autor da cena; o modelo pode pedir
        # malhas densas explicitamente sem penalizar geradores leves já existentes.
        kw["seg"] = max(5, int(float(kw["seg"]) * seg_mult))
    elif tipo in ("esfera", "cilindro", "cone", "disco", "capsula", "superelipsoide", "lathe", "torus", "loft", "sweep"):
        kw["seg"] = max(12, int({"esfera": 32, "cilindro": 32, "cone": 32, "disco": 32, "capsula": 32,
                                "superelipsoide": 32, "lathe": 40, "torus": 32, "loft": 32, "sweep": 12}[tipo] * seg_mult))
    V, F, dbl = BUILDERS[tipo](**{k: (float(v) if isinstance(v, (int, float, str)) and k in
                                       ("w", "h", "d", "raio", "altura", "tubo", "raio_topo") else v)
                                  for k, v in kw.items()})
    if len(F) > MAX_FACES_PER_OBJ:
        raise ValueError(f"objeto com faces demais ({len(F)})")
    return V.astype(float), np.asarray(F, int), dbl
