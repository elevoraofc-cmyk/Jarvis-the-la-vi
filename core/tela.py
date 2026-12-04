"""core/tela.py — o Jarvis enxerga a sua tela quando precisa (v23).

POR QUE EXISTE
    O screen_process antigo reduz a tela para 1280×720 antes de olhar: texto pequeno vira borrão ("ler o que está
    escrito" falhava). Aqui a captura é em alta resolução (até 2000 px) e pode ser só a JANELA ativa (letra maior,
    menos ruído). Captura leva ~0,05 s: não precisa "streaming" de tela — olhar na hora é igual a "sempre ver", sem
    gastar cota nem pesar na voz.

O QUE FAZ
    ler(regiao, pergunta)   lê o texto da tela / responde uma pergunta sobre o que está nela
    pular_anuncio()         acha o botão "Pular anúncio" do YouTube e clica (espera ficar pulável, se preciso)
    auto_anuncio(on/off)    modo automático: só olha quando o YouTube está na frente e você não está mexendo no mouse
    contexto()              qual app/janela está na frente

PRIVACIDADE
    • só captura quando você pede (ou no modo automático de anúncios, e só com o YouTube na frente);
    • janela com banco/senha/pagamento: recusa, a não ser que você diga "pode ler mesmo assim";
    • a imagem vai ao Gemini só para responder ao pedido e não é guardada em disco.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
from pathlib import Path

from core import autonomy

BASE_DIR = Path(__file__).resolve().parent.parent
_CFG = BASE_DIR / "memory" / "tela_config.json"

NAVEGADORES = {"opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "vivaldi.exe"}
SENSIVEIS = ("banco", "bank", "nubank", "itaú", "itau", "bradesco", "santander", "caixa econ", "senha", "password", "bitwarden",
             "1password", "keepass", "lastpass", "paypal", "pix", "cartão", "cartao", "mercado pago", "pagamento", "checkout",
             "entrar na conta", "sign in", "fazer login", "faça login", "2fa", "código de verificação")

MAX_VISOES_POR_HORA = 240
_lock = threading.RLock()
_estado = {"thread": None, "visoes": [], "ultima_visao": 0.0, "puladas": 0}


# ───────────────────────── config ─────────────────────────
def _cfg() -> dict:
    try:
        d = json.loads(_CFG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _salvar_cfg(**kv) -> None:
    try:
        with _lock:
            d = _cfg()
            d.update(kv)
            _CFG.parent.mkdir(parents=True, exist_ok=True)
            _CFG.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


# ───────────────────────── Windows: janela ativa ─────────────────────────
def janela_ativa() -> dict | None:
    """{'proc','title','rect':(l,t,r,b)} da janela em primeiro plano (px físicos), ou None."""
    try:
        import ctypes
        from ctypes import wintypes
        import psutil
        u = ctypes.windll.user32
        fn = u.SetThreadDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_void_p
        antigo = None
        try: antigo = fn(ctypes.c_void_p(-4))
        except Exception: pass
        try:
            hwnd = u.GetForegroundWindow()
            if not hwnd: return None
            n = u.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            pid = wintypes.DWORD(); u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            r = wintypes.RECT()
            if not u.GetWindowRect(hwnd, ctypes.byref(r)): return None
            proc = psutil.Process(pid.value).name.lower()
            return {"proc": proc, "title": buf.value, "rect": (r.left, r.top, r.right, r.bottom)}
        finally:
            if antigo:
                try: fn(antigo)
                except Exception: pass
    except Exception:
        return None

def parado_ha() -> float:
    """Segundos desde a última vez que você mexeu no mouse/teclado."""
    try:
        import ctypes

        class LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        li = LII()
        li.cbSize = ctypes.sizeof(li)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
        return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0
    except Exception:
        return 999.0


def e_jarvis(jan: dict | None) -> bool:
    """A janela da frente é o próprio Jarvis (HUD)? Aí 'a janela' não é o que o usuário quer ver."""
    return bool(jan) and jan["proc"] in ("python.exe", "pythonw.exe", "jarvis.exe") and "jarvis" in jan["title"].lower()


def sensivel(titulo: str) -> bool:
    t = (titulo or "").lower()
    return any(w in t for w in SENSIVEIS)


def e_youtube(jan: dict | None) -> bool:
    if not jan:
        return False
    return "youtube" in jan["title"].lower() or (jan["proc"] in NAVEGADORES and "youtu" in jan["title"].lower())


# ───────────────────────── captura ─────────────────────────
def _monitor_da_janela(jan, mons):
    if jan and jan.get("rect"):
        cx, cy = (jan["rect"][0] + jan["rect"][2]) // 2, (jan["rect"][1] + jan["rect"][3]) // 2
        for m in mons:
            if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                return m
    return mons[0]


def capturar(regiao: str = "tudo", lado_max: int = 2000, qualidade: int = 85):
    """-> (jpeg_bytes, (w, h), monitor_box). regiao: tudo | janela | esquerda | direita | topo | base."""
    import mss
    from PIL import Image
    jan = janela_ativa()
    with mss.mss() as sct:
        todos = list(sct.monitors or [])
        mons = todos[1:] if len(todos) > 1 else (todos[:1] or [])
        if not mons: raise RuntimeError("O Windows não retornou nenhum monitor para captura.")
        mon = _monitor_da_janela(jan, mons)
        box = dict(left=mon["left"], top=mon["top"], width=mon["width"], height=mon["height"])
        r = (regiao or "tudo").lower()
        if r == "janela" and jan and jan.get("rect") and not e_jarvis(jan):
            l, t, rr, b = jan["rect"]
            l, t = max(l, mon["left"]), max(t, mon["top"])
            rr, b = min(rr, mon["left"] + mon["width"]), min(b, mon["top"] + mon["height"])
            if rr - l > 80 and b - t > 80: box = dict(left=l, top=t, width=rr-l, height=b-t)
        elif r in ("esquerda", "direita"):
            w2 = mon["width"] // 2
            box = dict(left=mon["left"] + (0 if r == "esquerda" else w2), top=mon["top"], width=w2, height=mon["height"])
        elif r in ("topo", "base"):
            h2 = mon["height"] // 2
            box = dict(left=mon["left"], top=mon["top"] + (0 if r == "topo" else h2), width=mon["width"], height=h2)
        if box["width"] <= 0 or box["height"] <= 0: raise RuntimeError(f"Área de captura inválida: {box}")
        shot = sct.grab(box)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if max(img.size) > lado_max: img.thumbnail((lado_max, lado_max), Image.LANCZOS)
    out = io.BytesIO(); img.save(out, "JPEG", quality=qualidade)
    data = out.getvalue()
    if not data.startswith(b"\xff\xd8") or len(data) < 100: raise RuntimeError("A captura não gerou uma imagem JPEG válida.")
    return data, img.size, mon

def _vision(jpeg: bytes, prompt: str, rapido: bool = False, timeout_ms: int = 30_000) -> str:
    """Analisa imagem no Gemini; se um tier falhar, tenta o outro e preserva erros úteis."""
    from google.genai import types as gtypes
    from core import gemini
    if not jpeg or not isinstance(jpeg, (bytes, bytearray)): raise ValueError("Imagem da tela vazia ou em formato inválido.")
    part = gtypes.Part.from_bytes(data=bytes(jpeg), mime_type="image/jpeg")
    tiers = [gemini.FAST, gemini.SMART] if rapido else [gemini.SMART, gemini.FAST]
    erros = []
    for tier in tiers:
        try:
            r = gemini.call([part, prompt], tier=tier, timeout_ms=timeout_ms)
            texto = (getattr(r, "text", "") or "").strip() if r else ""
            if texto: return texto
            erros.append(f"{tier}: resposta vazia")
        except Exception as e:
            erros.append(f"{tier}: {type(e).__name__}: {e}")
    raise RuntimeError("Falha nos modelos de visão do Gemini — " + " | ".join(erros[-2:]))

def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", re.sub(r"```(?:json)?", "", texto or ""), re.S)
    return json.loads(m.group(0)) if m else {}


# ───────────────────────── ler a tela ─────────────────────────
_P_LER = ("Transcribe ALL the readable text visible in this screenshot, in natural reading order, keeping its structure "
          "(titles, lists, tables as lines). Do not describe the image and do not add comments. Keep the original language. "
          "If part is unreadable, write [ilegível]. If there is almost no text, briefly say what is on screen instead.")
_P_PERG = ("Look at this screenshot and answer the user's request using ONLY what is visible. Be precise and brief, in "
           "Brazilian Portuguese. If the answer is not on the screen, say so.\n\nREQUEST: {p}")


def ler(regiao: str = "tudo", pergunta: str = "", forcar: bool = False) -> str:
    if autonomy.is_halted():
        return "Estou com a autonomia parada; diga 'retomar' para eu voltar a olhar a tela."
    jan = janela_ativa()
    if jan and sensivel(jan["title"]) and not forcar:
        return ("Tem uma janela que parece de banco, senha ou pagamento na frente. Por segurança não li a tela. "
                "Se quiser mesmo, diga 'pode ler mesmo assim'.")
    try:
        jpeg, (w, h), _ = capturar(regiao if regiao in ("janela", "esquerda", "direita", "topo", "base") else "tudo")
    except Exception as e:                          # noqa: BLE001
        return f"Não consegui capturar a tela: {e}"
    prompt = _P_PERG.format(p=pergunta) if pergunta else _P_LER
    try:
        texto = _vision(jpeg, prompt)
    except Exception as e:                          # noqa: BLE001
        return f"Não consegui analisar a tela agora: {e}"
    autonomy.audit("tela_ler", (jan or {}).get("proc", "?") + (" (forçado)" if forcar else ""), f"{w}x{h}")
    if not texto:
        return "Olhei a tela mas não consegui tirar nada dela agora. Tente de novo em instantes."
    cab = f"[Tela: {(jan or {}).get('proc', 'janela')}] " if jan else ""
    if len(texto) > 3500:
        texto = texto[:3500] + "\n[...texto cortado; ofereça ler o resto se o usuário quiser]"
    return cab + texto


def contexto() -> str:
    jan = janela_ativa()
    if not jan:
        return "Não consegui ver qual janela está na frente."
    if sensivel(jan["title"]):
        return f"Está em {jan['proc'].replace('.exe', '')} (janela sensível, não vou detalhar)."
    return f"Está em {jan['proc'].replace('.exe', '')}: {jan['title'][:90]}."


# ───────────────────────── anúncios do YouTube ─────────────────────────
_P_ANUNCIO = ("This is a screenshot of a computer screen. Is a YouTube VIDEO AD playing right now (signs: an 'Ad'/'Anúncio'/"
              "'Sponsored' badge, 'Anúncio 1 de 2', a yellow progress bar, an advertiser link)? Is there a visible button to skip it "
              "('Skip'/'Skip ad'/'Pular'/'Pular anúncio' — NOT 'skip intro', NOT 'skip sign in', NOT a normal video control)?\n"
              "Reply ONLY JSON: {\"anuncio\": true|false, \"botao_pular\": true|false, "
              "\"box\": [ymin, xmin, ymax, xmax] of the skip button normalised 0-1000, or null, "
              "\"segundos\": seconds left until it can be skipped / until the ad ends, or null}")


def _analisar_anuncio() -> dict:
    jpeg, (w, h), mon = capturar("tudo", lado_max=1600, qualidade=80)
    with _lock:
        _estado["visoes"] = [t for t in _estado["visoes"] if time.time() - t < 3600] + [time.time()]
        _estado["ultima_visao"] = time.monotonic()
    try:
        d = _json(_vision(jpeg, _P_ANUNCIO, rapido=True, timeout_ms=20_000))
    except Exception:
        d = {}
    d["_mon"] = mon
    return d


def alvo_do_clique(box, mon: dict, tela_principal: tuple | None = None) -> tuple[int, int] | None:
    """box = [ymin,xmin,ymax,xmax] (0–1000) -> (x, y) em pixels. Monitor principal usa o tamanho do pyautogui."""
    try:
        ymin, xmin, ymax, xmax = [float(v) for v in box]
    except Exception:
        return None
    if not (0 <= xmin < xmax <= 1000 and 0 <= ymin < ymax <= 1000) or (xmax - xmin) > 500 or (ymax - ymin) > 300:
        return None                                  # caixa absurda (não é um botão): não clica
    fx, fy = (xmin + xmax) / 2000.0, (ymin + ymax) / 2000.0
    if mon.get("left", 0) == 0 and mon.get("top", 0) == 0 and tela_principal:
        return int(fx * tela_principal[0]), int(fy * tela_principal[1])
    return int(mon["left"] + fx * mon["width"]), int(mon["top"] + fy * mon["height"])


def _clicar(x: int, y: int) -> None:
    import pyautogui
    ox, oy = pyautogui.position()
    pyautogui.click(x, y)
    time.sleep(0.15)
    pyautogui.moveTo(ox, oy)                         # devolve o mouse onde você estava


def _tamanho_tela() -> tuple | None:
    try:
        import pyautogui
        s = pyautogui.size()
        return int(s[0]), int(s[1])
    except Exception:
        return None


def _tentar_pular(d: dict) -> bool:
    if not (d.get("botao_pular") and d.get("box")):
        return False
    alvo = alvo_do_clique(d["box"], d["_mon"], _tamanho_tela())
    if not alvo:
        return False
    _clicar(*alvo)
    with _lock:
        _estado["puladas"] += 1
        _salvar_cfg(puladas=_cfg().get("puladas", 0) + 1)
    autonomy.audit("tela_pular_anuncio", f"clique {alvo}", "ok")
    return True


def pular_anuncio(espera: float = 12.0) -> str:
    if autonomy.is_halted():
        return "Estou com a autonomia parada; diga 'retomar' primeiro."
    if not autonomy.check("midia", "pular anuncio").allowed:
        return "Não posso mexer no mouse agora."
    jan = janela_ativa()
    if jan and not e_youtube(jan) and not e_jarvis(jan):
        return "A janela da frente não parece ser o YouTube. Abra o vídeo e peça de novo."
    fim = time.monotonic() + max(0.0, espera)
    ultimo = {}
    while True:
        try:
            d = _analisar_anuncio()
        except Exception as e:                      # noqa: BLE001
            return f"Não consegui olhar a tela agora: {e}"
        ultimo = d
        if not d.get("anuncio") and not d.get("botao_pular"):
            return "Não vi nenhum anúncio na tela agora."
        if _tentar_pular(d):
            time.sleep(1.2)
            try:
                depois = _analisar_anuncio()
            except Exception:
                return "Cliquei em pular o anúncio."
            if depois.get("botao_pular") and depois.get("anuncio"):
                return "Cliquei no botão, mas o anúncio continua. Pode ser outro anúncio em sequência; quer que eu tente de novo?"
            return "Pronto, pulei o anúncio."
        if time.monotonic() >= fim:
            break
        time.sleep(min(1.5, max(0.2, fim - time.monotonic())))
    seg = ultimo.get("segundos")
    return ("Tem um anúncio, mas ele não dá para pular" + (f" (faltam uns {int(seg)} segundos)." if isinstance(seg, (int, float)) else ".")
            + " Posso ficar de olho e pular quando o botão aparecer, se você ligar o modo automático.")


# ───────────────────────── modo automático ─────────────────────────
def barra_amarela(rgb) -> bool:
    """Pré-filtro BARATO (numpy, sem IA): a barra de progresso de anúncio do YouTube é amarela (#FFCC00)."""
    import numpy as np
    a = np.asarray(rgb)
    if a.ndim != 3 or a.shape[1] < 100:
        return False
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    amarelo = (r > 225) & (g > 175) & (g < 230) & (b < 70)
    return bool((amarelo.sum(axis=1) >= a.shape[1] * 0.12).any())


def _pista_local() -> bool:
    try:
        jpeg, _, _ = capturar("tudo", lado_max=640, qualidade=60)
        from PIL import Image
        return barra_amarela(Image.open(io.BytesIO(jpeg)).convert("RGB"))
    except Exception:
        return False


def passo_auto() -> str:
    """Um ciclo do modo automático. Devolve o que fez (para teste e log)."""
    if autonomy.is_halted():
        return "parado"
    jan = janela_ativa()
    if not e_youtube(jan) or sensivel(jan["title"]):
        return "fora do youtube"
    if parado_ha() < 1.5:
        return "você está usando o mouse"
    with _lock:
        _estado["visoes"] = [t for t in _estado["visoes"] if time.time() - t < 3600]
        if len(_estado["visoes"]) >= MAX_VISOES_POR_HORA:
            return "limite por hora"
    pista = _pista_local()
    if not pista and time.monotonic() - _estado["ultima_visao"] < 20:
        return "sem pista"
    try:
        d = _analisar_anuncio()
    except Exception:
        return "falha ao olhar"
    return "pulou" if _tentar_pular(d) else ("anúncio sem botão" if d.get("anuncio") else "sem anúncio")


def _loop_auto() -> None:
    while _cfg().get("auto_anuncio"):
        try:
            passo_auto()
        except Exception as e:                      # noqa: BLE001
            print(f"[Tela] auto-anúncio: {e}")
        time.sleep(2.5)
    with _lock:
        _estado["thread"] = None


def auto_anuncio(valor: str = "status") -> str:
    v = (valor or "status").lower().strip()
    if v in ("ligar", "ligado", "on", "sim", "ativar"):
        _salvar_cfg(auto_anuncio=True)
        iniciar_auto_se_ligado()
        return "Ligado. Quando o YouTube estiver na frente e você não estiver mexendo no mouse, eu pulo os anúncios sozinho."
    if v in ("desligar", "desligado", "off", "nao", "não", "desativar"):
        _salvar_cfg(auto_anuncio=False)
        return "Desligado. Não pulo mais anúncios sozinho."
    n = _cfg().get("puladas", 0)
    return f"Modo automático de anúncios: {'ligado' if _cfg().get('auto_anuncio') else 'desligado'}. Anúncios pulados até hoje: {n}."


def iniciar_auto_se_ligado() -> None:
    with _lock:
        if _cfg().get("auto_anuncio") and not (_estado["thread"] and _estado["thread"].is_alive()):
            t = threading.Thread(target=_loop_auto, name="jarvis-auto-anuncio", daemon=True)
            _estado["thread"] = t
            t.start()
