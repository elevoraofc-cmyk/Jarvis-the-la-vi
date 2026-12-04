"""Cenas prontas (procedurais) + construtor livre a partir de JSON.

Os geradores prontos cobrem temas comuns com boa qualidade. QUALQUER outro tema é
montado a partir de uma especificação JSON ("cena"), escrita pelo próprio modelo do
JARVIS depois de pesquisar o assunto — veja SPEC_HELP.
"""
from __future__ import annotations

import math
import random

import numpy as np

from .detalhes import contornos_planeta
from .math3d import euler_for_direction
from .scene import Obj, Scene, norm, parse_color

SPEC_HELP = """cena = {"nome": str, "aproximada": true|false, "nota": "o que é estimado", "grade": true,
 "camera": {"dist": 30, "pitch": 30, "yaw": 30, "alvo": [0,0,0]},
 "objetos": [{"nome": str, "forma": {...}, "pos": [x,y,z], "rot": [rx,ry,rz graus], "escala": [1,1,1],
   "cor": "#00d4ff" ou nome, "estilo": "holo|solido|wire", "opacidade": 0..1, "emissivo": 0..1,
   "textura": "xadrez|listras|gradiente|ruido", "grupo": "nome da unidade movível",
   "montagem": "conjunto maior", "fixo": true (chão/terreno: não selecionável),
   "anim": {"tipo": "gira|orbita|oscila|pulsa|caminho", ...}}]}
formas: caixa{w,h,d} esfera{raio,seg} cilindro{raio,altura,raio_topo,seg} cone{raio,altura,seg} torus{raio,tubo,seg,seg2}
 capsula{raio,altura,seg,rings} superelipsoide{raio,expoente,seg} lathe{perfil:[[raio,y],...],seg} loft{secoes:[{centro:[x,y,z],rx,rz,giro}],seg} sweep{caminho:[[x,y,z],...],raio,raios,seg} para volumes orgânicos, ossos, carenagens e tubos curvos
 plano{w,d} disco{raio,seg} piramide{w,d,h} prisma{poligono:[[x,z],..],altura} linha{pontos:[[x,y,z],..]}
 texto{texto} particulas{n,area,vel,vida,raio,anel} malha{vertices,faces} para geometria personalizada detalhada; obj{caminho local ou URL HTTPS direta para OBJ/ZIP com OBJ}
Y é para cima; objetos de caixa/esfera/cilindro ficam centrados em pos; prisma/pirâmide/cone-base começam em y=0.
REGRA UNIVERSAL DE FIDELIDADE (vale para QUALQUER tema, não apenas exemplos):
1) Identifique a classe do assunto e seus traços que o tornam reconhecível: silhueta, proporções relativas, partes obrigatórias, vazios/aberturas, articulações, seção transversal, padrão de repetição e detalhes distintivos.
2) Pesquise referências visuais/técnicas confiáveis em mais de uma vista (frente, lado e perspectiva; para objetos complexos, também traseira/detalhes). Registre dimensões reais quando existirem. Não invente medidas específicas; marque estimativas.
3) Se existir modelo 3D público adequado e compatível, priorize-o após verificar origem/licença/formato. Caso contrário, reconstrua proceduralmente; não transforme a falta de arquivo em recusa.
4) Modele primeiro a silhueta e os volumes primários; depois superfícies/peças secundárias; por último detalhes pequenos. Use malhas customizadas, loft, sweep e lathe para geometrias características. Primitivas simples ficam restritas a peças realmente simples, juntas e detalhes.
5) Escolha a técnica pelo domínio: veículos (carroceria contínua, cabine, rodas, vidros, eixos); arquitetura (volumes, fachadas, vãos, telhado, níveis e escala humana); organismos (simetria/assimetria, segmentos e anatomia); máquinas (carcaças, eixos, engrenagens, suportes e movimento); objetos cotidianos (contorno, espessura, encaixes, botões/aberturas); fenômenos científicos (estrutura e relações físicas relevantes). Esses são guias, não uma lista fechada.
6) Preserve escala coerente entre componentes, contatos/encaixes sem grandes lacunas, espessura plausível e simetria apenas quando o objeto real for simétrico. Agrupe conjuntos móveis e nomeie as peças.
7) Antes de abrir, faça uma revisão: a silhueta em vista frontal e lateral é reconhecível? As proporções estão corretas? Faltam partes essenciais? Há peças atravessando outras, flutuando ou desconectadas? A câmera mostra o conjunto inteiro? Corrija antes de entregar.
8) Não confunda quantidade com qualidade: cada peça deve representar uma parte real. Para assunto complexo, prefira dezenas de componentes significativos e várias malhas bem construídas, em vez de centenas de formas decorativas.
9) Toda cena mantém o padrão monocromático branco em wireframe e HUD escuro do JARVIS; a geometria, não a cor, deve carregar a identidade visual.
Y é para cima. Para geometrias personalizadas use malha{vertices,faces}; loft para volumes por seções; sweep para tubos/curvas; lathe para peças de revolução. OBJ externo é permitido quando compatível. Não declare fidelidade exata quando a cena for aproximada."""


def _o(sc: Scene, nome, forma, pos=(0, 0, 0), cor="#00d4ff", estilo="holo", op=0.45, rot=(0, 0, 0),
       escala=(1, 1, 1), grupo=None, montagem="", anim=None, emis=0.0, tex=None, fixo=False, props=None) -> str:
    p = dict(props or {})
    if fixo:
        p["fixo"] = True
    return sc.add(Obj(nome, forma, pos, rot, escala,
                      {"cor": cor, "estilo": estilo, "opacidade": op, "emissivo": emis, "textura": tex},
                      p, grupo, montagem, anim))


def _circle(r, n=72, y=0.0, c=(0, 0, 0)):
    return [[c[0] + r * math.cos(2 * math.pi * i / n), y, c[2] + r * math.sin(2 * math.pi * i / n)]
            for i in range(n + 1)]


def _finish(sc: Scene, dist, pitch=32, yaw=28, alvo=(0, 0, 0)) -> Scene:
    sc.camera_hint = {"dist": dist, "pitch": pitch, "yaw": yaw, "target": list(alvo)}
    sc.commit_initial()
    return sc


# ── Sistema Solar ───────────────────────────────────────────────────────────
def solar_system(p: dict) -> Scene:
    rnd = random.Random(int(p.get("seed", 7)))
    sc = Scene("Sistema Solar")
    sc.nota = "Representação didática: distâncias, tamanhos e períodos estão FORA DE ESCALA para caber na tela."
    _o(sc, "Sol", {"tipo": "esfera", "raio": 2.3, "seg": 22, "contornos": contornos_planeta("Sol", p.get("seed", 7))},
       (0, 0, 0), "#a9c4d2", "wire", 0.95, emis=0.15, anim={"tipo": "pulsa", "amp": 0.02, "periodo": 5})
    dados = [  # nome, raio, distância, ano terrestre, cor técnica única, giro
        ("Mercúrio", .32, 4.2, .24, "#a9c4d2", 6), ("Vênus", .52, 5.9, .62, "#a9c4d2", -4),
        ("Terra", .5, 7.7, 1.0, "#a9c4d2", 28), ("Marte", .46, 9.5, 1.88, "#a9c4d2", 26),
        ("Júpiter", 1.25, 13.2, 11.86, "#a9c4d2", 50), ("Saturno", 1.05, 17.6, 29.5, "#a9c4d2", 44),
        ("Urano", .78, 21.2, 84.0, "#a9c4d2", -22), ("Netuno", .76, 24.6, 165.0, "#a9c4d2", 30)]
    ids = {}
    for nome, r, d, ano, cor, giro in dados:
        per = 10.0 * ano ** 0.6
        fase = rnd.uniform(0, 360)
        ob = {"tipo": "orbita", "centro": [0, 0, 0], "raio": d, "periodo": per, "fase": fase}
        pos = (d * math.cos(math.radians(fase)), 0, d * math.sin(math.radians(fase)))
        sc.add(Obj(f"Órbita de {nome}", {"tipo": "linha", "pontos": _circle(d), "largura": 1.0}, (0, 0, 0), (0, 0, 0),
                   (1, 1, 1), {"cor": "#668a9c", "opacidade": 0.28}, {"fixo": True}))
        forma = {"tipo": "esfera", "raio": r, "seg": 20, "contornos": contornos_planeta(nome, p.get("seed", 7))}
        ids[nome] = _o(sc, nome, forma, pos, cor, "wire", .95,
                       anim=dict(ob, giro=giro), props={"descricao": f"{nome} (período ~{ano:g} anos terrestres)"})
        if nome == "Saturno":
            _o(sc, "Anéis de Saturno", {"tipo": "torus", "raio": 1.75, "tubo": 0.06, "seg": 28, "seg2": 5}, pos,
               "#a9c4d2", "wire", .85, rot=(18, 0, 0), escala=(1, 0.35, 1), grupo="Saturno", anim=dict(ob))
    fase = rnd.uniform(0, 360)
    _o(sc, "Lua", {"tipo": "esfera", "raio": .14, "seg": 12, "contornos": contornos_planeta("Lua", p.get("seed", 7))},
       (0, 0, 0), "#a9c4d2", "wire", .95,
       anim={"tipo": "orbita", "centro": ids["Terra"], "raio": 0.95, "periodo": 2.6, "fase": fase, "inclinacao": 12,
             "giro": 8})
    _o(sc, "Cinturão de asteroides", {"tipo": "particulas", "n": 420, "anel": [10.6, 11.9], "area": [1, .3, 1],
                                      "raio": .035, "estatica": True}, (0, 0, 0), "#8da6b3", op=0.45, grupo="Cinturão",
       props={"fixo": True})
    return _finish(sc, 34, 40, 20)


