"""Contornos de relevo para planetas: só LINHAS sobre a superfície (continentes, crateras, faixas, manchas).

Cada contorno é {"pts": [[lat, lon], ...] (graus), "fechada": bool, "alfa": 0..1, "w": largura, "cor": opcional}.
O renderizador desenha só o lado visível da esfera e esconde o que fica atrás de outros corpos.
Representação didática e simplificada: os contornos são aproximados, não um mapa oficial.
"""
from __future__ import annotations

import math
import random


# ── ferramentas geométricas ─────────────────────────────────────────────────
def circulo(lat0: float, lon0: float, ang: float, n: int = 18, alfa=0.8, w=1.0, cor=None) -> dict:
    """Círculo sobre a esfera: centro (lat0, lon0), raio angular `ang` graus (cratera, calota polar...)."""
    la, lo, d = math.radians(lat0), math.radians(lon0), math.radians(ang)
    pts = []
    for k in range(n):
        b = 2 * math.pi * k / n
        lat = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(b))
        lon = lo + math.atan2(math.sin(b) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(lat))
        pts.append([math.degrees(lat), (math.degrees(lon) + 540) % 360 - 180])
    return _c(pts, True, alfa, w, cor)


def anel_lat(lat: float, passo: int = 10, alfa=0.55, w=0.9, cor=None) -> dict:
    return _c([[lat, lon] for lon in range(-180, 180, passo)], True, alfa, w, cor)


def faixa(lat: float, amp: float = 1.5, k: float = 3.0, fase: float = 0.0, passo: int = 8, alfa=0.6, w=1.0,
          cor=None) -> dict:
    """Faixa ondulada em volta do planeta (nuvens, cinturões)."""
    pts = [[lat + amp * math.sin(math.radians(k * lon) + fase), lon] for lon in range(-180, 180, passo)]
    return _c(pts, True, alfa, w, cor)


def mancha(lat0: float, lon0: float, larg: float, alt: float, n: int = 20, alfa=0.85, w=1.1, cor=None) -> dict:
    """Elipse (grande mancha, mar lunar, tempestade). larg/alt em graus."""
    c = max(0.2, math.cos(math.radians(lat0)))
    pts = [[lat0 + alt * math.sin(2 * math.pi * k / n), lon0 + larg * math.cos(2 * math.pi * k / n) / c]
           for k in range(n)]
    return _c(pts, True, alfa, w, cor)


def linha(pts, fechada=False, alfa=0.85, w=1.0, cor=None) -> dict:
    return _c([list(map(float, p)) for p in pts], fechada, alfa, w, cor)


def _c(pts, fechada, alfa, w, cor) -> dict:
    d = {"pts": pts, "fechada": bool(fechada), "alfa": float(alfa), "w": float(w)}
    if cor:
        d["cor"] = cor
    return d


# ── continentes (lat, lon) — contornos simplificados ────────────────────────
_AMERICA_NORTE = [(66, -168), (70, -160), (70, -142), (69, -128), (68, -115), (68, -100), (70, -90), (66, -85),
                  (63, -90), (58, -93), (55, -83), (52, -79), (55, -77), (58, -78), (62, -78), (62, -70), (60, -65),
                  (55, -58), (52, -56), (47, -53), (45, -61), (44, -66), (41, -70), (41, -74), (37, -76), (35, -75),
                  (31, -81), (27, -80), (25, -80), (26, -82), (30, -84), (30, -88), (29, -91), (29, -95), (26, -97),
                  (22, -97), (19, -96), (18, -93), (21, -90), (21, -87), (16, -88), (15, -83), (11, -83), (9, -80),
                  (8, -79), (8, -82), (10, -86), (13, -91), (16, -95), (18, -103), (21, -105), (23, -106), (27, -110),
                  (31, -114), (32, -117), (34, -120), (38, -123), (41, -124), (46, -124), (48, -124), (49, -126),
                  (54, -130), (58, -137), (60, -146), (59, -152), (56, -160), (58, -163), (60, -166), (63, -164)]
_GROENLANDIA = [(60, -44), (63, -51), (68, -53), (72, -56), (77, -67), (81, -62), (83, -40), (81, -20), (76, -18),
                (70, -22), (66, -35)]
_AMERICA_SUL = [(12, -72), (11, -62), (8, -60), (5, -52), (0, -50), (-3, -42), (-5, -35), (-9, -35), (-13, -38),
                (-18, -39), (-23, -41), (-26, -48), (-30, -50), (-35, -55), (-38, -57), (-41, -63), (-46, -67),
                (-50, -69), (-53, -70), (-55, -68), (-54, -72), (-50, -75), (-42, -73), (-37, -73), (-30, -71),
                (-23, -70), (-18, -70), (-14, -76), (-8, -79), (-4, -81), (0, -80), (4, -77), (8, -77), (11, -75)]
