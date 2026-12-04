"""Cena 3D: objetos independentes, animações, partículas, seleção, lixeira/desfazer."""
from __future__ import annotations

import copy
import json
import math
import unicodedata

import numpy as np

from . import primitives
from .math3d import rot_matrix

MAX_OBJECTS = 1500
MAX_PARTICLES_TOTAL = 4000

_CORES = {
    "azul": "#1e90ff", "ciano": "#00d4ff", "vermelho": "#ff4d4d", "verde": "#39d98a", "amarelo": "#ffd84d",
    "laranja": "#ff9f43", "roxo": "#a66bff", "rosa": "#ff7ac8", "branco": "#f2fbff", "cinza": "#8a9aa8",
    "preto": "#10161c", "marrom": "#8b5a2b", "dourado": "#d4af37", "prata": "#c0c8d0", "bege": "#d9c9a3",
    "blue": "#1e90ff", "cyan": "#00d4ff", "red": "#ff4d4d", "green": "#39d98a", "yellow": "#ffd84d",
    "orange": "#ff9f43", "purple": "#a66bff", "pink": "#ff7ac8", "white": "#f2fbff", "gray": "#8a9aa8",
    "grey": "#8a9aa8", "black": "#10161c", "brown": "#8b5a2b", "gold": "#d4af37", "silver": "#c0c8d0",
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


def parse_color(c, default=(0, 212, 255)) -> tuple:
    try:
        if isinstance(c, (list, tuple)) and len(c) >= 3:
            v = [float(x) for x in c[:3]]
            if max(v) <= 1.0:
                v = [x * 255 for x in v]
            return tuple(int(max(0, min(255, x))) for x in v)
        s = str(c).strip().lower()
        s = _CORES.get(norm(s), s)
        if s.startswith("#"):
            s = s[1:]
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) == 6:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except Exception:
        pass
    return default


def _vec(v, default, n=3):
    try:
        if isinstance(v, (int, float)):
            return np.array([float(v)] * n)
        a = [float(x) for x in v]
        if len(a) == 1:
            a = a * n
        return np.array((a + [default[i] for i in range(len(a), n)])[:n], float)
    except Exception:
        return np.array(default, float)