# ── Cidade ──────────────────────────────────────────────────────────────────
def _tree(sc, x, z, nome, h=1.4, cor="#2fbf71"):
    _o(sc, f"{nome} (tronco)", {"tipo": "cilindro", "raio": .09, "altura": h * .5, "seg": 6}, (x, h * .25, z), "#8b5a2b",
       "solido", .9, grupo=nome)
    _o(sc, f"{nome} (copa)", {"tipo": "cone", "raio": h * .38, "altura": h * .9, "seg": 7}, (x, h * .5, z), cor, "holo",
       .55, grupo=nome)


def city(p: dict) -> Scene:
    rnd = random.Random(int(p.get("seed", 3)))
    n = max(3, min(int(p.get("tamanho", 6)), 9))
    sc = Scene("Cidade")
    sc.nota = "Cidade genérica gerada proceduralmente (não é o mapa de uma cidade real)."
    pitch_ = 9.0
    ext = n * pitch_
    _o(sc, "Solo", {"tipo": "plano", "w": ext + 6, "d": ext + 6}, (0, -0.02, 0), "#0b2230", "holo", .5, fixo=True)
    k = 0
    for i in range(n):
        for j in range(n):
            cx, cz = (i - (n - 1) / 2) * pitch_, (j - (n - 1) / 2) * pitch_
            d0 = math.hypot(i - (n - 1) / 2, j - (n - 1) / 2)
            if rnd.random() < 0.14:
                _o(sc, f"Praça {k}", {"tipo": "disco", "raio": 3.2}, (cx, 0.02, cz), "#2fbf71", "holo", .35, fixo=True)
                for t in range(4):
                    _tree(sc, cx + rnd.uniform(-2, 2), cz + rnd.uniform(-2, 2), f"Árvore {k}.{t}")
                k += 1
                continue
            for bx in (-1.9, 1.9):
                for bz in (-1.9, 1.9):
                    if rnd.random() < 0.28:
                        continue
                    h = max(1.2, rnd.lognormvariate(1.35, .55) * (1.5 - d0 / (n * 1.1)))
                    w, d = rnd.uniform(1.9, 3.1), rnd.uniform(1.9, 3.1)
                    cor = rnd.choice(["#1e90ff", "#00d4ff", "#4aa8ff", "#5ad0e6", "#7aa2ff"])
                    nm = f"Prédio {k}"
                    _o(sc, nm, {"tipo": "caixa", "w": w, "h": h, "d": d}, (cx + bx, h / 2, cz + bz), cor, "holo", .38,
                       tex="listras" if h > 5 else None, grupo=nm, props={"altura": round(h, 1)})
                    k += 1
    lim = ext / 2 - pitch_ / 2
    for c in range(14):
        a = [[-lim, .12, (rnd.randrange(n) - (n - 1) / 2) * pitch_ + 4.5], [lim, .12, 0]]
        z = (rnd.randrange(n) - (n - 1) / 2) * pitch_ + 4.5
        horiz = rnd.random() < .5
        pts = [[-lim - 2, .15, z], [lim + 2, .15, z]] if horiz else [[z, .15, -lim - 2], [z, .15, lim + 2]]
        if rnd.random() < .5:
            pts.reverse()
        _o(sc, f"Veículo {c + 1}", {"tipo": "caixa", "w": .5, "h": .28, "d": .26}, pts[0],
           rnd.choice(["#ffd84d", "#ff7ac8", "#39d98a", "#f2fbff"]), "solido", .9,
           anim={"tipo": "caminho", "pontos": pts + [pts[0]], "vel": rnd.uniform(1.2, 2.6), "fase": rnd.uniform(0, 10)})
    return _finish(sc, ext * 1.15, 40, 30)


# ── Floresta tropical ───────────────────────────────────────────────────────
def forest(p: dict) -> Scene:
    rnd = random.Random(int(p.get("seed", 11)))
    n = max(8, min(int(p.get("densidade", 55)), 160))
    sc = Scene("Floresta Tropical")
    sc.nota = "Floresta tropical estilizada gerada proceduralmente; espécies e proporções são ilustrativas."
    R = 16.0
    _o(sc, "Solo da floresta", {"tipo": "disco", "raio": R + 2, "seg": 40}, (0, 0, 0), "#12361f", "holo", .6, fixo=True)
    _o(sc, "Rio", {"tipo": "plano", "w": 3.2, "d": 2 * R + 2}, (-4.0, 0.03, 0), "#1e90ff", "holo", .35, fixo=True,
       rot=(0, 8, 0))
    _o(sc, "Água do rio", {"tipo": "particulas", "n": 90, "area": [2.6, .02, 2 * R], "vel": [0, 0, 1.4], "dispersao": .1,
                           "vida": 14, "raio": .06}, (-4.0, .06, 0), "#bfe9ff", op=.4, props={"fixo": True},
       rot=(0, 8, 0))
    placed = []
    for t in range(n):
        for _ in range(12):
            x, z = rnd.uniform(-R, R), rnd.uniform(-R, R)
            if math.hypot(x, z) < R and abs(x + 4.0) > 2.6 and all(math.hypot(x - a, z - b) > 1.6 for a, b in placed):
                break
        placed.append((x, z))
        nome = f"Árvore {t + 1}"
        tipo = rnd.choice(["palmeira", "copada", "copada", "emergente"])
        if tipo == "palmeira":
            h = rnd.uniform(3.2, 5.2)
            _o(sc, f"{nome} (tronco)", {"tipo": "cilindro", "raio": .13, "altura": h, "raio_topo": .08, "seg": 7},
               (x, h / 2, z), "#8b5a2b", "solido", .9, grupo=nome, props={"especie": "palmeira"})
            for k in range(6):
                a = k * 60 + rnd.uniform(-10, 10)
                _o(sc, f"{nome} (folha {k + 1})", {"tipo": "cone", "raio": .22, "altura": 1.7, "seg": 5},
                   (x + .75 * math.cos(math.radians(a)), h, z + .75 * math.sin(math.radians(a))), "#39d98a", "holo",
                   .6, rot=(0, -a, 70), escala=(1, 1, .45), grupo=nome)
        else:
            h = rnd.uniform(2.4, 4.0) * (1.8 if tipo == "emergente" else 1.0)
            _o(sc, f"{nome} (tronco)", {"tipo": "cilindro", "raio": .16, "altura": h, "raio_topo": .1, "seg": 7},
               (x, h / 2, z), "#7a4e24", "solido", .9, grupo=nome, props={"especie": tipo})
            cr = rnd.uniform(1.0, 1.6) * (1.4 if tipo == "emergente" else 1.0)
            _o(sc, f"{nome} (copa)", {"tipo": "esfera", "raio": cr, "seg": 9}, (x, h + cr * .45, z),
               rnd.choice(["#2fbf71", "#1fa563", "#39d98a"]), "holo", .5, escala=(1, .72, 1), grupo=nome, tex="ruido")
    for k in range(int(n * .9)):
        x, z = rnd.uniform(-R, R), rnd.uniform(-R, R)
        if math.hypot(x, z) < R:
            _o(sc, f"Arbusto {k + 1}", {"tipo": "esfera", "raio": rnd.uniform(.2, .45), "seg": 6}, (x, .2, z),
               "#27a85f", "holo", .5, fixo=True)
    _o(sc, "Neblina úmida", {"tipo": "particulas", "n": 160, "area": [2 * R, 1.2, 2 * R], "vel": [0, .08, 0],
                             "vida": 8, "raio": .09}, (0, 1.2, 0), "#d9fff0", op=.15, props={"fixo": True})
    if p.get("chuva"):
        _o(sc, "Chuva", {"tipo": "particulas", "n": 450, "area": [2 * R, .2, 2 * R], "vel": [0, -9, 0], "vida": 1.2,
                         "raio": .03, "dispersao": .2}, (0, 9, 0), "#9fd8ff", op=.5, props={"fixo": True})
    for b in range(4):
        r = rnd.uniform(5, 11)
        _o(sc, f"Ave {b + 1}", {"tipo": "cone", "raio": .12, "altura": .4, "seg": 5}, (r, 7, 0), "#ffd84d", "solido", .9,
           rot=(90, 0, 0), anim={"tipo": "caminho", "pontos": _circle(r, 16, 7 + b * .4) , "vel": rnd.uniform(1.5, 2.4)})
    return _finish(sc, 40, 38, 30)


# ── Moléculas e DNA ─────────────────────────────────────────────────────────
_CPK = {"H": ("#f2fbff", .26), "C": ("#8a9aa8", .42), "N": ("#3a6df0", .40), "O": ("#ff4d4d", .40),
        "S": ("#ffd84d", .5), "Cl": ("#39d98a", .5), "P": ("#ff9f43", .5)}
_NOMES = {"H": "Hidrogênio", "C": "Carbono", "N": "Nitrogênio", "O": "Oxigênio", "S": "Enxofre", "Cl": "Cloro", "P": "Fósforo"}