_EURASIA = [(37, -9), (43, -9), (44, -2), (47, -4), (48, -5), (49, -1), (51, 2), (53, 5), (54, 8), (57, 8), (56, 12),
            (54, 12), (54, 19), (56, 21), (59, 24), (60, 30), (60, 22), (63, 21), (65, 25), (64, 21), (60, 18),
            (56, 16), (56, 13), (58, 11), (58, 6), (62, 5), (66, 12), (70, 20), (71, 28), (69, 33), (67, 41),
            (68, 44), (68, 60), (72, 70), (73, 80), (77, 104), (74, 113), (73, 128), (71, 140), (69, 160),
            (69, 170), (66, 179), (64, 177), (62, 172), (60, 165), (56, 162), (52, 156), (56, 155), (59, 153),
            (59, 143), (54, 138), (49, 141), (46, 138), (42, 131), (39, 127), (35, 129), (34, 126), (38, 125),
            (40, 122), (37, 121), (35, 119), (31, 122), (26, 120), (22, 114), (21, 110), (20, 106), (17, 107),
            (11, 109), (9, 106), (13, 100), (9, 99), (6, 102), (3, 103), (1, 104), (2, 101), (6, 100), (10, 98),
            (16, 97), (20, 93), (22, 91), (21, 87), (16, 82), (13, 80), (8, 77), (15, 74), (20, 73), (22, 70),
            (24, 68), (25, 62), (26, 56), (24, 56), (22, 59), (17, 55), (13, 45), (15, 42), (20, 39), (27, 34),
            (30, 32), (31, 34), (36, 36), (36, 30), (38, 26), (40, 26), (40, 23), (37, 23), (39, 20), (42, 18),
            (45, 13), (44, 12), (41, 16), (38, 16), (38, 15), (40, 15), (42, 11), (44, 9), (43, 6), (43, 3),
            (41, 1), (38, 0), (37, -2), (36, -6)]
_AFRICA = [(36, -6), (33, -8), (28, -12), (21, -17), (15, -17), (11, -15), (7, -12), (5, -8), (5, -2), (6, 3),
           (4, 7), (4, 9), (-1, 9), (-6, 12), (-12, 14), (-17, 12), (-23, 14), (-29, 17), (-34, 19), (-34, 26),
           (-30, 31), (-26, 33), (-20, 35), (-15, 40), (-10, 40), (-5, 39), (0, 42), (5, 48), (11, 51), (12, 44),
           (18, 38), (22, 36), (28, 33), (30, 32), (31, 30), (32, 25), (32, 20), (33, 12), (37, 10), (36, 3),
           (35, -1), (35, -3)]
_AUSTRALIA = [(-11, 142), (-14, 141), (-17, 146), (-20, 149), (-25, 153), (-32, 153), (-37, 150), (-39, 146),
              (-38, 141), (-35, 137), (-32, 134), (-32, 128), (-34, 123), (-35, 117), (-31, 115), (-22, 114),
              (-20, 119), (-15, 124), (-14, 129), (-12, 131), (-11, 136), (-14, 136), (-17, 140)]
_ILHAS = [
    [(50, -5), (51, 1), (53, 0), (55, -2), (58, -3), (58, -5), (55, -6), (53, -4), (51, -5)],            # Grã-Bretanha
    [(52, -10), (55, -8), (54, -6), (52, -6)],                                                          # Irlanda
    [(31, 131), (34, 132), (35, 136), (36, 140), (41, 142), (40, 140), (37, 137), (35, 133), (34, 130)],  # Japão
    [(-12, 49), (-16, 50), (-25, 47), (-22, 43), (-16, 44)],                                            # Madagascar
    [(5, 95), (2, 99), (-2, 104), (-5, 106), (-4, 102), (0, 98)],                                       # Sumatra
    [(7, 117), (1, 118), (-3, 116), (-4, 111), (1, 109), (5, 115)],                                     # Bornéu
    [(-6, 106), (-6, 111), (-8, 114), (-8, 108)],                                                       # Java
    [(-2, 134), (-3, 141), (-8, 148), (-9, 143), (-8, 138), (-4, 132)],                                 # Nova Guiné
    [(-35, 173), (-37, 178), (-41, 175), (-39, 174)],                                                   # N. Zelândia
    [(-41, 172), (-44, 172), (-46, 167), (-46, 170), (-43, 173)],
    [(10, -85), (10, -83), (8, -83)],                                                                   # (Costa Rica, só um traço)
    [(20, -78), (23, -82), (22, -84), (20, -77)],                                                       # Cuba
    [(66, -24), (66, -15), (64, -14), (63, -20), (64, -22)],                                            # Islândia
]


def _antartica() -> list:
    pts = []
    for lon in range(-180, 180, 12):
        pts.append([-71 - 2.2 * math.sin(math.radians(lon * 3)) - (6 if -65 < lon < -55 else 0), lon])
    return pts


def _terra() -> list:
    cs = []
    for pts in (_AMERICA_NORTE, _GROENLANDIA, _AMERICA_SUL, _EURASIA, _AFRICA, _AUSTRALIA, *_ILHAS):
        cs.append(linha(pts, True, 0.92, 1.15))
    cs.append(linha(_antartica(), True, 0.85, 1.15))
    cs.append(circulo(90, 0, 10, 14, 0.4, 0.8))            # calota ártica
    cs.append(anel_lat(0, 15, 0.16, 0.7))                  # equador (bem discreto)
    return cs