class Obj:
    def __init__(self, nome, forma, pos=(0, 0, 0), rot=(0, 0, 0), escala=(1, 1, 1), material=None,
                 props=None, grupo=None, montagem="", anim=None, id=None, visivel=True):
        self.id = id or ""
        self.nome = str(nome)
        self.forma = dict(forma or {"tipo": "caixa"})
        self.tipo = norm(self.forma.get("tipo", "caixa"))
        self.tipo = primitives.ALIASES.get(self.tipo, self.tipo)
        self.kind = {"linha": "line", "particulas": "particles", "texto": "text"}.get(self.tipo, "mesh")
        self.pos = _vec(pos, (0, 0, 0))
        self.base_pos = self.pos.copy()
        self.rot = _vec(rot, (0, 0, 0))
        self.escala = _vec(escala, (1, 1, 1))
        m = dict(material or {})
        # Identidade visual única: todas as simulações usam wireframe branco,
        # como o Sistema Solar. As cores originais dos geradores/modelos são
        # deliberadamente ignoradas para manter consistência entre cenas.
        self.material = {
            "cor": (244, 248, 255),
            "opacidade": 0.98,
            "estilo": "wire",
            "emissivo": 0.12,
            "textura": None,
        }
        self.props = dict(props or {})
        self.grupo = grupo or self.nome
        self.montagem = montagem or ""
        self.anim = copy.deepcopy(anim) if anim else None
        self.visivel = bool(visivel)
        self.selecionado = False
        self.user_moved = False
        self.pulso = 1.0
        self.pstate = None
        self._R = None
        self._Rkey = None

    @property
    def fixo(self) -> bool:
        return bool(self.props.get("fixo"))

    def R(self) -> np.ndarray:
        key = self.rot.tobytes()                 # barato: recalcula a matriz só se a rotação mudou
        if key != self._Rkey:
            self._R, self._Rkey = rot_matrix(*self.rot), key
        return self._R

    def radius(self) -> float:
        """Raio envolvente em unidades de mundo (aproximado, barato)."""
        r0 = getattr(self, "_r0", None)
        if r0 is None:
            r0 = self._r0 = self._radius0()
        return max(0.05, r0 * float(np.max(np.abs(self.escala))) * self.pulso)

    def _radius0(self) -> float:
        f = self.forma
        s = 1.0
        t = self.tipo
        g = lambda k, d=1.0: float(f.get(k, d))
        if t in ("esfera", "superelipsoide"):
            r = g("raio")
        elif t == "caixa":
            r = 0.5 * math.sqrt(g("w") ** 2 + g("h") ** 2 + g("d") ** 2)
        elif t in ("cilindro", "cone", "capsula"):
            r = math.hypot(g("raio", 0.5), g("altura") / 2)
        elif t == "lathe":
            prof = np.array(f.get("perfil") or [[1, -0.5], [1, 0.5]], float)
            r = float(np.hypot(prof[:, 0], prof[:, 1]).max())
        elif t == "torus":
            r = g("raio") + g("tubo", 0.25)
        elif t in ("plano",):
            r = 0.5 * math.hypot(g("w"), g("d"))
        elif t == "disco":
            r = g("raio")
        elif t == "piramide":
            r = 0.5 * math.sqrt(g("w") ** 2 + g("d") ** 2 + g("h") ** 2)
        elif t == "prisma":
            pts = np.array(f.get("poligono") or [[-.5, -.5], [.5, .5]], float)
            r = math.hypot(float(np.abs(pts).max()), g("altura") / 2) * 1.2
        elif t == "malha":
            r = float(np.linalg.norm(np.array(f.get("vertices") or [[0, 0, 0]], float), axis=1).max())
        elif t == "obj":
            r = g("tamanho", 2.0) / 2 * 1.2
        elif t == "linha":
            p = np.array(f.get("pontos") or [[0, 0, 0]], float)
            r = float(np.linalg.norm(p, axis=1).max())
        elif t == "particulas":
            a = _vec(f.get("area", [1, 1, 1]), (1, 1, 1))
            r = float(np.linalg.norm(a)) / 2 + 0.5
        else:
            r = 0.5
        return max(0.05, r * s)

    def center_offset(self) -> np.ndarray:
        """Meio do objeto em relação a pos (prismas/pirâmides/cones partem do y=0)."""
        f, t = self.forma, self.tipo
        if t == "prisma":
            return np.array([0, float(f.get("altura", 1)) / 2 * self.escala[1], 0]) @ self.R().T
        if t == "piramide":
            return np.array([0, float(f.get("h", 1)) / 3 * self.escala[1], 0]) @ self.R().T
        return np.zeros(3)

    def to_dict(self) -> dict:
        m = dict(self.material)
        m["cor"] = "#%02x%02x%02x" % m["cor"]
        return {"id": self.id, "nome": self.nome, "forma": copy.deepcopy(self.forma),
                "pos": self.pos.tolist(), "rot": self.rot.tolist(), "escala": self.escala.tolist(),
                "material": m, "props": copy.deepcopy(self.props), "grupo": self.grupo,
                "montagem": self.montagem, "anim": copy.deepcopy(self.anim), "visivel": self.visivel,
                "_base_pos": self.base_pos.tolist(), "_user_moved": self.user_moved}

    @staticmethod
    def from_dict(d: dict) -> "Obj":
        o = Obj(d.get("nome", "Objeto"), d.get("forma"), d.get("pos", (0, 0, 0)), d.get("rot", (0, 0, 0)),
                d.get("escala", (1, 1, 1)), d.get("material"), d.get("props"), d.get("grupo"),
                d.get("montagem", ""), d.get("anim"), d.get("id"), d.get("visivel", True))
        if "_base_pos" in d:
            o.base_pos = np.array(d["_base_pos"], float)
        o.user_moved = bool(d.get("_user_moved", False))
        return o

    def move_to(self, pos) -> None:
        """Movimento feito pelo usuário: a posição passa a mandar sobre órbitas e trajetos."""
        self.pos = np.array(pos, float)
        self.base_pos = self.pos.copy()
        self.user_moved = True