def _mol_library():
    s = math.sin
    c = math.cos
    a = math.radians
    tet = 1.09 / math.sqrt(3)
    al = math.asin(math.sqrt((1 + 0.2874) / 1.5))
    r = 1.01
    ben = []
    for i in range(6):
        t = a(60 * i)
        ben += [("C", [1.39 * c(t), 0, 1.39 * s(t)]), ("H", [2.48 * c(t), 0, 2.48 * s(t)])]
    return {
        "agua": ("Água (H₂O)", [("O", [0, 0, 0]), ("H", [.96 * s(a(52.25)), -.96 * c(a(52.25)), 0]),
                                ("H", [-.96 * s(a(52.25)), -.96 * c(a(52.25)), 0])], [(0, 1, 1), (0, 2, 1)]),
        "co2": ("Dióxido de carbono (CO₂)", [("O", [-1.16, 0, 0]), ("C", [0, 0, 0]), ("O", [1.16, 0, 0])],
                [(0, 1, 2), (1, 2, 2)]),
        "metano": ("Metano (CH₄)", [("C", [0, 0, 0])] + [("H", [x * tet, y * tet, z * tet]) for x, y, z in
                                                          ((1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1))],
                   [(0, i, 1) for i in range(1, 5)]),
        "amonia": ("Amônia (NH₃)", [("N", [0, 0, 0])] + [("H", [r * s(al) * c(a(120 * k)), -r * c(al), r * s(al) * s(a(120 * k))])
                                                          for k in range(3)], [(0, i, 1) for i in range(1, 4)]),
        "ozonio": ("Ozônio (O₃)", [("O", [0, 0, 0]), ("O", [1.28 * s(a(58.4)), -1.28 * c(a(58.4)), 0]),
                                   ("O", [-1.28 * s(a(58.4)), -1.28 * c(a(58.4)), 0])], [(0, 1, 1), (0, 2, 1)]),
        "oxigenio": ("Oxigênio (O₂)", [("O", [-.6, 0, 0]), ("O", [.6, 0, 0])], [(0, 1, 2)]),
        "nitrogenio": ("Nitrogênio (N₂)", [("N", [-.55, 0, 0]), ("N", [.55, 0, 0])], [(0, 1, 3)]),
        "etileno": ("Etileno (C₂H₄)", [("C", [-.67, 0, 0]), ("C", [.67, 0, 0])] +
                    [("H", [sx * 1.23, sy * .92, 0]) for sx in (-1, 1) for sy in (-1, 1)],
                    [(0, 1, 2), (0, 2, 1), (0, 3, 1), (1, 4, 1), (1, 5, 1)]),
        "benzeno": ("Benzeno (C₆H₆)", ben, [(2 * i, (2 * ((i + 1) % 6)), 2 if i % 2 == 0 else 1) for i in range(6)] +
                    [(2 * i, 2 * i + 1, 1) for i in range(6)]),
    }


_MOL_ALIAS = {"h2o": "agua", "water": "agua", "agua": "agua", "co2": "co2", "dioxido de carbono": "co2",
              "gas carbonico": "co2", "ch4": "metano", "metano": "metano", "nh3": "amonia", "amonia": "amonia",
              "o3": "ozonio", "ozonio": "ozonio", "o2": "oxigenio", "oxigenio": "oxigenio", "n2": "nitrogenio",
              "nitrogenio": "nitrogenio", "c2h4": "etileno", "etileno": "etileno", "c6h6": "benzeno",
              "benzeno": "benzeno"}


def molecule(p: dict) -> Scene:
    lib = _mol_library()
    atoms, bonds, nome, exato = None, None, None, True
    if p.get("atomos"):
        atoms = [(a.get("el", "C"), a.get("pos", [0, 0, 0])) if isinstance(a, dict) else (a[0], a[1]) for a in p["atomos"]]
        bonds = [tuple(b) if len(b) == 3 else (b[0], b[1], 1) for b in p.get("ligacoes", [])]
        nome, exato = p.get("nome") or "Molécula personalizada", bool(p.get("exata", False))
    else:
        key = _MOL_ALIAS.get(norm(p.get("molecula", p.get("nome", "agua"))))
        if key is None:
            raise ValueError("Molécula não está na biblioteca. Envie 'atomos' ([{el,pos}]) e 'ligacoes' ([[i,j,ordem]]) "
                             "com as coordenadas, ou use a ação 'criar' com 'cena'.")
        nome, atoms, bonds = lib[key]
    sc = Scene(nome)
    sc.aproximada = not exato
    sc.nota = ("Modelo bola-e-vareta com geometria molecular de referência; raios dos átomos são estilizados."
               if exato else "Coordenadas fornecidas manualmente; geometria aproximada.")
    S = 1.9
    pts = [np.array(a[1], float) * S for a in atoms]
    cen = sum(pts) / len(pts)
    ids = []
    for (el, _), pt in zip(atoms, pts):
        cor, rr = _CPK.get(el, ("#c0c8d0", .45))
        ids.append(_o(sc, f"{_NOMES.get(el, el)} ({el})", {"tipo": "esfera", "raio": rr * 1.3, "seg": 14}, pt - cen, cor,
                      "solido", .92, grupo=nome, montagem=nome, tex=None))
    for i, j, ordem in bonds:
        a, b = pts[i] - cen, pts[j] - cen
        d = b - a
        L = float(np.linalg.norm(d))
        rx, ry, rz = euler_for_direction(d)
        perp = np.cross(d, [0, 0, 1.0])
        perp = perp / np.linalg.norm(perp) * 0.16 if np.linalg.norm(perp) > 1e-6 else np.array([0, 0.16, 0])
        offs = {1: [0], 2: [-.5, .5], 3: [-1, 0, 1]}.get(int(ordem), [0])
        for k, o in enumerate(offs):
            _o(sc, f"Ligação {i + 1}-{j + 1}" + (f"/{k + 1}" if len(offs) > 1 else ""),
               {"tipo": "cilindro", "raio": .07, "altura": L * .82, "seg": 6, "tampas": False}, (a + b) / 2 + perp * o,
               "#cfe9f5", "holo", .7, rot=(rx, ry, rz), grupo=nome, montagem=nome)
    sc.grade = False
    return _finish(sc, 9.5, 18, 25)


def dna(p: dict) -> Scene:
    """Dupla hélice com duas espinhas dorsais contínuas e degraus de bases."""
    pares = max(12, min(int(p.get("pares", 28)), 64))
    sc = Scene("DNA — dupla hélice detalhada")
    sc.nota = ("Modelo didático da dupla hélice: duas cadeias helicoidais contínuas ligadas por pares de bases. "
               "Geometria e dimensões são ilustrativas.")
    turns_per_pair = 2 * math.pi / 10.5
    step = 0.34
    radius = 1.12
    y0 = -(pares - 1) * step / 2

    def tube_mesh(points, tube_radius=0.075, sides=10):
        pts = np.asarray(points, dtype=float)
        verts, faces = [], []
        for i, pt in enumerate(pts):
            tangent = pts[min(i + 1, len(pts) - 1)] - pts[max(0, i - 1)]
            tangent /= max(1e-9, float(np.linalg.norm(tangent)))
            ref = np.array([0.0, 0.0, 1.0])
            if abs(float(np.dot(tangent, ref))) > 0.92:
                ref = np.array([1.0, 0.0, 0.0])
            normal = np.cross(tangent, ref)
            normal /= max(1e-9, float(np.linalg.norm(normal)))
            binormal = np.cross(tangent, normal)
            for j in range(sides):
                a = 2 * math.pi * j / sides
                q = pt + tube_radius * (math.cos(a) * normal + math.sin(a) * binormal)
                verts.append(q.tolist())
        for i in range(len(pts) - 1):
            for j in range(sides):
                a = i * sides + j
                b = i * sides + (j + 1) % sides
                faces.append([a, b, b + sides, a + sides])
        return {"tipo": "malha", "vertices": verts, "faces": faces}

    rail_a, rail_b = [], []
    sample_count = max(120, pares * 5)
    for i in range(sample_count):
        t = i / (sample_count - 1) * (pares - 1)
        ang = t * turns_per_pair
        y = y0 + t * step
        rail_a.append([radius * math.cos(ang), y, radius * math.sin(ang)])
        rail_b.append([-radius * math.cos(ang), y, -radius * math.sin(ang)])

    _o(sc, "Cadeia helicoidal A", tube_mesh(rail_a, .105, 8), (0, 0, 0), "#ffffff", "wire", .98,
       grupo="DNA", montagem="Dupla hélice")
    _o(sc, "Cadeia helicoidal B", tube_mesh(rail_b, .105, 8), (0, 0, 0), "#ffffff", "wire", .98,
       grupo="DNA", montagem="Dupla hélice")

    for i in range(pares):
        ang = i * turns_per_pair
        y = y0 + i * step
        a = np.array([radius * math.cos(ang), y, radius * math.sin(ang)], float)
        b = np.array([-radius * math.cos(ang), y, -radius * math.sin(ang)], float)
        # Degrau transversal limpo: linha contínua evita que as barras se
        # transformem num emaranhado de arestas quando vistas em perspectiva.
        _o(sc, f"Par de bases nitrogenadas {i + 1}",
           {"tipo": "linha", "pontos": [a.tolist(), b.tolist()], "largura": 2.4},
           (0, 0, 0), "#ffffff", "wire", .98,
           grupo=f"Par de bases {i + 1}", montagem="Dupla hélice")

    sc.grade = False
    return _finish(sc, max(10.5, pares * .48), 14, 25, (0, 0, 0))


