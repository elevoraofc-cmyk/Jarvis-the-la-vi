"""core/convivio.py — o Jarvis percebe quem entra e sai do quarto (v22).

NÃO MEXE NA VOZ NEM NAS RESPOSTAS. Este módulo só olha a câmera e, quando há motivo, usa o mesmo canal
que o Jarvis já usa para falar por iniciativa própria (plugin_say). O jeito de falar continua sendo dele.

O QUE FAZ
  1. Você diz "vou na academia" -> o modelo chama convivio(avisar_saida). O Jarvis anota.
  2. Você sai. Sem rosto do dono na câmera por ~90 s => "ausente".
  3. Você volta e senta (rosto firme por ~3 s) => ele puxa conversa ANTES de você falar e pergunta como foi.
     Se você saiu SEM avisar, ele não fala nada (padrão; dá para mudar).
  4. "Jarvis, essa é minha mãe, a Lu" -> ele memoriza o rosto dela e o nome. Depois, quando ela entra
     (ou volta depois de umas horas), ele a cumprimenta pelo nome. Pai, irmão etc. igual.

PRIVACIDADE (tudo local, nada vai para a nuvem)
  • Guarda só o VETOR matemático do rosto (128 números), nunca foto. Não dá para reconstruir a imagem.
  • Pessoa nova só é cadastrada quando VOCÊ apresenta; ele avisa a pessoa que guardou e que ela pode
    pedir para esquecer ("esquece a Lu").
  • Rosto desconhecido: ele não diz nada, não anota nada, não guarda nada.
  • Fica em memory/convivio.json + memory/convivio_rostos.npz. Apagar = apagar esses 2 arquivos.

Reaproveita os modelos YuNet + SFace que o core/face_id.py já usa, mas NÃO usa a trava de voz.
"""
from __future__ import annotations

import json
import threading
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
_JSON = BASE_DIR / "memory" / "convivio.json"
_NPZ = BASE_DIR / "memory" / "convivio_rostos.npz"
_OLD_PROFILE = BASE_DIR / "config" / "face_profile.npz"      # perfil do dono do face_id antigo (se existir)

MATCH_MIN = 0.42          # mesmo rigor do face_id.py (para as outras pessoas)
DONO_MIN = 0.38           # o dono é o rosto que mais aparece: limiar um pouco menor (OpenCV indica ~0.363)
MATCH_MARGIN = 0.04       # vencedor precisa abrir vantagem sobre o segundo (evita confundir irmãos)
LEARN_MIN = 0.58          # só aprende sozinho com rosto bem certo (outras pessoas)
LEARN_MIN_DONO = 0.50     # o dono aprende luz/ângulos novos com mais facilidade
MAX_SAMPLES = 30
ANCHOR = 12               # as primeiras leituras (da apresentação) NUNCA são substituídas pelo aprendizado passivo
QUEM_ENTRAR_S = 3.0       # quem aparece na frente da câmera vira "quem fala" depois de 3 s...
QUEM_SAIR_DONO_S = 6.0    # ...mas para tirar o dono dessa posição ele precisa sumir por 6 s
QUEM_SEM_ROSTO_S = 15.0   # câmera sem ninguém por 15 s: volta a assumir que é o dono
QUEM_REENVIO_S = 180.0    # reenvia a nota (a sessão de voz pode ter reconectado)
FRASE_APRESENTE_SE = "Quem é você? Não te conheço no meu sistema, pode se apresentar, por favor?"
STABLE_READS, STABLE_SPAN = 3, 2.0      # visitas: 3 leituras em ≥2 s = "firme", não um rosto de passagem
STABLE_DONO = (2, 1.0)                  # você: 2 leituras em ≥1 s (sentou) — mais rápido para puxar conversa
CFG_DEFAULT = {
    "ativo": True,
    "ausente_apos_s": 40,                # sem ver o dono por isso = saiu
    "min_ausencia_s": 45,                # volta só conta se ficou fora pelo menos isso
    "silencio": "23:00-07:00",           # não cumprimenta OUTRAS pessoas nesse horário
    "horas_entre_saudacoes": 4,
    "saudar_volta_sem_aviso": False,     # voltou SEM ter avisado "já volto": silêncio (só a saudação da 1ª vez do dia)
    "saudar_primeira_vez_do_dia": True,  # 1ª vez que te vê no dia: "E aí, tudo bem? Dormiu bem?"
    "uma_vez_por_dia": True,             # cada pessoa conhecida é cumprimentada 1 vez por dia
    "virada_do_dia": "04:00",            # o "dia" novo começa às 4h (ele fica ligado 24 h: meia-noite não conta)
    "dono_cedo": "05:30",                # não te cumprimenta antes disso (você pode estar dormindo à vista da câmera)
    "aviso_valido_horas": 12,
    "versao_cfg": 3,
    "identificar_quem_fala": True,       # câmera define com quem ele está falando (você, alguém conhecido, desconhecido)
    "nota_silenciosa": True,             # a nota vai como contexto, sem ele falar nada
    "religar_camera": True,              # modo 24 h: se a câmera cair, ele tenta religar sozinho
}
_CFG_V2_RESET = ("ausente_apos_s", "min_ausencia_s", "saudar_volta_sem_aviso")   # regras que mudaram da v2 em diante


def _slug(nome: str) -> str:
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    return "".join(c if c.isalnum() else "_" for c in s).strip("_")[:30] or "pessoa"