def _mercurio(rnd: random.Random) -> list:
    cs = []
    for _ in range(11):
        cs.append(circulo(rnd.uniform(-70, 70), rnd.uniform(-180, 180), rnd.uniform(4, 11), 14, 0.8, 1.0))
    cs.append(circulo(30, 150, 17, 22, 0.7, 1.2))          # bacia grande (tipo Caloris)
    cs.append(linha([[-40, -60], [-30, -40], [-18, -30], [-5, -22]], False, 0.7))
    return cs


def _venus() -> list:
    return [faixa(la, 4.5 if abs(la) < 40 else 3, 2 + (i % 3), i * 1.3, 8, 0.55, 1.0)
            for i, la in enumerate((-60, -40, -20, 0, 20, 40, 60))]


def _marte(rnd: random.Random) -> list:
    cs = [circulo(90, 0, 11, 16, 0.85, 1.1), circulo(-90, 0, 9, 16, 0.85, 1.1)]
    cs.append(circulo(18, -134, 6, 16, 0.9, 1.1))                                   # Olympus Mons
    cs.append(circulo(-42, 70, 12, 18, 0.7, 1.0))                                   # bacia Hellas
    cs.append(linha([[-8, -100], [-10, -88], [-12, -74], [-10, -60], [-8, -50]], False, 0.9, 1.3))  # Valles Marineris
    for _ in range(7):
        cs.append(circulo(rnd.uniform(-60, 60), rnd.uniform(-180, 180), rnd.uniform(3, 7), 12, 0.6, 0.9))
    return cs


def _jupiter() -> list:
    cs = [faixa(la, 1.6, 4 + (i % 3), i * 0.9, 8, 0.7, 1.0 + 0.5 * (abs(la) < 25))
          for i, la in enumerate((-55, -42, -30, -14, -4, 8, 18, 30, 44, 56))]
    cs.append(mancha(-22, 40, 15, 6.5, 24, 0.95, 1.3))                              # Grande Mancha Vermelha
    cs.append(mancha(-22, 40, 8, 3, 16, 0.7, 1.0))
    return cs


def _saturno() -> list:
    cs = [faixa(la, 1.0, 5, i * 0.7, 10, 0.6, 1.0) for i, la in enumerate((-48, -34, -20, -6, 8, 22, 36))]
    cs.append(linha([[76, k * 60] for k in range(7)], True, 0.95, 1.3))             # hexágono do polo norte
    cs.append(circulo(-90, 0, 6, 12, 0.6, 0.9))
    return cs


def _urano() -> list:
    return [anel_lat(la, 12, 0.5, 0.9) for la in (-70, -45, -20, 0, 20, 45, 70)] + [circulo(90, 0, 14, 16, 0.55)]


def _netuno() -> list:
    cs = [faixa(la, 1.4, 3 + (i % 2), i * 1.1, 10, 0.55, 1.0) for i, la in enumerate((-55, -35, -10, 15, 40))]
    cs.append(mancha(-22, 60, 14, 7, 22, 0.95, 1.3))                                # Grande Mancha Escura
    cs.append(mancha(-40, 150, 7, 3, 14, 0.7, 1.0))
    return cs


def _lua(rnd: random.Random) -> list:
    cs = [mancha(35, -15, 18, 10, 18, 0.7), mancha(28, 20, 9, 6, 14, 0.7), mancha(8, 32, 11, 7, 14, 0.7),
          mancha(17, 60, 5, 4, 12, 0.7), mancha(15, -55, 18, 22, 20, 0.6)]
    for _ in range(12):
        cs.append(circulo(rnd.uniform(-75, 75), rnd.uniform(-180, 180), rnd.uniform(3, 9), 12, 0.8, 1.0))
    cs.append(circulo(-43, -11, 5, 12, 0.95, 1.2))                                  # Tycho
    return cs


def _sol(rnd: random.Random) -> list:
    esc = "#8a5400"
    cs = []
    for _ in range(7):
        cs.append(circulo(rnd.uniform(-35, 35), rnd.uniform(-180, 180), rnd.uniform(3, 6), 12, 0.85, 1.2, esc))
    for la in (-50, -25, 0, 25, 50):
        cs.append(faixa(la, 2.5, 6, la * 0.1, 8, 0.35, 0.9, esc))
    return cs


def contornos_planeta(nome: str, seed: int = 7) -> list:
    """Contornos prontos de um corpo do Sistema Solar (lista vazia se não houver)."""
    rnd = random.Random(f"{seed}-{nome}")
    n = nome.lower().replace("ú", "u").replace("ê", "e").replace("â", "a").replace("ê", "e")
    tab = {"terra": _terra, "mercurio": lambda: _mercurio(rnd), "venus": _venus, "marte": lambda: _marte(rnd),
           "jupiter": _jupiter, "saturno": _saturno, "urano": _urano, "netuno": _netuno,
           "lua": lambda: _lua(rnd), "sol": lambda: _sol(rnd)}
    fn = tab.get(n)
    return fn() if fn else []