# ── Motor de combustão ──────────────────────────────────────────────────────
def engine(p: dict) -> Scene:
    nc = max(1, min(int(p.get("cilindros", 4)), 6))
    sc = Scene(f"Motor de combustão — {nc} cilindro(s) em linha")
    sc.nota = "Modelo didático do mecanismo pistão–biela–manivela (ciclo de 4 tempos); dimensões ilustrativas."
    fases = {1: [0], 2: [0, 180], 3: [0, 240, 120], 4: [0, 180, 180, 0], 5: [0, 144, 288, 72, 216],
             6: [0, 240, 120, 120, 240, 0]}[nc]
    r, L, vel = .6, 2.0, 120.0
    zs = [(i - (nc - 1) / 2) * 1.7 for i in range(nc)]
    M = "Motor"
    _o(sc, "Bloco do motor", {"tipo": "caixa", "w": 2.1, "h": 2.6, "d": nc * 1.7 + .5}, (0, 2.0, 0), "#2a6f97", "holo", .12,
       grupo=M, montagem=M)
    _o(sc, "Cabeçote", {"tipo": "caixa", "w": 2.1, "h": .55, "d": nc * 1.7 + .5}, (0, 3.55, 0), "#3a86b8", "holo", .3,
       grupo=M, montagem=M)
    _o(sc, "Cárter", {"tipo": "caixa", "w": 2.3, "h": .7, "d": nc * 1.7 + .6}, (0, -.95, 0), "#24516b", "holo", .22,
       grupo=M, montagem=M)
    _o(sc, "Virabrequim (eixo)", {"tipo": "cilindro", "raio": .13, "altura": nc * 1.7 + .6, "seg": 10}, (0, 0, 0), "#c0c8d0",
       "solido", .9, rot=(90, 0, 0), grupo=M, montagem=M)
    _o(sc, "Volante", {"tipo": "torus", "raio": .9, "tubo": .14, "seg": 24, "seg2": 6}, (0, 0, nc * .85 + .55), "#9aa7b0",
       "holo", .6, rot=(90, 0, 0), grupo=M, montagem=M)
    for i, z in enumerate(zs):
        th = fases[i]
        base = [0, 0, z]
        _o(sc, f"Cilindro {i + 1} (camisa)", {"tipo": "cilindro", "raio": .66, "altura": 2.5, "seg": 14, "tampas": False},
           (0, 2.1, z), "#00d4ff", "holo", .18, grupo=f"Cilindro {i + 1}", montagem=M)
        mk = lambda parte: {"tipo": "manivela", "parte": parte, "theta0": th, "vel": vel, "r": r, "L": L, "base": base}
        _o(sc, f"Pistão {i + 1}", {"tipo": "cilindro", "raio": .6, "altura": .55, "seg": 14}, (0, 2.5, z), "#ff9f43", "solido",
           .9, grupo=f"Pistão {i + 1}", montagem=M, anim=mk("pistao"))
        _o(sc, f"Biela {i + 1}", {"tipo": "caixa", "w": .16, "h": L, "d": .2}, (0, 1, z), "#d9e6ee", "solido", .9,
           grupo=f"Biela {i + 1}", montagem=M, anim=mk("biela"))
        _o(sc, f"Manivela {i + 1}", {"tipo": "caixa", "w": .2, "h": r, "d": .22}, (0, .3, z), "#ff4d4d", "solido", .9,
           grupo=f"Manivela {i + 1}", montagem=M, anim=mk("manivela"))
        _o(sc, f"Pino da manivela {i + 1}", {"tipo": "esfera", "raio": .15, "seg": 8}, (0, .6, z), "#ffd84d", "solido", .9,
           grupo=f"Manivela {i + 1}", montagem=M, anim=mk("pino"))
        for k, (nm, ph, dx) in enumerate((("admissão", 0, -.35), ("escape", 180, .35))):
            _o(sc, f"Válvula de {nm} {i + 1}", {"tipo": "cilindro", "raio": .07, "altura": .55, "seg": 6}, (dx, 3.45, z),
               "#39d98a" if k == 0 else "#ff7ac8", "solido", .9, grupo=f"Válvula {nm} {i + 1}", montagem=M,
               anim={"tipo": "oscila", "eixo": "y", "amp": .1, "periodo": 720.0 / vel, "fase": ph + th})
        _o(sc, f"Combustão {i + 1}", {"tipo": "esfera", "raio": .4, "seg": 8}, (0, 3.15, z), "#ff9f43", "holo", .5, emis=.8,
           grupo=f"Combustão {i + 1}", montagem=M,
           anim={"tipo": "pulsa", "amp": .35, "periodo": 720.0 / vel, "fase": 270 - th * 0.5})
    sc.grade = False
    return _finish(sc, 13, 16, 62, (0, 1.6, 0))