class Convivio:
    def __init__(self, say=None, can_speak=None, read_faces=None, json_path=None, npz_path=None):
        self._json = Path(json_path) if json_path else _JSON
        self._npz = Path(npz_path) if npz_path else _NPZ
        self._say = say or (lambda t: None)
        self._can_speak = can_speak or (lambda: True)
        self.why_not = lambda: "ocupado"
        self.is_muted = lambda: False          # preenchido pelo start(): Jarvis no mudo (F4) = nada de falar
        self._sig_backup = None                # quem existia no último backup
        self._sem_camera_desde = None          # modo 24 h: desde quando a câmera está sem imagem
        self._ultimo_religar, self._tent_religar, self._religando = -1e9, 0, False
        self._religar = None                   # preenchido pelo start(): tenta ligar a câmera de novo
        self._executar = lambda fn: threading.Thread(target=fn, daemon=True, name="jarvis-religar-camera").start()
        self._note = None                      # preenchido pelo start(): envia contexto silencioso ao modelo
        self._quem = ("dono", None)            # com quem o Jarvis acha que fala agora
        self._cand = (None, 0.0)               # candidato a novo "quem fala" e desde quando
        self._quem_envio = 0.0
        self._sem_rosto_desde = None
        self.read_faces = read_faces or self._real_read_faces
        self._lock = threading.RLock()
        self._hist: dict = defaultdict(lambda: deque(maxlen=12))
        self._pend: list = []
        self._st = {"estado": "desconhecido", "saida_mono": 0.0, "saida_wall": None}
        self._ultimo_dono = time.monotonic()
        self._desconhecidos = 0
        self.meta = {"pessoas": {}, "cfg": dict(CFG_DEFAULT), "aviso": None, "saudacoes": {}, "dia_dono": ""}
        self.emb: dict = {}
        self._carregar()

    # ── registro (para eu e você vermos o que ele está pensando) ───────────────
    def _log(self, msg: str) -> None:
        linha = f"{datetime.now():%d/%m %H:%M:%S}  {msg}"
        print("[Convívio] " + msg)
        try:
            f = self._json.with_name("convivio_log.txt")
            f.parent.mkdir(parents=True, exist_ok=True)
            if f.exists() and f.stat().st_size > 60_000:
                f.write_text("\n".join(f.read_text(encoding="utf-8").splitlines()[-150:]) + "\n", encoding="utf-8")
            with f.open("a", encoding="utf-8") as fh:
                fh.write(linha + "\n")
        except Exception:
            pass

    def _heartbeat(self, now: float, dono_visto: bool, n_faces: int) -> None:
        """1 linha por minuto: prova de que os olhos estão funcionando e o que enxergam."""
        if now - getattr(self, "_hb", -999) < 60:
            return
        self._hb = now
        self._log(f"olhos ok · estado={self._st['estado']} · rostos no quadro={n_faces} · dono visto agora={'sim' if dono_visto else 'não'} "
                  f"· dono cadastrado={'sim' if 'dono' in self.emb else 'NÃO (diga: Jarvis, me conheça)'}")

    def ultimos_logs(self, n: int = 12) -> str:
        try:
            return "\n".join((self._json.with_name("convivio_log.txt")).read_text(encoding="utf-8").splitlines()[-n:])
        except Exception:
            return "Sem registros ainda."

    # ── disco ─────────────────────────────────────────────────────────────────
    def _carregar(self) -> None:
        try:
            d = json.loads(self._json.read_text(encoding="utf-8"))
            self.meta.update({k: d[k] for k in ("pessoas", "aviso", "saudacoes", "dia_dono") if k in d})
            salvo = d.get("cfg", {})
            self.meta["cfg"] = {**CFG_DEFAULT, **salvo}
            if salvo.get("versao_cfg", 1) < CFG_DEFAULT["versao_cfg"]:   # migra regras antigas (90 s / 3 min / mudo)
                for k in _CFG_V2_RESET:
                    self.meta["cfg"][k] = CFG_DEFAULT[k]
                self.meta["cfg"]["versao_cfg"] = CFG_DEFAULT["versao_cfg"]
        except Exception:
            erro_json = self._json.exists()            # existe mas está ilegível = corrompido
        else:
            erro_json = False
        try:
            z = np.load(self._npz, allow_pickle=False)
            self.emb = {k: np.asarray(z[k], dtype=np.float32).reshape(-1, 128) for k in z.files}
            erro_npz = False
        except Exception:
            self.emb = {}
            erro_npz = self._npz.exists()
        pessoas_sem_rosto = [k for k in self.meta["pessoas"] if k not in self.emb]
        sumiu = (not self._json.exists() or not self._npz.exists())
        if (erro_json or erro_npz or pessoas_sem_rosto or sumiu) and self._restaurar_backup():
            pass
        if "dono" not in self.emb and _OLD_PROFILE.exists():       # reaproveita cadastro antigo, se houver
            try:
                v = np.asarray(np.load(_OLD_PROFILE, allow_pickle=False)["embedding"], dtype=np.float32).reshape(1, -1)
                if v.shape[1] == 128:
                    self.emb["dono"] = v / max(float(np.linalg.norm(v)), 1e-8)
            except Exception:
                pass

    def _backup_diario(self) -> None:
        """1 cópia por dia (30 dias). Nunca apaga o arquivo principal."""
        try:
            pasta = self._json.parent / "convivio_backups"
            pasta.mkdir(parents=True, exist_ok=True)
            hoje = datetime.now().strftime("%Y%m%d")
            j, z = pasta / f"convivio_{hoje}.json", pasta / f"convivio_{hoje}.npz"
            sig = (tuple(sorted(self.meta["pessoas"])), tuple(sorted(self.emb)))
            mudou = sig != self._sig_backup                    # alguém novo (ou removido): backup NA HORA
            velho = (not j.exists()) or (time.time() - j.stat().st_mtime > 600)   # senão, a cada 10 min
            if (mudou or velho) and self._json.exists() and self._npz.exists():
                import shutil
                shutil.copy2(self._json, j)
                shutil.copy2(self._npz, z)
                self._sig_backup = sig
                for antigo in sorted(pasta.glob("convivio_*.json"))[:-30]:
                    antigo.unlink(missing_ok=True)
                    antigo.with_suffix(".npz").unlink(missing_ok=True)
        except Exception as e:                   # noqa: BLE001
            print(f"[Convívio] backup falhou: {e}")

    def _purgar_backups(self, pid: str | None = None) -> None:
        """Quem pede para ser esquecido some TAMBÉM dos backups (senão voltaria numa restauração)."""
        try:
            pasta = self._json.parent / "convivio_backups"
            if not pasta.exists():
                return
            if pid is None:
                import shutil
                shutil.rmtree(pasta, ignore_errors=True)
                return
            for j in pasta.glob("convivio_*.json"):
                z = j.with_suffix(".npz")
                try:
                    d = json.loads(j.read_text(encoding="utf-8"))
                    d.get("pessoas", {}).pop(pid, None)
                    d.get("saudacoes", {}).pop(pid, None)
                    zz = np.load(z, allow_pickle=False)
                    arrs = {k: zz[k] for k in zz.files if k != pid}
                    j.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
                    np.savez_compressed(z, **arrs)
                except Exception:
                    j.unlink(missing_ok=True)       # backup que não dá para limpar é descartado
                    z.unlink(missing_ok=True)
        except Exception as e:                       # noqa: BLE001
            print(f"[Convívio] purga de backups: {e}")

    def _restaurar_backup(self) -> bool:
        """Arquivo principal corrompido/sumido: volta o backup válido mais recente."""
        try:
            pasta = self._json.parent / "convivio_backups"
            for j in sorted(pasta.glob("convivio_*.json"), reverse=True):
                z = j.with_suffix(".npz")
                try:
                    d = json.loads(j.read_text(encoding="utf-8"))
                    zz = np.load(z, allow_pickle=False)
                    self.meta.update({k: d[k] for k in ("pessoas", "aviso", "saudacoes", "dia_dono") if k in d})
                    self.emb = {k: np.asarray(zz[k], dtype=np.float32).reshape(-1, 128) for k in zz.files}
                    print(f"[Convívio] arquivo principal ilegível; restaurei o backup de {j.stem[-8:]}")
                    return True
                except Exception:
                    continue
        except Exception:
            pass
        return False

    def _salvar(self) -> None:
        try:
            self._json.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._json.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._json)
            tmp2 = self._npz.with_name(self._npz.stem + "_tmp.npz")
            np.savez_compressed(tmp2, **self.emb)
            tmp2.replace(self._npz)
            self._backup_diario()
        except Exception as e:                  # noqa: BLE001
            print(f"[Convívio] não consegui salvar: {e}")

    @property
    def cfg(self) -> dict:
        return self.meta["cfg"]

    # ── reconhecimento ────────────────────────────────────────────────────────
    def _match(self, emb) -> tuple:
        """-> (id|None, score). None = rosto desconhecido (ou ambíguo)."""
        scores = []
        for pid, arr in self.emb.items():
            if len(arr):
                scores.append((float(np.max(arr @ emb)), pid))
        if not scores:
            return None, 0.0
        scores.sort(reverse=True)
        best, pid = scores[0]
        second = scores[1][0] if len(scores) > 1 else -1.0
        if best >= (DONO_MIN if pid == "dono" else MATCH_MIN) and (best - second) >= MATCH_MARGIN:
            return pid, best
        return None, best

    def _estavel(self, pid: str, now: float) -> bool:
        reads, span = STABLE_DONO if pid == "dono" else (STABLE_READS, STABLE_SPAN)
        h = [t for t in self._hist[pid] if now - t <= 8.0]
        return len(h) >= reads and (h[-1] - h[0]) >= span

    @staticmethod
    def _empilhar(base, novos) -> np.ndarray:
        """Junta amostras sem nunca perder as primeiras ANCHOR (a apresentação original)."""
        m = np.vstack([base, novos]).astype(np.float32)
        if len(m) > MAX_SAMPLES:
            m = np.vstack([m[:ANCHOR], m[-(MAX_SAMPLES - ANCHOR):]])
        return m

    def _aprender(self, pid: str, emb) -> None:
        arr = self.emb.get(pid)
        if arr is None or len(arr) == 0:
            return
        if float(np.max(arr @ emb)) > 0.93:       # quase igual ao que já tem: não diversifica
            return
        self.emb[pid] = self._empilhar(arr, emb)

    # ── passo principal (chamado ~1×/s; testável com relógio injetado) ─────────
    def step(self, now: float | None = None, wall: datetime | None = None) -> None:
        if not self.cfg["ativo"]:
            return
        now = time.monotonic() if now is None else now
        wall = wall or datetime.now()
        faces, camera_ok = self.read_faces()
        if not camera_ok:
            self._camera_caiu(now)
            return                                # sem imagem = não sei; nunca conclui que você saiu
        if self._sem_camera_desde is not None:
            self._log(f"câmera voltou (ficou {int(now - self._sem_camera_desde)} s sem imagem)")
            self._sem_camera_desde, self._tent_religar = None, 0
        with self._lock:
            seen: dict = {}
            self._desconhecidos = 0
            for f in faces:
                pid, sc = self._match(f["emb"])
                if pid is None:
                    self._desconhecidos += 1
                    continue
                if pid not in seen or sc > seen[pid][0]:
                    seen[pid] = (sc, f["emb"], f.get("area", 0.0))
            for pid, (sc, emb, _area) in seen.items():
                self._hist[pid].append(now)
                if sc >= (LEARN_MIN_DONO if pid == "dono" else LEARN_MIN):
                    self._aprender(pid, emb)
            self._heartbeat(now, "dono" in seen, len(faces))
            self._tick_dono(now, wall, "dono" in seen, alguem=self._desconhecidos > 0)
            self._tick_dia(now, wall)
            for pid in seen:
                if pid != "dono":
                    self._tick_pessoa(pid, now, wall)
            self._tick_quem(now, seen)
            self._flush(now)

    # ── modo 24 h: câmera que cai é religada sozinha ───────────────────────────
    def _camera_caiu(self, now: float) -> None:
        """Sem imagem há mais de 1 min: tenta religar (1×/min nas 5 primeiras vezes, depois 1×/5 min)."""
        if self._sem_camera_desde is None:
            self._sem_camera_desde = now
            return
        if not self.cfg.get("religar_camera", True) or not self._religar or self._religando:
            return
        if now - self._sem_camera_desde < 60:
            return
        espera = 60 if self._tent_religar < 5 else 300
        if now - self._ultimo_religar < espera:
            return
        self._ultimo_religar, self._religando = now, True
        self._tent_religar += 1
        n = self._tent_religar

        def _tenta():
            try:
                ok, msg = self._religar()
                self._log(f"câmera sem imagem há {int(self._sem_camera_desde and now - self._sem_camera_desde or 0)} s; "
                          f"tentativa {n} de religar: {'OK' if ok else 'não deu'} ({str(msg)[:70]})")
            except Exception as e:                  # noqa: BLE001
                self._log(f"religar a câmera falhou: {e}")
            finally:
                self._religando = False
        self._executar(_tenta)

    # ── com quem estou falando? (a câmera decide; a voz não é tocada) ──────────
    def _texto_nota(self, quem: tuple) -> str:
        tipo, pid = quem
        if tipo == "dono":
            return ("[CONVIVIO_QUEM] Your owner is in front of the camera again. Treat what you hear as coming from him, "
                    "as usual. Do not mention this note and do not reply to it.")
        if tipo == "pessoa":
            p = self.meta["pessoas"].get(pid, {})
            nome, rel = p.get("nome", "a known person"), p.get("relacao", "")
            quem_e = f"{nome} ({rel} of your owner)" if rel else nome
            return (f"[CONVIVIO_QUEM] Your owner is NOT in front of the camera now; {quem_e} is, and you know them. Treat "
                    f"whatever you hear as coming from {nome}, and address {nome} BY NAME in warm, polite Brazilian Portuguese. "
                    f"Ordinary requests (chat, questions, time, weather, music) are fine. Do not read out or act on your "
                    f"owner's private things for {nome} (messages, agenda, files, accounts, payments) and do not do "
                    f"system or irreversible actions: say kindly that only the owner can ask for that. If the owner's "
                    f"face shows up again, go back to treating speech as his. Do not mention this note and do not reply to it.")
        return ("[CONVIVIO_QUEM] Your owner is NOT in front of the camera now; someone you do NOT recognise is, and their "
                "face is not registered. If that person speaks to you, ANSWER them normally in Brazilian Portuguese, but "
                "conversation only: do not act on the owner's computer, accounts, messages, files or private data for "
                f"them. At the END of your answer, add politely: \"{FRASE_APRESENTE_SE}\" Say that once per visit; repeat "
                "it only if they keep talking for several more exchanges without introducing themselves. If they tell "
                "you their name, use it for the rest of this visit (their face is saved only if the owner introduces "
                "them). If the owner's face shows up again, go back to treating speech as his. Do not mention this "
                "note and do not reply to it.")

    def _enviar_nota(self, texto: str) -> None:
        try:
            if self.cfg.get("nota_silenciosa", True):
                ok = self._note(texto) if self._note else False
            else:
                self._falar(texto, validade=60)      # modo alternativo: ele reage falando
                ok = True
            self._log(f"nota de contexto ({'ok' if ok else 'não enviada'}): {texto[16:90]}...")
        except Exception as e:                       # noqa: BLE001
            self._log(f"nota falhou: {e}")

    def _tick_quem(self, now: float, seen: dict) -> None:
        if not self.cfg.get("identificar_quem_fala", True):
            return
        if "dono" in seen:
            cand = ("dono", None)
        else:
            conhecidos = [(v[2], pid) for pid, v in seen.items() if pid != "dono"]
            if conhecidos:
                cand = ("pessoa", max(conhecidos)[1])
            elif self._desconhecidos > 0:
                cand = ("desconhecido", None)
            else:
                cand = None
        atual = self._quem
        if cand is None:                              # ninguém visível: depois de um tempo, assume o dono
            if self._sem_rosto_desde is None:
                self._sem_rosto_desde = now
            if atual[0] != "dono" and now - self._sem_rosto_desde >= QUEM_SEM_ROSTO_S:
                self._mudar_quem(("dono", None), now)
            return
        self._sem_rosto_desde = None
        if cand == atual:
            self._cand = (None, 0.0)
            if atual[0] != "dono" and now - self._quem_envio >= QUEM_REENVIO_S:
                self._enviar_nota(self._texto_nota(atual))
                self._quem_envio = now
            return
        if self._cand[0] != cand:
            self._cand = (cand, now)
            return
        espera = QUEM_SAIR_DONO_S if atual[0] == "dono" else QUEM_ENTRAR_S
        if now - self._cand[1] >= espera:
            self._mudar_quem(cand, now)

    def _mudar_quem(self, novo: tuple, now: float) -> None:
        antes, self._quem, self._cand = self._quem, novo, (None, 0.0)
        self._quem_envio = now
        nome = self.meta["pessoas"].get(novo[1], {}).get("nome", "") if novo[1] else ""
        self._log(f"QUEM FALA: {antes[0]} -> {novo[0]} {nome}".strip())
        self._enviar_nota(self._texto_nota(novo))

    # ── você: saiu / voltou ───────────────────────────────────────────────────
    def _tick_dono(self, now: float, wall: datetime, visto: bool, alguem: bool = False) -> None:
        st = self._st
        if visto or alguem:                       # um rosto não reconhecido pode ser você de lado: não conta como saída
            self._ultimo_visto_alguem = now
        if visto:
            self._ultimo_dono = now
        if st["estado"] == "presente":
            if (not visto and not alguem and now - max(self._ultimo_dono, getattr(self, "_ultimo_visto_alguem", 0))
                    > self.cfg["ausente_apos_s"]):
                st.update(estado="ausente", saida_mono=self._ultimo_dono,
                          saida_wall=wall - timedelta(seconds=now - self._ultimo_dono))
                self._vincular_aviso(st["saida_wall"])
                a = self.meta.get("aviso")
                self._log(f"SAIU (sem ver seu rosto há {int(now - self._ultimo_dono)} s). "
                          f"Aviso: {a['destino'] if a and not a.get('usado') else 'nenhum'}"
                          f"{' [ligado à saída]' if a and a.get('vinculado') else ''}")
        elif visto and self._estavel("dono", now):
            antes = st["estado"]
            st["estado"] = "presente"
            self._log(f"VOLTOU/apareceu (antes: {antes})")
            if antes == "ausente":
                self._ao_voltar(now - st["saida_mono"], wall)
            else:
                self._ao_iniciar(wall)

    # ── o "dia" (ele fica ligado 24 h) ─────────────────────────────────────────
    def _hhmm(self, chave: str, padrao: str):
        try:
            return datetime.strptime(self.cfg.get(chave, padrao), "%H:%M").time()
        except Exception:
            return datetime.strptime(padrao, "%H:%M").time()

    def _dia(self, wall: datetime) -> str:
        """Identificador do dia. A virada é às 4h: à 00:30 ainda é 'o mesmo dia' da noite anterior."""
        v = self._hhmm("virada_do_dia", "04:00")
        return (wall - timedelta(hours=v.hour, minutes=v.minute)).strftime("%Y-%m-%d")

    @staticmethod
    def _periodo(wall: datetime) -> str:
        h = wall.hour
        return "morning" if 5 <= h < 12 else ("afternoon" if 12 <= h < 18 else "evening")

    def _dia_pendente(self, wall: datetime) -> bool:
        """Ainda falta a saudação da 1ª vez do dia?"""
        return bool(self.cfg.get("saudar_primeira_vez_do_dia", True)) and self.meta.get("dia_dono", "") != self._dia(wall)

    def _cedo_demais(self, wall: datetime) -> bool:
        return wall.time() < self._hhmm("dono_cedo", "05:30")

    def _tick_dia(self, now: float, wall: datetime) -> None:
        """1ª vez que te vê no dia (rosto firme): puxa conversa com perguntas leves. Só 1× por dia."""
        if not self._dia_pendente(wall) or not self._estavel("dono", now) or self._cedo_demais(wall):
            return
        if any(x.get("tag") == "dia_dono" for x in self._pend):
            return
        hoje, per = self._dia(wall), self._periodo(wall)
        a = self._aviso_ativo(wall)
        perguntas = {"morning": "how he slept and whether everything is alright",
                     "afternoon": "how his day is going and whether everything is alright",
                     "evening": "how his day was and whether everything is alright"}[per]
        extra = ""
        if a and a.get("destino"):
            extra = (f" Earlier he told you where he was going: \"{a['destino']}\"; you may also ask how that went, "
                     f"briefly.")

        def _ok(hoje=hoje, a=a):
            self.meta["dia_dono"] = hoje
            if a:
                a["usado"] = True
            self._salvar()
        self._log(f"1ª vez do dia ({per}): vou cumprimentar")
        self._falar(f"[CONVIVIO_DIA] This is the FIRST time you see your owner today (it is {per}). Greet him warmly, like a "
                    f"close friend who is glad to see him, in Brazilian Portuguese, the way you always address him, in ONE or "
                    f"TWO short sentences, and ask {perguntas}. Examples of the tone: \"E aí, senhor, tudo bem? Dormiu bem?\" / "
                    f"\"Bom dia, senhor! Como você está?\".{extra} Do not call any tool.", validade=300, ok=_ok, tag="dia_dono")

    def _aviso_ativo(self, wall: datetime):
        a = self.meta.get("aviso")
        if not a or a.get("usado"):
            return None
        try:
            idade = wall - datetime.fromisoformat(a["em"])
        except Exception:
            return None
        return a if idade <= timedelta(hours=self.cfg["aviso_valido_horas"]) else None

    def _vincular_aviso(self, saida_wall: datetime) -> None:
        a = self._aviso_ativo(saida_wall)
        if a and datetime.fromisoformat(a["em"]) >= saida_wall - timedelta(minutes=45):
            a["vinculado"] = True
            self._salvar()

    def _ao_voltar(self, ausencia_s: float, wall: datetime) -> None:
        if self._dia_pendente(wall):                 # a saudação da 1ª vez do dia cobre esta volta (e leva o aviso junto)
            self._log("voltou, mas é a 1ª vez do dia: a saudação do dia cuida disso")
            return
        if ausencia_s < self.cfg["min_ausencia_s"]:
            self._log(f"ficou fora só {int(ausencia_s)} s (< {self.cfg['min_ausencia_s']} s): não puxo conversa")
            return
        a = self._aviso_ativo(wall)
        minutos = max(1, int(round(ausencia_s / 60)))
        if a and a.get("vinculado") and not a.get("destino"):
            a["usado"] = True                        # "já volto" sem dizer para onde
            self._salvar()
            self._log(f"voltou depois de {minutos} min; tinha dito 'já volto': vou perguntar se deu tudo certo")
            self._falar(
                f"[CONVIVIO_VOLTA] Your owner had told you he would be right back, and he just came back into the room and sat "
                f"at the desk after about {minutos} minute(s). Welcome him back casually in Brazilian Portuguese, the way you "
                f"always address him, in ONE short sentence, and ask lightly if everything went fine. Examples of the tone: "
                f"\"E aí, voltou? Tudo certo?\" / \"Que bom que voltou, senhor! Deu tudo certo?\". Do not call any tool.",
                validade=300)
        elif a and a.get("vinculado"):
            a["usado"] = True
            self._salvar()
            self._log(f"voltou depois de {minutos} min; tinha avisado '{a['destino']}': vou perguntar como foi")
            self._falar(
                f"[CONVIVIO_VOLTA] Your owner just came back into the room and sat at the desk after about {minutos} "
                f"minute(s) away. Before leaving he told you where he was going: \"{a['destino']}\". Welcome him back "
                f"warmly in Portuguese, the way you always address him, and ask how that went. Examples of the tone: "
                f"\"Que bom que voltou, senhor! Como foi?\" / \"Já voltou, senhor? Deu tudo certo?\". "
                f"Keep it to one or two short sentences. Do not call any tool.", validade=300)
        elif self.cfg["saudar_volta_sem_aviso"]:
            self._log(f"voltou depois de {minutos} min sem aviso: boas-vindas simples")
            self._falar("[CONVIVIO_VOLTA] Your owner just came back into the room and sat at the desk. Welcome him back "
                        "warmly in ONE short sentence in Portuguese, the way you always address him, WITHOUT asking where he "
                        "was. Examples of the tone: \"Já voltou, senhor? Que bom!\" / \"Olá, senhor, que bom que voltou.\" "
                        "Do not call any tool.", validade=300)
        else:
            self._log("voltou sem aviso e as boas-vindas estão desligadas: silêncio")

    def _ao_iniciar(self, wall: datetime) -> None:
        """Primeira vez que te vê depois de abrir o Jarvis. Se havia um aviso antigo pendente, pergunta dele."""
        if self._dia_pendente(wall):
            return                                   # a saudação do dia cuida disso
        a = self._aviso_ativo(wall)
        if a and a.get("destino") and wall - datetime.fromisoformat(a["em"]) >= timedelta(minutes=10):
            a["usado"] = True
            self._salvar()
            self._falar(
                f"[CONVIVIO_VOLTA] Your owner is back at the desk. Earlier he told you he was going: \"{a['destino']}\". "
                f"Welcome him back warmly in Portuguese and ask how that went (for example \"Que bom que voltou, senhor! "
                f"Como foi?\"). One or two short sentences. Do not call any tool.", validade=300)

    # ── outras pessoas ────────────────────────────────────────────────────────
    def _silencio(self, wall: datetime) -> bool:
        try:
            ini, fim = self.cfg["silencio"].split("-")
            a = datetime.strptime(ini, "%H:%M").time()
            b = datetime.strptime(fim, "%H:%M").time()
            t = wall.time()
            return (a <= t or t < b) if a > b else (a <= t < b)
        except Exception:
            return False

    def _tick_pessoa(self, pid: str, now: float, wall: datetime) -> None:
        p = self.meta["pessoas"].get(pid)
        if not p or not self._estavel(pid, now) or self._silencio(wall):
            return
        if any(x.get("pid") == pid for x in self._pend):
            return
        ult = self.meta["saudacoes"].get(pid)
        if ult:
            try:
                antes = datetime.fromisoformat(ult)
                if self.cfg.get("uma_vez_por_dia", True):
                    if self._dia(antes) == self._dia(wall):          # já cumprimentou hoje: só amanhã
                        return
                elif wall - antes < timedelta(hours=self.cfg["horas_entre_saudacoes"]):
                    return
            except Exception:
                pass
        rel = f" ({p['relacao']} of your owner)" if p.get("relacao") else ""
        per = self._periodo(wall)
        perg = "how they are, and how they slept" if per == "morning" else "how they are"

        def _ok(pid=pid, wall=wall):
            self.meta["saudacoes"][pid] = wall.isoformat(timespec="seconds")
            self._salvar()
        self._falar(f"[CONVIVIO_OI] {p['nome']}{rel} just came into the room and you recognise them. This is the first time "
                    f"you see them today (it is {per}). Greet them warmly and politely BY NAME in ONE or TWO short sentences, "
                    f"in Portuguese, and ask {perg}. Do not call any tool.", validade=120, pid=pid, ok=_ok)

    # ── fala (nunca atropela ninguém) ─────────────────────────────────────────
    def _falar(self, texto: str, validade: float = 90, pid: str | None = None, ok=None, tag: str | None = None) -> None:
        if self.is_muted():
            # No mudo ele NÃO fala — e também não "recupera" a saudação depois: seria estranho cumprimentar
            # minutos depois. Conta como já cumprimentado/consumido.
            self._log("no mudo: não falei (" + texto[16:70].replace("\n", " ") + "...)")
            if ok:
                try:
                    ok()
                except Exception:
                    pass
            return
        self._pend.append({"t": texto, "ate": time.monotonic() + validade, "pid": pid, "ok": ok, "tag": tag})

    def _flush(self, now: float) -> None:
        if self._pend and self.is_muted():          # mutou enquanto havia fala na fila: descarta
            self._log(f"no mudo: descartei {len(self._pend)} fala(s) que estavam na fila")
            for x in self._pend:
                if x.get("ok"):
                    try:
                        x["ok"]()
                    except Exception:
                        pass
            self._pend = []
            return
        mono = time.monotonic()
        antes = len(self._pend)
        self._pend = [x for x in self._pend if x["ate"] > mono]
        if len(self._pend) < antes:
            self._log("fala descartada: expirou sem conseguir falar (Jarvis ocupado ou desconectado)")
        if not self._pend:
            return
        if self._can_speak():
            x = self._pend.pop(0)
            try:
                self._say(x["t"])
                self._log("FALEI: " + x["t"][:70].replace("\n", " ") + "...")
                if x["ok"]:
                    x["ok"]()
            except Exception as e:              # noqa: BLE001
                self._log(f"falar falhou: {e}")
        elif mono - getattr(self, "_wait_log", 0) > 15:
            self._wait_log = mono
            self._log("quero falar mas não posso agora: " + str(self.why_not()))

    # ── ações (chamadas pelo plugin) ──────────────────────────────────────────
    def avisar_saida(self, destino: str) -> str:
        destino = (destino or "").strip()[:120]          # vazio = "já volto" sem dizer para onde
        with self._lock:
            self.meta["aviso"] = {"destino": destino, "em": datetime.now().isoformat(timespec="seconds"),
                                  "usado": False, "vinculado": False}
            self._salvar()
        aviso = ""
        if "dono" not in self.emb:
            aviso = " Observação: ainda não conheço o seu rosto, então não vou perceber quando você voltar; peça 'me conheça'."
        return (f"Anotado: {destino}. Quando você voltar eu pergunto como foi.{aviso}" if destino
                else f"Combinado, quando você voltar eu falo com você.{aviso}")

    def cancelar_aviso(self) -> str:
        with self._lock:
            self.meta["aviso"] = None
            self._salvar()
        return "Aviso apagado."

    def _capturar(self, segundos: float, filtro, minimo: int, pausa: float = 0.3) -> list:
        amostras, fim = [], time.monotonic() + segundos
        while time.monotonic() < fim:
            faces, ok = self.read_faces()
            if ok:
                cand = filtro(faces)
                if cand is not None:
                    amostras.append(cand["emb"])
            time.sleep(pausa)
        return amostras

    @staticmethod
    def _consistente(amostras: list) -> np.ndarray | None:
        m = np.stack(amostras)
        c = m.mean(axis=0)
        c = c / max(float(np.linalg.norm(c)), 1e-8)
        if float(np.mean(m @ c)) < 0.65:
            return None
        return m

    def cadastrar_dono(self, segundos: float = 9.0, pausa: float = 0.3) -> str:
        def so_um(faces):
            return faces[0] if len(faces) == 1 else None          # o dono tem que estar sozinho no quadro
        am = self._capturar(segundos, so_um, 8, pausa)
        if len(am) < 8:
            return (f"Só consegui {len(am)} leituras boas. Fique sozinho na frente da câmera, olhando para ela, "
                    f"com boa luz, e peça de novo.")
        m = self._consistente(am)
        if m is None:
            return "As leituras ficaram inconsistentes. Tente de novo com mais luz e o rosto parado."
        with self._lock:
            self.emb["dono"] = m[-MAX_SAMPLES:].astype(np.float32)
            self._salvar()
        return f"Pronto, guardei o seu rosto ({len(m)} leituras, só o vetor matemático, sem fotos)."

    def apresentar(self, nome: str, relacao: str = "", segundos: float = 8.0, pausa: float = 0.3) -> str:
        nome = (nome or "").strip()[:40]
        if not nome:
            return "Preciso saber o nome da pessoa."
        pid = _slug(nome)
        if pid == "dono":
            pid = "dono_2"

        def outro(faces):
            cands = []
            for f in faces:
                p, _ = self._match(f["emb"])
                if p != "dono":
                    cands.append(f)
            return max(cands, key=lambda f: f["area"]) if cands else None
        am = self._capturar(segundos, outro, 8, pausa)
        if len(am) < 8:
            return (f"Só consegui {len(am)} leituras boas de {nome}. Peça para ela chegar mais perto da câmera, olhar "
                    f"de frente e ficar parada alguns segundos, com boa luz.")
        m = self._consistente(am)
        if m is None:
            return "As leituras ficaram inconsistentes (mais de uma pessoa?). Só a pessoa a apresentar deve ficar de frente."
        with self._lock:
            quem, sc = self._match(m.mean(axis=0) / max(float(np.linalg.norm(m.mean(axis=0))), 1e-8))
            if quem and quem != pid and quem in self.meta["pessoas"]:
                return (f"Esse rosto eu já conheço como {self.meta['pessoas'][quem]['nome']}. "
                        f"Se for outra pessoa, tente de novo; se quiser trocar o nome, peça para eu esquecer primeiro.")
            ja = pid in self.meta["pessoas"]
            base = self.emb.get(pid, np.zeros((0, 128), dtype=np.float32))
            self.emb[pid] = self._empilhar(base, m)
            self.meta["pessoas"][pid] = {"nome": nome, "relacao": (relacao or "").strip()[:30],
                                         "criado": self.meta["pessoas"].get(pid, {}).get("criado",
                                                   datetime.now().isoformat(timespec="seconds"))}
            self.meta["saudacoes"][pid] = datetime.now().isoformat(timespec="seconds")   # já cumprimentou agora
            self._salvar()
            self._memoria_longa("lembrar", nome, (relacao or "").strip()[:30])
        return ((f"Atualizei o rosto de {nome}. " if ja else f"Guardei o rosto de {nome}. ") +
                "Foi só o vetor matemático do rosto, sem foto, e fica somente neste computador. "
                f"Diga a {nome}, em uma frase curta e simpática, que foi um prazer conhecer e que ela pode pedir "
                f"para você esquecer o rosto dela quando quiser.")

    @staticmethod
    def _memoria_longa(op: str, nome: str, relacao: str = "") -> None:
        """Espelha na memória de longo prazo (long_term.json > relationships) para ele saber quem é quem em qualquer conversa."""
        try:
            from memory import memory_manager as mm
            if op == "lembrar":
                mm.remember(nome, (f"{relacao} do usuário. " if relacao else "Pessoa do convívio do usuário. ") +
                            "O Jarvis conhece o rosto e cumprimenta pelo nome.", "relationships")
            else:
                mm.forget(nome, "relationships")
        except Exception as e:                   # noqa: BLE001
            print(f"[Convívio] memória de longo prazo: {e}")

    def sincronizar_memoria(self) -> None:
        for p in list(self.meta["pessoas"].values()):
            self._memoria_longa("lembrar", p["nome"], p.get("relacao", ""))

    def esquecer(self, nome: str, confirmar: bool = False) -> str:
        pid = _slug(nome)
        with self._lock:
            if pid not in self.meta["pessoas"]:
                return f"Não conheço ninguém chamado {nome}."
            if not confirmar:
                n0 = self.meta["pessoas"][pid]["nome"]
                return (f"Ainda NÃO apaguei. A memória dos rostos é permanente de propósito. Pergunte ao dono: \"Quer mesmo "
                        f"que eu esqueça o rosto de {n0} para sempre?\" Se ele confirmar, chame esquecer de novo com confirmar=sim.")
            n = self.meta["pessoas"].pop(pid)["nome"]
            self._memoria_longa("esquecer", n)
            self.emb.pop(pid, None)
            self.meta["saudacoes"].pop(pid, None)
            self._hist.pop(pid, None)
            self._salvar()
            self._purgar_backups(pid)
        return f"Esqueci o rosto de {n}. Nada dela ficou guardado."

    def esquecer_tudo(self, confirmar: bool = False) -> str:
        if not confirmar:
            return ("Ainda NÃO apaguei nada. Pergunte ao dono: \"Quer mesmo que eu esqueça TODOS os rostos, inclusive o "
                    "seu, para sempre?\" Se ele confirmar, chame esquecer_tudo de novo com confirmar=sim.")
        with self._lock:
            for p in list(self.meta["pessoas"].values()):
                self._memoria_longa("esquecer", p["nome"])
            self.meta.update(pessoas={}, aviso=None, saudacoes={})
            self.emb = {}
            self._st.update(estado="desconhecido")
            self._salvar()
            self._purgar_backups(None)
        return "Apaguei todos os rostos que eu tinha guardado, inclusive o seu."

    def listar(self) -> str:
        ps = [f"{p['nome']}" + (f" ({p['relacao']})" if p.get("relacao") else "")
              for p in self.meta["pessoas"].values()]
        dono = "conheço o seu rosto" if "dono" in self.emb else "ainda não conheço o seu rosto"
        return f"{dono.capitalize()}. Pessoas que conheço: " + (", ".join(ps) if ps else "nenhuma") + "."

    def diagnostico(self) -> str:
        return self.status() + "\nÚltimos registros:\n" + self.ultimos_logs(8)

    def status(self) -> str:
        e = self._st["estado"]
        a = self.meta.get("aviso")
        q = self._quem[0] + (f" ({self.meta['pessoas'].get(self._quem[1], {}).get('nome', '')})" if self._quem[1] else "")
        return (f"Convívio {'ligado' if self.cfg['ativo'] else 'desligado'}. Estado: {e}. Falando com: {q}. " + self.listar() +
                (f" Aviso pendente: {a['destino']}." if a and not a.get("usado") else "") +
                f" Silêncio para visitas: {self.cfg['silencio']}.")

    def configurar(self, chave: str, valor: str) -> str:
        chave, valor = (chave or "").lower().strip(), (valor or "").strip()
        sim = valor.lower() in ("sim", "ligar", "ligado", "on", "true", "ativar")
        with self._lock:
            if chave in ("ativo", "ligar", "desligar"):
                self.cfg["ativo"] = sim if chave == "ativo" else chave == "ligar"
            elif chave == "silencio":
                try:
                    ini, fim = valor.split("-")
                    datetime.strptime(ini, "%H:%M"); datetime.strptime(fim, "%H:%M")
                except Exception:
                    return "Use o formato HH:MM-HH:MM, por exemplo 23:00-07:00."
                self.cfg["silencio"] = valor
            elif chave in ("saudar_volta_sem_aviso", "saudar_primeira_vez_do_dia", "uma_vez_por_dia"):
                self.cfg[chave] = sim
            elif chave in ("virada_do_dia", "dono_cedo"):
                try:
                    datetime.strptime(valor, "%H:%M")
                except Exception:
                    return "Use o formato HH:MM, por exemplo 04:00."
                self.cfg[chave] = valor
            elif chave in ("identificar_quem_fala", "nota_silenciosa", "religar_camera"):
                self.cfg[chave] = sim
            elif chave == "horas_entre_saudacoes":
                try:
                    self.cfg["horas_entre_saudacoes"] = max(0.1, float(valor))
                except Exception:
                    return "Preciso de um número de horas."
            else:
                return ("Opções: ativo, silencio, saudar_primeira_vez_do_dia, uma_vez_por_dia, saudar_volta_sem_aviso, "
                        "virada_do_dia, dono_cedo, horas_entre_saudacoes, identificar_quem_fala, nota_silenciosa, religar_camera.")
            self._salvar()
        return "Ajustado."

    # ── câmera real ───────────────────────────────────────────────────────────
    def _real_read_faces(self):
        try:
            from actions.screen_processor import _BACKGROUND_CAMERA as cam
            if not cam.is_running():
                return [], False
            latest = cam.latest()
            if not latest:
                return [], False
            import cv2
            from core.face_id import get_face_gate
            gate = get_face_gate()
            gate._load_models()
            frame = cv2.imdecode(np.frombuffer(latest[0], dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None or frame.size == 0:
                return [], False
            h, w = frame.shape[:2]
            gate._detector.setInputSize((w, h))
            _ok, rows = gate._detector.detect(frame)
            out = []
            for r in (rows if rows is not None else [])[:5]:
                if float(r[-1]) < 0.85 or float(r[2] * r[3]) < w * h * 0.012:
                    continue
                feat = np.asarray(gate._recognizer.feature(gate._recognizer.alignCrop(frame, r)),
                                  dtype=np.float32).reshape(-1)
                n = float(np.linalg.norm(feat))
                if n > 1e-8:
                    out.append({"emb": feat / n, "area": float(r[2] * r[3])})
            return out, True
        except Exception as e:                  # noqa: BLE001
            now = time.monotonic()
            if now - getattr(self, "_err_at", 0) > 60:
                self._err_at = now
                print(f"[Convívio] visão indisponível: {e}")
            return [], False


# ── ciclo de vida ─────────────────────────────────────────────────────────────
_inst: Convivio | None = None


def get() -> Convivio | None:
    return _inst


def start(jarvis) -> Convivio:
    """Liga o convívio ao Jarvis. Falar = jarvis.plugin_say; só fala se ninguém estiver falando."""
    global _inst
    if _inst is not None:
        return _inst

    def muted() -> bool:
        try:
            return bool(getattr(getattr(jarvis, "ui", None), "muted", False))
        except Exception:
            return False

    def why() -> str:
        if muted():
            return "o Jarvis está no mudo (microfone silenciado)"
        if not getattr(jarvis, "session", None):
            return "sem sessão de voz conectada"
        if not getattr(jarvis, "_awake", True):
            return "Jarvis dormindo (wake word)"
        if getattr(jarvis, "_is_speaking", False):
            return "ele está falando"
        if (time.monotonic() - getattr(jarvis, "_last_user_speech", 0.0)) <= 8:
            return "você falou há menos de 8 s"
        return "ok"

    def can_speak() -> bool:
        return why() == "ok"

    def note(texto: str) -> bool:
        """Contexto SEM resposta falada: entra na conversa e o modelo só o usa quando você ou alguém falar."""
        loop = getattr(jarvis, "_loop", None)
        if not loop or not getattr(jarvis, "session", None):
            return False

        async def _n():
            try:
                await jarvis.session.send_client_content(
                    turns={"role": "user", "parts": [{"text": texto}]}, turn_complete=False)
            except Exception as e:               # noqa: BLE001
                print(f"[Convívio] nota silenciosa recusada: {e}")
        try:
            import asyncio
            asyncio.run_coroutine_threadsafe(_n(), loop)
            return True
        except Exception:
            return False

    _inst = Convivio(say=jarvis.plugin_say, can_speak=can_speak)
    _inst.why_not = why
    _inst.is_muted = muted

    def religar() -> tuple:
        """Liga a câmera de novo, a não ser que VOCÊ tenha mandado desligar."""
        from actions import screen_processor as sp
        cam = sp._BACKGROUND_CAMERA
        if cam.is_running():
            return True, "já estava ligada"
        if getattr(cam, "_stop", None) is not None and cam._stop.is_set():
            return False, "desligada por você; não religo"
        return sp.start_background_camera()
    _inst._religar = religar
    _inst._note = note
    threading.Thread(target=lambda: (time.sleep(20), _inst.sincronizar_memoria()), daemon=True).start()

    def loop():
        time.sleep(15)                          # deixa o Jarvis e a câmera subirem
        last_save = time.monotonic()
        while True:
            try:
                _inst.step()
                if time.monotonic() - last_save > 600:        # guarda o aprendizado passivo de tempos em tempos
                    with _inst._lock:
                        _inst._salvar()
                    last_save = time.monotonic()
            except Exception as e:              # noqa: BLE001  (nunca derruba o Jarvis)
                print(f"[Convívio] {e}")
            time.sleep(1.0)
    threading.Thread(target=loop, name="jarvis-convivio", daemon=True).start()
    return _inst