class Scene:
    def __init__(self, nome="Simulação"):
        self.nome = nome
        self.aproximada = True
        self.nota = ""
        self.grade = True
        self.objs: dict[str, Obj] = {}
        self.t = 0.0
        self.rev = 0
        self.camera_hint = None
        self.time_scale = 1.0
        self._br = None
        self._br_rev = -1
        self.select_mode = "unidade"          # unidade | componente | montagem
        self.lixeira: list[dict] = []         # desfazer exclusões (mais nova no fim)
        self._seq = 0
        self._initial: list[dict] | None = None
        self._mesh_cache: dict = {}
        self._pack = None
        self._pack_key = None

    # ── conteúdo ────────────────────────────────────────────────────────────
    def add(self, obj: Obj) -> str:
        if len(self.objs) >= MAX_OBJECTS:
            raise ValueError(f"limite de {MAX_OBJECTS} objetos por cena")
        if not obj.id or obj.id in self.objs:
            self._seq += 1
            obj.id = f"o{self._seq}"
        self.objs[obj.id] = obj
        self.rev += 1
        return obj.id

    def get(self, oid: str):
        return self.objs.get(oid)

    def commit_initial(self) -> None:
        self._initial = [o.to_dict() for o in self.objs.values()]

    def reset(self) -> None:
        if self._initial is None:
            return
        self.objs = {}
        for d in self._initial:
            self.objs[d["id"]] = Obj.from_dict(d)
        self.lixeira.clear()
        self.t = 0.0
        self.rev += 1

    def remove(self, oid: str):
        o = self.objs.pop(oid, None)
        if o is None:
            return None
        snap = o.to_dict()
        self.lixeira.append(snap)
        del self.lixeira[:-30]
        self.rev += 1
        return snap

    def remove_many(self, ids: list[str]) -> list[dict]:
        snaps = [s for s in (self.remove(i) for i in list(ids)) if s]
        if len(snaps) > 1:
            lote = self.lixeira[-len(snaps):]
            for s in lote:
                s["_lote"] = len(snaps)
        return snaps

    def undo_delete(self) -> list[Obj]:
        """Restaura a última exclusão (e o lote inteiro, se foi um grupo)."""
        if not self.lixeira:
            return []
        lote = self.lixeira[-1].get("_lote", 1)
        out = []
        for _ in range(lote):
            if not self.lixeira:
                break
            d = self.lixeira.pop()
            d.pop("_lote", None)
            o = Obj.from_dict(d)
            o.visivel = True
            self.objs[o.id] = o
            out.append(o)
        self.rev += 1
        return out

    # ── seleção ─────────────────────────────────────────────────────────────
    def unit_of(self, oid: str) -> list[str]:
        o = self.objs.get(oid)
        if o is None:
            return []
        if self.select_mode == "componente":
            return [oid]
        key = "montagem" if self.select_mode == "montagem" and o.montagem else "grupo"
        val = getattr(o, key)
        return [i for i, x in self.objs.items() if getattr(x, key) == val and not x.fixo]

    def select(self, ids: list[str]) -> None:
        sel = set(ids)
        for i, o in self.objs.items():
            o.selecionado = i in sel

    def selected(self) -> list[Obj]:
        return [o for o in self.objs.values() if o.selecionado and o.visivel]

    def clear_selection(self) -> None:
        self.select([])

    def find(self, query: str) -> list[Obj]:
        q = norm(query)
        if not q:
            return []
        exact = [o for o in self.objs.values() if norm(o.nome) == q or norm(o.grupo) == q]
        if exact:
            return exact
        words = q.split()
        cont = [o for o in self.objs.values() if all(w in norm(o.nome) or w in norm(o.grupo) for w in words)]
        if cont:
            return cont
        import difflib
        names = {norm(o.nome): o for o in self.objs.values()}
        best = difflib.get_close_matches(q, list(names), n=1, cutoff=0.72)
        return [names[best[0]]] if best else []

    def pickable(self) -> list[Obj]:
        return [o for o in self.objs.values() if o.visivel and not o.fixo and o.kind in ("mesh", "particles")]

    # ── animação ────────────────────────────────────────────────────────────
    def tick(self, dt: float) -> None:
        dt = dt * self.time_scale
        self.t += dt
        t = self.t
        for o in self.objs.values():
            a = o.anim
            o.pulso = 1.0
            if o.kind == "particles":
                self._tick_particles(o, dt)
            if not a:
                continue
            tp = a.get("tipo")
            try:
                if tp == "orbita" and not o.user_moved:
                    c = a.get("centro", [0, 0, 0])
                    cp = self.objs[c].pos if isinstance(c, str) and c in self.objs else _vec(c, (0, 0, 0))
                    ang = math.radians(float(a.get("fase", 0)) + 360.0 * t / max(0.1, float(a.get("periodo", 20))))
                    r = float(a.get("raio", 3))
                    p = np.array([r * math.cos(ang), 0.0, r * math.sin(ang)])
                    inc = math.radians(float(a.get("inclinacao", 0)))
                    p = np.array([p[0], p[2] * math.sin(inc), p[2] * math.cos(inc)]) if inc else p
                    o.pos = cp + p
                    o.base_pos = o.pos
                    if a.get("giro") and not o.user_moved:          # rotação sobre o próprio eixo (graus/s)
                        o.rot[1] = (float(a["giro"]) * t) % 360.0
                elif tp == "gira":
                    ax = {"x": 0, "y": 1, "z": 2}.get(str(a.get("eixo", "y")).lower(), 1)
                    o.rot[ax] = (float(a.get("fase", 0)) + float(a.get("vel", 30)) * t) % 360.0
                elif tp == "oscila" and not o.user_moved:
                    ax = {"x": 0, "y": 1, "z": 2}.get(str(a.get("eixo", "y")).lower(), 1)
                    d = np.zeros(3)
                    d[ax] = float(a.get("amp", 0.5)) * math.sin(2 * math.pi * t / max(0.05, float(a.get("periodo", 2)))
                                                                 + math.radians(float(a.get("fase", 0))))
                    o.pos = o.base_pos + d
                elif tp == "pulsa":
                    o.pulso = 1.0 + float(a.get("amp", 0.1)) * math.sin(2 * math.pi * t / max(0.1, float(a.get("periodo", 2)))
                                                                    + math.radians(float(a.get("fase", 0))))
                elif tp == "caminho" and not o.user_moved:
                    pts = np.array(a.get("pontos") or [[0, 0, 0]], float)
                    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1) if len(pts) > 1 else np.array([1.0])
                    total = float(seg.sum()) or 1.0
                    s = (float(a.get("fase", 0)) + float(a.get("vel", 1)) * t) % total if a.get("loop", True) \
                        else min(total, float(a.get("vel", 1)) * t)
                    k = int(np.searchsorted(np.cumsum(seg), s, side="right"))
                    k = min(k, len(seg) - 1)
                    base = float(np.cumsum(seg)[k - 1]) if k > 0 else 0.0
                    f = (s - base) / max(1e-9, float(seg[k]))
                    o.pos = pts[k] + (pts[min(k + 1, len(pts) - 1)] - pts[k]) * f
                    o.base_pos = o.pos
                    if a.get("orientar", True) and len(pts) > 1:
                        d = pts[min(k + 1, len(pts) - 1)] - pts[k]
                        o.rot[1] = math.degrees(math.atan2(d[0], d[2]))
                elif tp == "manivela":
                    self._tick_crank(o, a, t)
            except Exception:
                o.anim = None            # animação quebrada não derruba a cena

    def _tick_crank(self, o: Obj, a: dict, t: float) -> None:
        th = math.radians(float(a.get("theta0", 0)) + float(a.get("vel", 180)) * t)
        r, L = float(a["r"]), float(a["L"])
        x0, y0, z0 = (float(v) for v in a["base"])
        pin = np.array([x0 + r * math.sin(th), y0 + r * math.cos(th), z0])
        pis = np.array([x0, y0 + r * math.cos(th) + math.sqrt(max(0.0, L * L - (r * math.sin(th)) ** 2)), z0])
        parte = a.get("parte")
        if parte == "pistao":
            o.pos = pis
        elif parte == "pino":
            o.pos = pin
        elif parte == "biela":
            d = pis - pin
            o.pos = (pis + pin) / 2
            o.rot[2] = math.degrees(math.atan2(-d[0], d[1]))
        elif parte == "manivela":
            d = pin - np.array([x0, y0, z0])
            o.pos = np.array([x0, y0, z0]) + d / 2
            o.rot[2] = math.degrees(math.atan2(-d[0], d[1]))
        o.base_pos = o.pos

    def _tick_particles(self, o: Obj, dt: float) -> None:
        f = o.forma
        n = int(min(float(f.get("n", 150)), 1500))
        rng = np.random.default_rng(sum(ord(c) * (i + 1) for i, c in enumerate(o.id)) % (2 ** 32))
        if o.pstate is None or len(o.pstate["p"]) != n:
            area = _vec(f.get("area", [1, 0.1, 1]), (1, 0.1, 1))
            life = float(f.get("vida", 3.0))
            p0 = (rng.random((n, 3)) - 0.5) * area
            if f.get("anel"):                      # distribuição em anel no plano XZ
                r0, r1 = (float(v) for v in f["anel"][:2])
                ang = rng.random(n) * 2 * math.pi
                rr = r0 + (r1 - r0) * rng.random(n)
                p0[:, 0], p0[:, 2] = rr * np.cos(ang), rr * np.sin(ang)
            o.pstate = {"p": p0, "age": rng.random(n) * life, "rng": rng}
        s = o.pstate
        if f.get("estatica"):
            return
        vel = _vec(f.get("vel", [0, 1, 0]), (0, 1, 0))
        disp = float(f.get("dispersao", 0.3))
        grav = float(f.get("gravidade", 0.0))
        life = float(f.get("vida", 3.0))
        s["age"] += dt
        s["p"] += (vel + (s["rng"].random((n, 3)) - 0.5) * disp) * dt
        s["p"][:, 1] -= grav * dt * s["age"]
        dead = s["age"] > life
        k = int(dead.sum())
        if k:
            area = _vec(f.get("area", [1, 0.1, 1]), (1, 0.1, 1))
            s["p"][dead] = (s["rng"].random((k, 3)) - 0.5) * area
            s["age"][dead] = 0.0

    # ── geometria empacotada (render vetorizado) ────────────────────────────
    def _mesh(self, forma: dict, seg_mult: float):
        key = (json.dumps(forma, sort_keys=True, default=str), round(seg_mult, 2))
        m = self._mesh_cache.get(key)
        if m is None:
            m = primitives.build(forma, seg_mult)
            self._mesh_cache[key] = m
            if len(self._mesh_cache) > 400:
                self._mesh_cache.pop(next(iter(self._mesh_cache)))
        return m

    def pack(self, seg_mult: float = 1.0):
        key = (self.rev, round(seg_mult, 2))
        if self._pack is not None and self._pack_key == key:
            return self._pack
        objs, Vs, Fs, vobj, fobj, floc, dbl = [], [], [], [], [], [], []
        off = 0
        for o in self.objs.values():
            if o.kind != "mesh" or not o.visivel:
                continue
            try:
                V, F, d = self._mesh(o.forma, seg_mult)
            except Exception:
                o.visivel = False
                o.props["erro"] = "forma inválida"
                continue
            idx = len(objs)
            objs.append(o)
            Vs.append(V)
            Fs.append(F + off)
            vobj.append(np.full(len(V), idx))
            fobj.append(np.full(len(F), idx))
            floc.append(np.arange(len(F)))
            dbl.append(np.full(len(F), d))
            off += len(V)
        if objs:
            self._pack = {"objs": objs, "V": np.concatenate(Vs), "F": np.concatenate(Fs), "vobj": np.concatenate(vobj),
                          "fobj": np.concatenate(fobj), "floc": np.concatenate(floc), "dbl": np.concatenate(dbl)}
        else:
            self._pack = {"objs": [], "V": np.zeros((0, 3)), "F": np.zeros((0, 4), int), "vobj": np.zeros(0, int),
                          "fobj": np.zeros(0, int), "floc": np.zeros(0, int), "dbl": np.zeros(0, bool)}
        self._pack_key = key
        return self._pack

    def bounds_radius(self) -> float:
        if self._br is not None and self._br_rev == self.rev:
            return self._br
        self._br = self._bounds()
        self._br_rev = self.rev
        return self._br

    def _bounds(self) -> float:
        r = 1.0
        for o in self.objs.values():
            if not o.visivel:
                continue
            r = max(r, float(np.linalg.norm(o.pos)) + (0 if o.fixo else o.radius()))
        return r