# ── Prédio genérico ─────────────────────────────────────────────────────────
def building(p: dict) -> Scene:
    nome = p.get("nome", "Edifício")
    andares = max(1, min(int(p.get("andares", 12)), 120))
    w, d = float(p.get("largura", 24)), float(p.get("profundidade", 24))
    ha = float(p.get("altura_andar", 3.6))
    forma = norm(p.get("forma", "torre"))
    sc = Scene(nome)
    sc.aproximada = bool(p.get("aproximada", True))
    sc.nota = p.get("nota") or "Representação genérica por andares; dimensões estimadas, não são medidas oficiais."
    _o(sc, "Solo", {"tipo": "plano", "w": w * 3, "d": d * 3}, (0, -.02, 0), "#0b2230", "holo", .45, fixo=True)
    for i in range(andares):
        f = 1.0
        if forma in ("escalonado", "stepped"):
            f = 1.0 - 0.5 * (i // max(1, andares // 4)) / 4 * 1.0
        elif forma in ("piramide", "pyramid", "afunilado"):
            f = 1.0 - 0.7 * i / andares
        fw, fd = w * f, d * f
        tipo = {"cilindro": "cilindro", "cilíndrico": "cilindro"}.get(forma, "caixa")
        forma_d = {"tipo": "cilindro", "raio": fw / 2, "altura": ha * .94, "seg": 20} if tipo == "cilindro" \
            else {"tipo": "caixa", "w": fw, "h": ha * .94, "d": fd}
        _o(sc, f"Andar {i + 1}", forma_d, (0, ha * (i + .5), 0), "#4aa8ff" if i else "#7ad0ff", "holo", .3, tex="listras",
           grupo=nome, montagem=nome, props={"andar": i + 1})
    if p.get("antena", True):
        _o(sc, "Antena", {"tipo": "cone", "raio": w * .03, "altura": ha * 3, "seg": 6}, (0, ha * andares, 0), "#f2fbff",
           "solido", .9, grupo=nome, montagem=nome)
    return _finish(sc, max(w, d, ha * andares) * 2.2, 22, 35, (0, ha * andares / 2.4, 0))


# ── Plantas baixas (hospital, aeroporto, genérica) ──────────────────────────
def _plan(sc, rooms, wall_h=2.2, cor="#4aa8ff"):
    for (x, z, w, d, nome, cr) in rooms:
        _o(sc, f"Piso — {nome}", {"tipo": "plano", "w": w - .2, "d": d - .2}, (x, .02, z), cr, "holo", .28, grupo=nome,
           montagem="Planta")
        for (dx, dz, ww, dd) in ((0, -d / 2, w, .18), (0, d / 2, w, .18), (-w / 2, 0, .18, d), (w / 2, 0, .18, d)):
            _o(sc, f"Parede — {nome}", {"tipo": "caixa", "w": ww, "h": wall_h, "d": dd}, (x + dx, wall_h / 2, z + dz), cor,
               "holo", .22, grupo=nome, montagem="Planta")
        _o(sc, f"Rótulo — {nome}", {"tipo": "texto", "texto": nome}, (x, wall_h + .6, z), "#d7f3ff", "holo", .9, grupo=nome,
           props={"fixo": True})


def hospital(p: dict) -> Scene:
    sc = Scene("Planta baixa 3D — Hospital (esquemática)")
    sc.nota = "Layout ESQUEMÁTICO típico de um hospital geral — não é a planta de um hospital real."
    A, B, C = "#4aa8ff", "#39d98a", "#ff7ac8"
    rooms = [(0, 0, 36, 4, "Corredor central", "#2a7fa8"),
             (-12, -6.5, 12, 9, "Emergência", "#ff4d4d"), (0, -6.5, 12, 9, "Raio-X / Tomografia", A),
             (12, -6.5, 12, 9, "Laboratório", C), (-12, 6.5, 12, 9, "Centro cirúrgico", "#ff9f43"),
             (0, 6.5, 12, 9, "UTI", "#ff4d4d"), (12, 6.5, 12, 9, "Enfermarias", B),
             (-12, -15.5, 12, 9, "Recepção / Triagem", B), (0, -15.5, 12, 9, "Ambulatórios", A),
             (12, -15.5, 12, 9, "Farmácia", C), (-12, 15.5, 12, 9, "Esterilização", "#ff9f43"),
             (0, 15.5, 12, 9, "Pós-operatório", B), (12, 15.5, 12, 9, "Administração", A)]
    _plan(sc, rooms, 2.4)
    return _finish(sc, 52, 52, 18)


def airport(p: dict) -> Scene:
    rnd = random.Random(2)
    sc = Scene("Aeroporto (esquemático)")
    sc.nota = "Layout ESQUEMÁTICO típico de um aeroporto — não é a planta de um aeroporto real."
    _o(sc, "Terreno", {"tipo": "plano", "w": 260, "d": 200}, (0, -.05, 0), "#0b2230", "holo", .4, fixo=True)
    _o(sc, "Pista 09/27", {"tipo": "plano", "w": 200, "d": 9}, (0, 0, 45), "#25343f", "solido", .95, fixo=True)
    for k in range(-9, 10):
        _o(sc, f"Marca {k}", {"tipo": "plano", "w": 6, "d": .5}, (k * 10, .03, 45), "#f2fbff", "solido", .9, fixo=True)
    _o(sc, "Pista de táxi", {"tipo": "plano", "w": 190, "d": 4}, (0, 0, 22), "#2e4350", "solido", .9, fixo=True)
    for k in range(-3, 4):
        _o(sc, f"Ligação de táxi {k}", {"tipo": "plano", "w": 4, "d": 22}, (k * 30, 0, 33), "#2e4350", "solido", .9, fixo=True)
    _o(sc, "Pátio de aeronaves", {"tipo": "plano", "w": 150, "d": 30}, (0, 0, 2), "#33495a", "solido", .8, fixo=True)
    _o(sc, "Terminal de passageiros", {"tipo": "caixa", "w": 110, "h": 14, "d": 20}, (0, 7, -22), "#4aa8ff", "holo", .3,
       tex="listras", montagem="Terminal")
    for k in range(-4, 5):
        _o(sc, f"Portão {k + 5}", {"tipo": "caixa", "w": 6, "h": 4, "d": 18}, (k * 12, 2, -4), "#7ad0ff", "holo", .3,
           montagem="Terminal")
    _o(sc, "Torre de controle", {"tipo": "cilindro", "raio": 2.2, "altura": 34, "seg": 12}, (62, 17, -16), "#c0c8d0", "holo", .4,
       montagem="Torre")
    _o(sc, "Cabine da torre", {"tipo": "cilindro", "raio": 4.5, "altura": 6, "raio_topo": 6, "seg": 12}, (62, 36, -16), "#7ad0ff",
       "holo", .5, montagem="Torre")
    for k in range(2):
        _o(sc, f"Hangar {k + 1}", {"tipo": "caixa", "w": 30, "h": 14, "d": 22}, (-75 + k * 34, 7, -22), "#8a9aa8", "holo", .28)
    _o(sc, "Estacionamento", {"tipo": "plano", "w": 90, "d": 28}, (0, 0, -55), "#2a3f4e", "solido", .85, fixo=True)

    def aviao(nome, pos, anim=None, rot=(0, 0, 0), cor="#f2fbff"):
        g = nome
        _o(sc, f"{nome} (fuselagem)", {"tipo": "cilindro", "raio": 1.6, "altura": 22, "seg": 10}, pos, cor, "solido", .95,
           rot=(90, 0, 0) if rot == (0, 0, 0) else rot, grupo=g, montagem="Aeronaves", anim=anim)
    for k in range(5):
        x = -48 + k * 24
        g = f"Aeronave {k + 1}"
        _o(sc, f"{g} (fuselagem)", {"tipo": "cilindro", "raio": 1.7, "altura": 20, "seg": 10}, (x, 2.2, 8), "#f2fbff", "solido", .95,
           rot=(90, 0, 0), grupo=g)
        _o(sc, f"{g} (asas)", {"tipo": "caixa", "w": 22, "h": .3, "d": 4}, (x, 2.0, 8), "#c0d8e8", "solido", .9, grupo=g)
        _o(sc, f"{g} (cauda)", {"tipo": "caixa", "w": 6, "h": .3, "d": 2}, (x, 3.0, -1.5), "#c0d8e8", "solido", .9, grupo=g)
        _o(sc, f"{g} (deriva)", {"tipo": "caixa", "w": .3, "h": 5, "d": 3}, (x, 4.2, -1.5), "#00d4ff", "solido", .9, grupo=g)
    for k in range(2):
        pts = [[-95, 1.8, 45], [95, 1.8, 45]] if k == 0 else [[95, 1.8, 45], [-95, 1.8, 45]]
        g = f"Aeronave em pista {k + 1}"
        _o(sc, f"{g} (fuselagem)", {"tipo": "cilindro", "raio": 1.7, "altura": 20, "seg": 10}, pts[0], "#ffd84d", "solido", .95,
           rot=(90, 0, 0), grupo=g, anim={"tipo": "caminho", "pontos": pts, "vel": 14 + 6 * k, "fase": 70 * k, "orientar": False})
    return _finish(sc, 210, 42, 22)


# ── Usina hidrelétrica ──────────────────────────────────────────────────────
def hydro(p: dict) -> Scene:
    sc = Scene("Usina hidrelétrica (esquemática)")
    sc.nota = "Corte esquemático do funcionamento de uma hidrelétrica; dimensões ilustrativas, não é uma usina real."
    _o(sc, "Terreno", {"tipo": "plano", "w": 90, "d": 56}, (0, -.05, 0), "#0b2230", "holo", .4, fixo=True)
    _o(sc, "Reservatório", {"tipo": "caixa", "w": 34, "h": 9, "d": 40}, (-26, 4.5, 0), "#1e90ff", "holo", .22, fixo=True)
    _o(sc, "Água do reservatório", {"tipo": "particulas", "n": 160, "area": [32, 1, 38], "vel": [.35, 0, 0], "vida": 8,
                                    "raio": .1}, (-26, 8.8, 0), "#9fd8ff", op=.4, props={"fixo": True})
    _o(sc, "Barragem", {"tipo": "prisma", "poligono": [[-9, -20], [-9, 20], [-3, 20], [-3, -20]], "altura": 11}, (0, 0, 0),
       "#9aa7b0", "holo", .4, tex="xadrez", montagem="Barragem")
    _o(sc, "Vertedouro", {"tipo": "caixa", "w": 6, "h": 2, "d": 8}, (-6, 10.2, 12), "#c0c8d0", "holo", .4, montagem="Barragem")
    for k, z in enumerate((-9, 0, 9)):
        pts = [[-8, 6.5, z], [-2, 5.5, z], [6, 1.5, z]]
        _o(sc, f"Conduto forçado {k + 1}", {"tipo": "cilindro", "raio": 1.1, "altura": 15, "seg": 12},
           (-1, 3.7, z), "#c0c8d0", "holo", .35, rot=(0, 0, 70), grupo=f"Unidade {k + 1}", montagem="Casa de força")
        _o(sc, f"Fluxo no conduto {k + 1}", {"tipo": "particulas", "n": 40, "area": [.5, .5, .5], "vel": [3, -1, 0], "vida": 3,
                                              "raio": .09}, (-6.5, 6, z), "#bfe9ff", op=.5, grupo=f"Unidade {k + 1}",
           props={"fixo": True})
        _o(sc, f"Turbina {k + 1}", {"tipo": "cilindro", "raio": 1.5, "altura": .9, "seg": 10}, (7, 1.5, z), "#ff9f43", "solido",
           .9, grupo=f"Unidade {k + 1}", montagem="Casa de força", anim={"tipo": "gira", "eixo": "y", "vel": 260})
        _o(sc, f"Gerador {k + 1}", {"tipo": "cilindro", "raio": 2.0, "altura": 3}, (7, 4.1, z), "#00d4ff", "holo", .4,
           grupo=f"Unidade {k + 1}", montagem="Casa de força")
    _o(sc, "Casa de força", {"tipo": "caixa", "w": 12, "h": 9, "d": 27}, (7, 4.5, 0), "#4aa8ff", "holo", .12, montagem="Casa de força")
    _o(sc, "Rio a jusante", {"tipo": "plano", "w": 36, "d": 30}, (28, .05, 0), "#1e90ff", "holo", .3, fixo=True)
    _o(sc, "Água a jusante", {"tipo": "particulas", "n": 90, "area": [34, .1, 26], "vel": [2.2, 0, 0], "vida": 7, "raio": .09},
       (28, .15, 0), "#bfe9ff", op=.4, props={"fixo": True})
    _o(sc, "Subestação", {"tipo": "caixa", "w": 6, "h": 3, "d": 8}, (17, 1.5, -20), "#8a9aa8", "holo", .35, montagem="Subestação")
    _o(sc, "Linha de transmissão", {"tipo": "linha", "pontos": [[17, 3.2, -20], [26, 7, -22], [34, 7, -22], [43, 7, -22]],
                                    "largura": 1.8}, (0, 0, 0), "#ffd84d", "holo", .6, props={"fixo": True})
    for x in (26, 34, 43):
        _o(sc, "Torre de transmissão", {"tipo": "cilindro", "raio": .2, "altura": 7, "raio_topo": .1, "seg": 5}, (x, 3.5, -22),
           "#c0c8d0", "holo", .5)
    return _finish(sc, 78, 36, 28)


# ── Monumentos famosos (aproximações com dimensões de referência) ───────────
def _ring_mesh(a_out, b_out, a_in, b_in, h, n=48):
    V, F = [], []
    for k in range(n):
        t = 2 * math.pi * k / n
        c, s = math.cos(t), math.sin(t)
        V += [[a_out * c, 0, b_out * s], [a_out * c, h, b_out * s], [a_in * c, h, b_in * s], [a_in * c, 0, b_in * s]]
    for k in range(n):
        i, j = 4 * k, 4 * ((k + 1) % n)
        F += [[i + 1, i, j, j + 1], [i + 2, i + 1, j + 1, j + 2], [i + 3, i + 2, j + 2, j + 3], [i, i + 3, j + 3, j]]
    return V, F


def monument(p: dict) -> Scene:
    key = norm(p.get("monumento", p.get("nome", "piramide")))
    if any(k in key for k in ("giz", "piramide", "pyramid", "queops", "kheops", "khufu")):
        sc = Scene("Pirâmides de Gizé (aproximação)")
        sc.nota = ("Dimensões de referência (altura original): Quéops ~146,6 m com base de ~230 m; Quéfren ~143,5 m e "
                   "base de ~215 m; Miquerinos ~65 m e base de ~102 m. Posições e detalhes são aproximados.")
        _o(sc, "Deserto", {"tipo": "plano", "w": 900, "d": 700}, (0, -.1, 0), "#2b2a1e", "holo", .35, fixo=True)
        for nm, b, hh, x, z in (("Pirâmide de Quéops", 230.3, 146.6, 0, 0), ("Pirâmide de Quéfren", 215.3, 143.5, 330, 270),
                                ("Pirâmide de Miquerinos", 102.2, 65.0, 600, 520)):
            _o(sc, nm, {"tipo": "piramide", "w": b, "d": b, "h": hh}, (x - 250, 0, z - 200), "#d9c28a", "holo", .45,
               tex="listras", grupo=nm, montagem="Complexo de Gizé")
        return _finish(sc, 900, 30, 35, (50, 40, 50))
    if any(k in key for k in ("eiffel",)):
        sc = Scene("Torre Eiffel (aproximação)")
        sc.nota = ("Altura total ~330 m (com antenas), base de ~125 m de lado; plataformas a ~57 m, ~115 m e ~276 m. "
                   "A treliça é estilizada e não reproduz cada viga.")
        g = "Torre Eiffel"
        for sx, sz in ((1, 1), (1, -1), (-1, -1), (-1, 1)):
            prof = [(62.5, 0), (46, 57), (28, 115), (10, 190), (4, 276), (1.2, 300)]
            pts = [[sx * r, y, sz * r] for r, y in prof]
            _o(sc, "Perna", {"tipo": "linha", "pontos": pts, "largura": 2.4}, (0, 0, 0), "#9fd8ff", "holo", .9, grupo=g, montagem=g)
        for r, y in prof:
            _o(sc, "Cinta", {"tipo": "linha", "pontos": [[r, y, r], [-r, y, r], [-r, y, -r], [r, y, -r], [r, y, r]],
                             "largura": 1.2}, (0, 0, 0), "#4aa8ff", "holo", .7, grupo=g, montagem=g)
        for (r0, y0), (r1, y1) in zip(prof[:-1], prof[1:]):
            for sx, sz in ((1, 1), (-1, 1)):
                _o(sc, "Travessa", {"tipo": "linha", "pontos": [[sx * r0, y0, sz * r0], [-sx * r1, y1, sz * r1],
                                                                 [sx * r0, y0, sz * r0]], "largura": 1}, (0, 0, 0), "#4aa8ff",
                   "holo", .5, grupo=g, montagem=g)
        for nm, w, y in (("1º andar", 65, 57), ("2º andar", 30, 115), ("3º andar", 14, 276)):
            _o(sc, nm, {"tipo": "caixa", "w": w, "h": 5, "d": w}, (0, y, 0), "#7ad0ff", "holo", .35, grupo=g, montagem=g)
        _o(sc, "Antena", {"tipo": "cone", "raio": 2.5, "altura": 40, "seg": 6}, (0, 290, 0), "#f2fbff", "solido", .9, grupo=g, montagem=g)
        _o(sc, "Solo", {"tipo": "plano", "w": 500, "d": 500}, (0, -.1, 0), "#0b2230", "holo", .4, fixo=True)
        return _finish(sc, 560, 18, 30, (0, 150, 0))
    if any(k in key for k in ("cristo", "redentor")):
        sc = Scene("Cristo Redentor (aproximação)")
        sc.nota = ("Estátua de ~30 m sobre pedestal de ~8 m, braços com envergadura de ~28 m, no alto do Corcovado "
                   "(~700 m). Formas simplificadas; não reproduz os detalhes da escultura.")
        g = "Cristo Redentor"
        _o(sc, "Morro do Corcovado", {"tipo": "cone", "raio": 260, "altura": 110, "seg": 20}, (0, -110, 0), "#1c5a3a", "holo", .3,
           fixo=True)
        _o(sc, "Pedestal", {"tipo": "caixa", "w": 10, "h": 8, "d": 10}, (0, 4, 0), "#9aa7b0", "holo", .5, grupo=g, montagem=g)
        _o(sc, "Túnica", {"tipo": "cone", "raio": 3.6, "altura": 22, "seg": 12}, (0, 8, 0), "#f2fbff", "holo", .6, grupo=g, montagem=g)
        _o(sc, "Braços", {"tipo": "cilindro", "raio": .9, "altura": 28, "seg": 8}, (0, 26, 0), "#f2fbff", "holo", .6,
           rot=(0, 0, 90), grupo=g, montagem=g)
        _o(sc, "Cabeça", {"tipo": "esfera", "raio": 1.5, "seg": 10}, (0, 31.5, 0), "#f2fbff", "holo", .6, grupo=g, montagem=g)
        return _finish(sc, 120, 14, 25, (0, 18, 0))
    if any(k in key for k in ("coliseu", "colosseum", "coliseum")):
        sc = Scene("Coliseu de Roma (aproximação)")
        sc.nota = ("Elipse externa de ~189 × 156 m, altura ~48 m, 3 níveis de arcos e um nível superior. "
                   "Os arcos e a arquibancada são estilizados; o subsolo (hipogeu) não é representado.")
        g = "Coliseu"
        _o(sc, "Solo", {"tipo": "plano", "w": 320, "d": 280}, (0, -.1, 0), "#0b2230", "holo", .4, fixo=True)
        for t, (y, h) in enumerate(((0, 16), (16, 16), (32, 16))):
            V, Fc = _ring_mesh(94.5, 78, 90, 74, h)
            _o(sc, f"Nível {t + 1}", {"tipo": "malha", "vertices": V, "faces": Fc}, (0, y, 0), "#d9c28a", "holo", .35,
               tex="xadrez", grupo=g, montagem=g)
        for t in range(3):
            V, Fc = _ring_mesh(70 - t * 6, 58 - t * 5, 64 - t * 6, 53 - t * 5, 6 + t * 4)
            _o(sc, f"Arquibancada {t + 1}", {"tipo": "malha", "vertices": V, "faces": Fc}, (0, 2 + t * 5, 0), "#e8dcb0", "holo", .3,
               grupo=g, montagem=g)
        _o(sc, "Arena", {"tipo": "disco", "raio": 40, "seg": 30}, (0, 1, 0), "#b89a5a", "holo", .5, escala=(1.3, 1, .95), grupo=g,
           montagem=g)
        return _finish(sc, 330, 36, 30, (0, 15, 0))
    raise ValueError("Monumento fora da biblioteca (Gizé, Torre Eiffel, Cristo Redentor, Coliseu). Pesquise as dimensões "
                     "e monte com a ação 'criar' + 'cena', marcando como aproximado.")



# ── Modelos humanoides dedicados: anatomia e armadura ────────────────────────
def _loft_obj(sc, name, sections, pos=(0, 0, 0), group=None, assembly=""):
    return _o(sc, name, {"tipo": "loft", "secoes": sections, "seg": 28}, pos,
              "#ffffff", "solido", .82, grupo=group or name, montagem=assembly or group or name)


def _ellipsoid(sc, name, pos, scale, group=None, assembly="", seg=28):
    return _o(sc, name, {"tipo": "superelipsoide", "raio": 1.0, "expoente": 0.82, "seg": seg},
              pos, "#ffffff", "solido", .82, escala=scale, grupo=group or name,
              montagem=assembly or group or name)


def _sweep_obj(sc, name, points, radii, group, assembly=""):
    return _o(sc, name, {"tipo": "sweep", "caminho": points, "raios": radii, "seg": 14},
              (0, 0, 0), "#ffffff", "solido", .82, grupo=group, montagem=assembly or group)


def human_skeleton(p: dict) -> Scene:
    """Esqueleto didático em escala humana, com ossos modelados e caixa de enquadramento próxima."""
    sc = Scene("Esqueleto Humano — modelo anatômico")
    sc.nota = "Modelo anatômico didático aproximado; proporções e detalhes ósseos são representativos."
    g = "Esqueleto humano"
    # Cabeça, crânio oval e mandíbula; frente do modelo é -Z.
    _ellipsoid(sc, "Crânio", (0, 6.72, 0), (.53, .67, .46), g, seg=36)
    _ellipsoid(sc, "Face craniana", (0, 6.48, -.22), (.43, .39, .31), g)
    _ellipsoid(sc, "Mandíbula", (0, 6.15, -.12), (.37, .17, .34), g)
    # Órbitas e cavidade nasal como contornos ósseos ovais, mantendo o código monocromático.
    for side in (-1, 1):
        _o(sc, "Arco orbital", {"tipo":"torus", "raio":.16, "tubo":.045, "seg":24, "seg2":8},
           (side*.205, 6.57, -.48), "#fff", "holo", .8, escala=(1,1.15,.55), grupo=g, montagem=g)
    _ellipsoid(sc, "Osso nasal", (0, 6.48, -.49), (.09, .18, .09), g)
    # Coluna cervical e vértebras individualizadas.
    for i in range(7):
        y = 6.02 - i*.105
        _ellipsoid(sc, f"Vértebra cervical {i+1}", (0,y,0), (.14,.075,.13), g, seg=18)
    for i in range(12):
        y = 5.28 - i*.205
        _ellipsoid(sc, f"Vértebra torácica {i+1}", (0,y,0), (.17,.085,.15), g, seg=20)
        # Costelas curvas em pares, cada uma descreve a caixa torácica real.
        t = i/11
        width = .68 + .22*math.sin(math.pi*t)
        depth = .42 + .10*math.sin(math.pi*t)
        for side in (-1,1):
            pts = [[0,y+.04,0], [side*width*.48,y+.02,-depth*.28],
                   [side*width*.92,y-.08,-depth*.55], [side*width,y-.20,-depth*.25],
                   [side*width*.72,y-.25,.04]]
            _sweep_obj(sc, f"Costela {i+1} {'E' if side<0 else 'D'}", pts,
                       [.075,.065,.055,.045,.025], g)
    for i in range(5):
        y=2.65-i*.16
        _ellipsoid(sc, f"Vértebra lombar {i+1}", (0,y,0), (.22,.105,.19), g, seg=20)
    _ellipsoid(sc, "Sacro", (0,1.75,0), (.34,.32,.22), g)
    _loft_obj(sc,"Coluna lombar",[{"centro":[0,1.95,.01],"rx":.18,"rz":.16},{"centro":[0,2.22,.01],"rx":.19,"rz":.16},{"centro":[0,2.52,.01],"rx":.18,"rz":.15}],group=g)
    # Esterno e clavículas.
    _loft_obj(sc,"Esterno",[{"centro":[0,3.55,-.42],"rx":.12,"rz":.09},{"centro":[0,4.15,-.43],"rx":.13,"rz":.09},{"centro":[0,4.65,-.38],"rx":.10,"rz":.08}],group=g)
    for side in (-1,1):
        _sweep_obj(sc,"Clavícula",[[0,5.15,-.05],[side*.28,5.20,-.10],[side*.58,5.12,-.06],[side*.78,5.02,0]],[.09,.085,.07,.055],g)
        _ellipsoid(sc,"Escápula",(side*.48,4.75,.16),(.28,.42,.09),g)
        # Pelve: asas ilíacas e acetábulos.
        _ellipsoid(sc,"Asa ilíaca",(side*.34,1.92,0),(.31,.48,.19),g)
        _ellipsoid(sc,"Acetábulo",(side*.42,1.65,-.04),(.17,.18,.18),g)
        # Braço: úmero, rádio e ulna com epífises alargadas.
        shoulder=[side*.78,4.95,0]; elbow=[side*1.18,3.92,-.02]; wrist=[side*1.34,3.05,-.08]
        _ellipsoid(sc,"Cabeça do úmero",shoulder,(.22,.22,.21),g)
        _loft_obj(sc,"Úmero",[{"centro":shoulder,"rx":.16,"rz":.15},{"centro":[side*.98,4.48,-.02],"rx":.105,"rz":.10},{"centro":elbow,"rx":.14,"rz":.13}],group=g)
        _ellipsoid(sc,"Cotovelo",elbow,(.17,.17,.16),g)
        for offset,label in ((-.105,"Rádio"),(.105,"Ulna")):
            _loft_obj(sc,label,[{"centro":[side*1.18+offset,3.90,-.04],"rx":.095,"rz":.09},
                {"centro":[side*1.27+offset,3.48,-.07],"rx":.065,"rz":.06},
                {"centro":[side*1.34+offset,3.08,-.08],"rx":.075,"rz":.07}],group=g)
        _ellipsoid(sc,"Carpo",(side*1.35,2.98,-.08),(.14,.13,.13),g)
        # Palma e cinco dedos segmentados, visíveis e separados.
        _ellipsoid(sc,"Metacarpo",(side*1.38,2.78,-.10),(.20,.27,.095),g)
        for finger in range(4):
            x=side*(1.24+finger*.095)
            length=[.34,.43,.40,.31][finger]
            _sweep_obj(sc,f"Dedo {finger+1}",[[x,2.62,-.11],[x+side*.025,2.62-length*.48,-.12],[x+side*.04,2.62-length,-.13]], [.052,.043,.027],g)
        _sweep_obj(sc,"Polegar",[[side*1.22,2.83,-.12],[side*1.12,2.65,-.15],[side*1.08,2.49,-.15]],[.075,.055,.03],g)
        # Pernas: fêmur, patela, tíbia e fíbula.
        hip=[side*.34,1.58,0]; knee=[side*.40,.78,-.02]; ankle=[side*.42,.12,0]
        _ellipsoid(sc,"Cabeça do fêmur",hip,(.18,.18,.18),g)
        _loft_obj(sc,"Fêmur",[{"centro":hip,"rx":.19,"rz":.17},{"centro":[side*.38,1.18,.02],"rx":.14,"rz":.13},{"centro":knee,"rx":.17,"rz":.15}],group=g)
        _ellipsoid(sc,"Patela",(side*.40,.78,-.17),(.14,.19,.08),g)
        _loft_obj(sc,"Tíbia",[{"centro":knee,"rx":.14,"rz":.13},{"centro":[side*.41,.43,.02],"rx":.085,"rz":.09},{"centro":ankle,"rx":.10,"rz":.095}],group=g)
        _loft_obj(sc,"Fíbula",[{"centro":[side*.53,.76,.02],"rx":.075,"rz":.07},{"centro":[side*.51,.43,.02],"rx":.045,"rz":.045},{"centro":[side*.48,.13,0],"rx":.055,"rz":.05}],group=g)
        _ellipsoid(sc,"Tarso",(side*.42,.07,-.10),(.17,.13,.27),g)
        _ellipsoid(sc,"Metatarso",(side*.42,.035,-.31),(.15,.09,.24),g)
        for toe in range(5):
            x=side*(.30+toe*.06)
            _sweep_obj(sc,"Falange do pé",[[x,.03,-.43],[x,.025,-.58],[x,.02,-.67]],[.045,.035,.02],g)
    _ellipsoid(sc,"Púbis",(0,1.53,-.13),(.22,.20,.14),g)
    _sweep_obj(sc,"Arco púbico",[[-.34,1.55,-.16],[-.25,1.39,-.22],[0,1.31,-.24],[.25,1.39,-.22],[.34,1.55,-.16]],[.09,.085,.08,.085,.09],g)
    _sweep_obj(sc,"Crista ilíaca",[[-.58,2.18,.02],[-.48,2.35,.02],[-.28,2.42,.02],[0,2.34,.02],[.28,2.42,.02],[.48,2.35,.02],[.58,2.18,.02]],[.07,.075,.08,.08,.08,.075,.07],g)
    # Enquadramento vertical e escala legível: modelo ocupa a maior parte da viewport.
    _o(sc,"Base de exposição",{"tipo":"disco","raio":1.35,"seg":48},(0,-.10,0),"#fff","holo",.18,fixo=True)
    return _finish(sc, 8.2, 8, 18, (0,3.45,0))


def iron_armor(p: dict) -> Scene:
    """Armadura humanoide de exibição, com capacete oval esculpido e placas anatômicas."""
    sc=Scene("Armadura tecnológica humanoide — exposição")
    sc.nota="Interpretação visual de uma armadura fictícia, não um modelo oficial. Geometria articulada e estilizada."
    g="Armadura"
    # Capacete: carapaça oval contínua, não um losango; faceplate frontal em -Z.
    _ellipsoid(sc,"Capacete — carapaça oval",(0,6.68,0),(.57,.69,.53),g,seg=40)
    _ellipsoid(sc,"Faceplate",(0,6.57,-.34),(.43,.49,.24),g,seg=36)
    _ellipsoid(sc,"Queixeira",(0,6.25,-.38),(.34,.20,.20),g)
    _ellipsoid(sc,"Coroa do capacete",(0,7.03,.01),(.48,.28,.47),g)
    _loft_obj(sc,"Sobrancelha do capacete",[{"centro":[0,6.91,-.40],"rx":.43,"rz":.10},{"centro":[0,6.84,-.48],"rx":.40,"rz":.09},{"centro":[0,6.78,-.49],"rx":.34,"rz":.07}],group=g)
    _ellipsoid(sc,"Placa frontal central",(0,6.77,-.49),(.105,.25,.055),g)
    for side in (-1,1):
        _ellipsoid(sc,"Lateral do capacete",(side*.49,6.60,-.02),(.13,.29,.30),g)
        # Olhos estreitos, porém bem definidos como lentes embutidas.
        _ellipsoid(sc,"Lente ocular",(side*.19,6.69,-.555),(.145,.055,.025),g)
        _ellipsoid(sc,"Placa mandibular",(side*.20,6.34,-.47),(.17,.17,.11),g)
    # Pescoço e colar articulado.
    _ellipsoid(sc,"Pescoço blindado",(0,5.92,0),(.29,.29,.29),g)
    _ellipsoid(sc,"Colar cervical",(0,5.83,0),(.48,.17,.43),g)
    # Peitoral esculpido com cintura afunilada e tórax largo.
    _loft_obj(sc,"Peitoral principal",[{"centro":[0,4.45,0],"rx":.43,"rz":.30},{"centro":[0,4.75,0],"rx":.62,"rz":.36},{"centro":[0,5.18,0],"rx":.72,"rz":.38},{"centro":[0,5.48,0],"rx":.58,"rz":.32},{"centro":[0,5.70,0],"rx":.39,"rz":.27}],group=g)
    _ellipsoid(sc,"Placa peitoral esquerda",(-.34,5.22,-.30),(.31,.38,.12),g)
    _ellipsoid(sc,"Placa peitoral direita",(.34,5.22,-.30),(.31,.38,.12),g)
    _ellipsoid(sc,"Reator circular do peito",(0,5.12,-.455),(.25,.25,.075),g,seg=36)
    _o(sc,"Anel do reator",{"tipo":"torus","raio":.27,"tubo":.035,"seg":36,"seg2":10},(0,5.12,-.40),"#fff","holo",.9,escala=(1,1,.35),grupo=g,montagem=g)
    _loft_obj(sc,"Abdômen blindado",[{"centro":[0,4.12,0],"rx":.38,"rz":.29},{"centro":[0,4.35,0],"rx":.44,"rz":.31},{"centro":[0,4.58,0],"rx":.47,"rz":.32}],group=g)
    for row,y in enumerate((4.18,4.38,4.56)):
        _ellipsoid(sc,f"Placa abdominal {row+1}",(0,y,-.30),(.34-row*.025,.085,.055),g)
    _ellipsoid(sc,"Cintura",(0,3.98,0),(.40,.22,.30),g)
    _ellipsoid(sc,"Placa pélvica",(0,3.70,0),(.52,.34,.34),g)
    for side in (-1,1):
        # Ombreiras envolventes e braço com segmentos cônicos, não cilindros retos.
        _ellipsoid(sc,"Ombreira",(side*.77,5.30,0),(.42,.34,.43),g,seg=32)
        _ellipsoid(sc,"Articulação do ombro",(side*.91,4.98,0),(.22,.23,.23),g)
        _loft_obj(sc,"Braço superior blindado",[{"centro":[side*.91,4.98,0],"rx":.25,"rz":.25},{"centro":[side*1.04,4.63,0],"rx":.27,"rz":.27},{"centro":[side*1.12,4.25,-.01],"rx":.21,"rz":.22}],group=g)
        _ellipsoid(sc,"Cotovelo articulado",(side*1.12,4.19,0),(.22,.20,.22),g)
        _loft_obj(sc,"Antebraço blindado",[{"centro":[side*1.12,4.17,0],"rx":.23,"rz":.22},{"centro":[side*1.20,3.82,-.02],"rx":.29,"rz":.27},{"centro":[side*1.24,3.48,-.05],"rx":.22,"rz":.23}],group=g)
        _ellipsoid(sc,"Manopla",(side*1.24,3.23,-.06),(.25,.30,.24),g)
        _ellipsoid(sc,"Palma da mão",(side*1.25,3.00,-.08),(.22,.19,.15),g)
        for f in range(4):
            x=side*(1.09+f*.105)
            _loft_obj(sc,"Dedo blindado",[{"centro":[x,2.94,-.10],"rx":.065,"rz":.065},{"centro":[x+side*.015,2.76,-.12],"rx":.055,"rz":.055},{"centro":[x+side*.025,2.62,-.12],"rx":.04,"rz":.04}],group=g)
        _sweep_obj(sc,"Polegar blindado",[[side*1.05,3.04,-.10],[side*.99,2.86,-.14],[side*.98,2.73,-.15]],[.09,.07,.045],g)
        # Coxa, joelheira, canela e bota: silhueta humana integral.
        _loft_obj(sc,"Coxa blindada",[{"centro":[side*.34,3.55,0],"rx":.30,"rz":.32},{"centro":[side*.39,3.15,0],"rx":.32,"rz":.33},{"centro":[side*.42,2.72,0],"rx":.25,"rz":.26}],group=g)
        _ellipsoid(sc,"Joelheira",(side*.42,2.62,-.22),(.25,.27,.15),g)
        _loft_obj(sc,"Canela blindada",[{"centro":[side*.42,2.53,0],"rx":.25,"rz":.26},{"centro":[side*.43,2.05,.02],"rx":.22,"rz":.24},{"centro":[side*.43,1.52,.02],"rx":.17,"rz":.20}],group=g)
        _ellipsoid(sc,"Bota blindada",(side*.43,1.31,-.12),(.25,.32,.42),g)
        _ellipsoid(sc,"Placa do pé",(side*.43,1.18,-.34),(.25,.15,.35),g)
    _o(sc,"Plataforma",{"tipo":"disco","raio":1.55,"seg":48},(0,.98,0),"#fff","holo",.16,fixo=True)
    return _finish(sc,8.8,8,18,(0,4.15,0))

# ── Construtor livre (JSON) ─────────────────────────────────────────────────
def from_spec(spec: dict) -> Scene:
    if not isinstance(spec, dict) or not spec.get("objetos"):
        raise ValueError("cena sem 'objetos'. " + SPEC_HELP)
    sc = Scene(str(spec.get("nome", "Simulação")))
    sc.aproximada = bool(spec.get("aproximada", True))
    sc.nota = str(spec.get("nota", "") or ("Representação aproximada." if sc.aproximada else ""))
    sc.grade = bool(spec.get("grade", True))
    erros = []
    for i, d in enumerate(spec["objetos"]):
        try:
            if not isinstance(d, dict):
                raise ValueError("objeto não é um dicionário")
            forma = d.get("forma") or {"tipo": d.get("tipo", "caixa"), **{k: d[k] for k in ("w", "h", "d", "raio", "altura") if k in d}}
            mat = {"cor": d.get("cor", (d.get("material") or {}).get("cor", "#00d4ff")),
                   "opacidade": d.get("opacidade", (d.get("material") or {}).get("opacidade", .45)),
                   "estilo": d.get("estilo", (d.get("material") or {}).get("estilo", "holo")),
                   "emissivo": d.get("emissivo", 0), "textura": d.get("textura")}
            props = dict(d.get("props") or {})
            if d.get("fixo"):
                props["fixo"] = True
            o = Obj(d.get("nome", f"Objeto {i + 1}"), forma, d.get("pos", (0, 0, 0)), d.get("rot", (0, 0, 0)),
                    d.get("escala", (1, 1, 1)), mat, props, d.get("grupo"), d.get("montagem", ""), d.get("anim"))
            from . import primitives
            if o.kind == "mesh":
                primitives.build(o.forma)               # valida antes de aceitar
            sc.add(o)
        except Exception as e:
            erros.append(f"objeto {i + 1}: {e}")
    if not sc.objs:
        raise ValueError("nenhum objeto válido. " + "; ".join(erros[:4]))
    if erros:
        sc.nota += f" (Aviso: {len(erros)} objeto(s) ignorado(s): {'; '.join(erros[:3])})"
    cam = spec.get("camera") or {}
    r = max(6.0, sc.bounds_radius())
    return _finish(sc, float(cam.get("dist", r * 2.6)), float(cam.get("pitch", 30)), float(cam.get("yaw", 30)),
                   tuple(cam.get("alvo", (0, r * .15, 0))))


BUILTIN = {
    "sistema_solar": solar_system, "cidade": city, "floresta": forest, "molecula": molecule, "dna": dna,
    "motor": engine, "predio": building, "planta_baixa": hospital, "hospital": hospital, "aeroporto": airport,
    "usina_hidreletrica": hydro, "monumento": monument, "esqueleto": human_skeleton, "armadura": iron_armor,
}
_SINON = {"sistema solar": "sistema_solar", "planetas": "sistema_solar", "cidade": "cidade", "urbano": "cidade",
          "floresta": "floresta", "selva": "floresta", "amazonia": "floresta", "molecula": "molecula", "atomo": "molecula",
          "dna": "dna", "adn": "dna", "helice": "dna", "motor": "motor", "combustao": "motor", "pistao": "motor",
          "predio": "predio", "edificio": "predio", "arranha": "predio", "hospital": "hospital", "aeroporto": "aeroporto",
          "usina": "usina_hidreletrica", "hidreletrica": "usina_hidreletrica", "barragem": "usina_hidreletrica",
          "piramide": "monumento", "eiffel": "monumento", "cristo": "monumento", "coliseu": "monumento",
          "esqueleto": "esqueleto", "skeleton": "esqueleto", "ossos humanos": "esqueleto", "anatomia humana": "esqueleto",
          "armadura": "armadura", "homem de ferro": "armadura", "iron man": "armadura", "capacete do homem de ferro": "armadura"}


def guess_kind(texto: str) -> str | None:
    t = norm(texto)
    for k, v in _SINON.items():
        if k in t:
            return v
    return None


def create(tipo: str | None, params: dict | None, spec: dict | None) -> Scene:
    params = dict(params or {})
    if spec:
        return from_spec(spec)
    k = norm(tipo or "").replace(" ", "_")
    k = _SINON.get(norm(tipo or ""), k)
    if k not in BUILTIN:
        raise ValueError("Tipo sem gerador pronto. Monte a cena com 'cena' (JSON). " + SPEC_HELP)
    return BUILTIN[k](params)
