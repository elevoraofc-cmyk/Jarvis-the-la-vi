"""core/mind.py — a "vida interior" do Jarvis (v22).

Um loop leve em segundo plano (acorda a cada 30 s, quase nenhum custo de CPU) que:
  1. OBSERVA a rotina        -> memory/habit_engine.py
  2. AGE no horário          -> pergunta "quer que eu abra X?" ou abre sozinho (hábito 'sempre')
  3. REFLETE uma vez por dia -> escreve memory/diario_jarvis.md e propõe ideias
  4. CRIA sozinho            -> no máx. 1 protótipo por dia no workshop, AVISANDO ANTES

Sobre "consciência": o Jarvis não é consciente de verdade. O que dá a impressão (e
é útil) é isto: memória do que viveu, diário, metas, iniciativa e opinião própria.
Se alguém perguntar, ele deve ser honesto sobre isso.

Não fala por cima de você: só fala se estiver acordado, calado e você não tiver
falado nos últimos 20 s. Tudo passa por core.autonomy (HALT, limites, log).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from core import autonomy
from memory import habit_engine as habits

BASE_DIR = Path(__file__).resolve().parent.parent
_DIARY = BASE_DIR / "memory" / "diario_jarvis.md"
_IDEAS = BASE_DIR / "memory" / "ideias.json"
_STATE = BASE_DIR / "memory" / "mind_state.json"

TICK = 30
AUTO_BUILD_PER_DAY = 1

_instance: "Mind | None" = None


def _rd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _wr(p: Path, data) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass


class Mind:
    def __init__(self, jarvis):
        self.j = jarvis
        self._t: threading.Thread | None = None
        self._stop = threading.Event()
        self._busy_build = False

    # ── ciclo de vida ─────────────────────────────────────────────────────────
    def start(self) -> "Mind":
        if self._t and self._t.is_alive():
            return self
        self._t = threading.Thread(target=self._loop, name="jarvis-mind", daemon=True)
        self._t.start()
        autonomy.audit("MIND", "iniciada", "ok")
        return self

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(TICK):
            try:
                if autonomy.is_halted():
                    continue
                habits.observe()
                self._habits_tick()
                self._reflection_tick()
            except Exception as e:              # noqa: BLE001  (a mente nunca derruba o Jarvis)
                autonomy.audit("MIND_ERRO", str(e), "ignorado")

    # ── falar sem atropelar ───────────────────────────────────────────────────
    def _can_speak(self) -> bool:
        j = self.j
        if getattr(getattr(j, "ui", None), "muted", False):      # no mudo (F4) o Jarvis não fala por iniciativa própria
            return False
        if not getattr(j, "session", None) or not getattr(j, "_awake", True):
            return False
        if getattr(j, "_is_speaking", False):
            return False
        last = getattr(j, "_last_user_speech", 0.0)
        return (time.monotonic() - last) > 20

    def say(self, instruction: str) -> bool:
        if not self._can_speak():
            return False
        try:
            self.j.plugin_say(instruction)
            return True
        except Exception:
            return False

    # ── hábitos ───────────────────────────────────────────────────────────────
    def _habits_tick(self) -> None:
        for h in habits.due():
            if h["status"] == "auto":
                if not autonomy.check("abrir_site" if h["target"].startswith("site:") else "abrir_app").allowed:
                    continue
                habits.mark_handled(h["id"])
                res = habits.open_target(h)
                autonomy.audit("habito_auto", h["id"], res)
                self.say(f"[HABIT_AUTO] It is your owner's usual time for {h['name']}; you just opened it for him as "
                         f"agreed. Tell him in ONE short sentence, in his language. Do not call any tool.")
                continue
            if not self._can_speak():
                continue                         # tenta de novo no próximo ciclo (janela de 12 min)
            habits.mark_handled(h["id"])
            autonomy.audit("habito_perguntar", h["id"], "perguntado")
            hh = f"{h['minute'] // 60}h{h['minute'] % 60:02d}"
            self.say(
                f"[HABIT_CHECK] Your owner usually opens {h['name']} around {hh} ({h['group']}, seen on {h['days']} days). "
                f"Ask him in ONE short sentence, in his language, whether you should open it now. Offer the options "
                f"briefly: yes, always (open it by yourself from now on), save a shortcut, or no. When he answers, "
                f"call jarvis_mind with action='responder_habito', alvo='{h['name']}' and resposta='sim', 'sempre', "
                f"'salvar', 'nao' or 'nunca'.")

    # ── reflexão diária e ideias ──────────────────────────────────────────────
    def _reflection_tick(self) -> None:
        st = _rd(_STATE, {})
        today = datetime.now().strftime("%Y-%m-%d")
        if st.get("reflexao") == today:
            return
        late = datetime.now().hour >= 21
        idle = habits._idle_seconds() > 1800
        if not (late or idle):
            return
        if len(habits._read()["days"]) < 2:
            return
        st["reflexao"] = today
        _wr(_STATE, st)
        threading.Thread(target=self._reflect, args=(today,), daemon=True).start()

    def _reflect(self, today: str) -> None:
        if not autonomy.check("escrever_diario").allowed:
            return
        recent = [f"{r['a']}: {r['d']} -> {r['r']}" for r in autonomy.audit_tail(25)]
        prompt = (
            "You are JARVIS reflecting privately at the end of the day about your owner's routine, to help him better "
            "tomorrow. Facts:\n" + habits.summary() + "\nRecent actions you took:\n" + "\n".join(recent) +
            "\n\nReply ONLY JSON: {\"diario\": \"3-4 sentences in Brazilian Portuguese, first person, observant and "
            "honest, dry wit allowed\", \"ideias\": [{\"titulo\": str, \"por_que\": str, \"pedido\": \"one-sentence spec "
            "for a small Python plugin that would save him time\"}]} with at most 2 ideas, only if grounded in the facts.")
        try:
            from core.forge import _json_from, _llm
            data = _json_from(_llm(prompt))
        except Exception as e:                  # noqa: BLE001
            autonomy.audit("reflexao", str(e), "falhou")
            return
        try:
            _DIARY.parent.mkdir(parents=True, exist_ok=True)
            with _DIARY.open("a", encoding="utf-8") as f:
                f.write(f"\n## {today}\n{str(data.get('diario', '')).strip()}\n")
        except Exception:
            pass
        ideas = _rd(_IDEAS, [])
        for i in (data.get("ideias") or [])[:2]:
            if i.get("pedido"):
                ideas.append({"data": today, "titulo": str(i.get("titulo", ""))[:80],
                              "por_que": str(i.get("por_que", ""))[:200],
                              "pedido": str(i["pedido"])[:300], "status": "proposta"})
        _wr(_IDEAS, ideas[-30:])
        autonomy.audit("reflexao", f"{len(data.get('ideias') or [])} ideias", "diario escrito")
        self._maybe_auto_build()

    def _maybe_auto_build(self) -> None:
        """Cria SOZINHO no máx. 1 protótipo/dia no workshop. Avisa antes. Nunca ativa sozinho."""
        if self._busy_build or not autonomy.check("criar_projeto").allowed:
            return
        ideas = _rd(_IDEAS, [])
        today = datetime.now().strftime("%Y-%m-%d")
        if sum(1 for i in ideas if i.get("construida") == today) >= AUTO_BUILD_PER_DAY:
            return
        pend = [i for i in ideas if i.get("status") == "proposta"]
        if not pend:
            return
        idea = pend[0]
        idea["status"], idea["construida"] = "construindo", today
        _wr(_IDEAS, ideas)
        self.say(f"[MIND_REPORT] You decided to prototype a helpful tool on your own: '{idea['titulo']}' ({idea['por_que']}). "
                 f"Announce this to your owner in ONE short sentence in his language, saying it stays in the workshop "
                 f"and nothing is activated without his approval. Do not call any tool.")
        self._busy_build = True

        def _work():
            from core import forge
            try:
                res = forge.build(idea["pedido"])
            except Exception as e:              # noqa: BLE001
                res = f"erro: {e}"
            ideas2 = _rd(_IDEAS, [])
            for i in ideas2:
                if i.get("pedido") == idea["pedido"]:
                    i["status"], i["resultado"] = "pronta", res[:300]
            _wr(_IDEAS, ideas2)
            self._busy_build = False
            for _ in range(20):                  # espera um momento calmo para contar
                if self.say(f"[MIND_REPORT] The prototype '{idea['titulo']}' finished. Result: {res[:240]} "
                            f"Tell your owner briefly in his language and ask if he wants to activate it. Do not call any tool."):
                    break
                time.sleep(60)
        threading.Thread(target=_work, daemon=True).start()


def start(jarvis) -> Mind:
    global _instance
    if _instance is None:
        _instance = Mind(jarvis).start()
    return _instance


def get() -> "Mind | None":
    return _instance


def diary_text(last: int = 3) -> str:
    try:
        parts = _DIARY.read_text(encoding="utf-8").split("\n## ")[-last:]
        return "\n".join(p.strip() for p in parts) or "Meu diário ainda está vazio."
    except Exception:
        return "Meu diário ainda está vazio."


def ideas_text() -> str:
    ideas = _rd(_IDEAS, [])
    if not ideas:
        return "Sem ideias guardadas ainda."
    return "; ".join(f"{i['titulo']} ({i['status']})" for i in ideas[-6:])
