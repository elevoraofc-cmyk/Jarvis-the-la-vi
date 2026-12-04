"""Aplica: português sempre · desligar na hora · memória permanente de pessoas · quem fala (pela câmera).
Rode DENTRO da pasta do Jarvis (onde está o main.py), depois de copiar o conteúdo deste pacote por cima:
    python aplicar_v3.py
Backups: main.py.bak_v3, core/prompt.txt.bak_v3, memory/long_term.json.bak_v3. Pode rodar de novo sem duplicar.
NÃO mexe em microfone, filtro de ruído, configuração de áudio nem na forma de falar do Jarvis (só no IDIOMA)."""
import json, py_compile, re, shutil, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN, PROMPT, LT = ROOT / "main.py", ROOT / "core" / "prompt.txt", ROOT / "memory" / "long_term.json"


def fail(m):
    print("ERRO:", m); sys.exit(1)


def backup(p: Path):
    b = p.with_name(p.name + ".bak_v3")
    if not b.exists():
        shutil.copy2(p, b)
    return b


# ───────────────────────── main.py ─────────────────────────
IMP_CONV = "from core                      import convivio as _convivio_core\n"
IMP_UNDO = "from core                      import undo as undo_stack\n"
IMP_NEW = "from core                      import desligar as _desligar_core\n"

SHUT_RE = re.compile(r'            elif name == "shutdown_jarvis":\n.*?                asyncio\.create_task\(_do_shutdown\(\)\)\n', re.S)
SHUT_NEW = '''            elif name == "shutdown_jarvis":                # v3-desligar: prazos curtos, nunca fica pendurado
                clear_unfinished_checkpoint()
                self.ui.write_log("SYS: Shutdown requested; waiting for the spoken goodbye to finish.")
                asyncio.create_task(_desligar_core.encerrar(self))
'''
GROQ_A = '''        self._last_user_speech = time.monotonic()
        _usage.note("gemini", turns=1)
'''
GROQ_N = GROQ_A + '''        if _desligar_core.eh_pedido_de_desligar(text):   # v3-desligar: "desliga" não precisa ser repetido
            try:
                self.ui.write_log(f"YOU: {text}")
                self.ui.write_log("SYS: Pedido de desligar entendido — desligando agora.")
            except Exception:
                pass
            asyncio.run_coroutine_threadsafe(_desligar_core.encerrar(self, antes=clear_unfinished_checkpoint), loop)
            return
'''
GEM_A = '''                                _memoria.registrar("usuario", full_in)
'''
GEM_N = GEM_A + '''                                if (_desligar_core.eh_pedido_de_desligar(full_in)       # v3-desligar
                                        and not getattr(self, "_encerrando", False)):
                                    self.ui.write_log("SYS: Pedido de desligar entendido — desligando agora.")
                                    asyncio.create_task(_desligar_core.encerrar(self, antes=clear_unfinished_checkpoint))
'''
DESC_A = '''            "Call this when the user expresses intent to end the conversation, "
            "close the assistant, say goodbye, or stop Jarvis. "
            "The user can say this in ANY language."
'''
DESC_N = '''            "Call this IMMEDIATELY, in the same turn and WITHOUT asking for confirmation, whenever the user asks you "
            "to turn yourself off, shut down, stop, close or end: 'desliga', 'desligar', 'pode desligar', 'se desliga', "
            "'encerra', 'tchau, pode desligar'. Never ask 'are you sure' and never wait for a second request. "
            "'Desligar o computador' is the COMPUTER (another tool); a plain 'desliga' addressed to you means YOU."
'''


def patch_main():
    s = MAIN.read_text(encoding="utf-8")
    if "v3-desligar" in s:
        print("main.py: já aplicado."); return
    anc = IMP_CONV if s.count(IMP_CONV) == 1 else IMP_UNDO
    if s.count(anc) != 1 or len(SHUT_RE.findall(s)) != 1 or s.count(GROQ_A) != 1 or s.count(GEM_A) != 1 or s.count(DESC_A) != 1:
        fail("não achei os pontos de encaixe no main.py (versão diferente?). Nada foi alterado.")
    b = backup(MAIN)
    s = s.replace(anc, anc + IMP_NEW).replace(GROQ_A, GROQ_N).replace(GEM_A, GEM_N).replace(DESC_A, DESC_N)
    s = SHUT_RE.sub(lambda m: SHUT_NEW, s, count=1)
    MAIN.write_text(s, encoding="utf-8")
    try:
        py_compile.compile(str(MAIN), doraise=True)
    except Exception as e:
        shutil.copy2(b, MAIN)
        fail(f"main.py não compilou; restaurei o backup: {e}")
    print("main.py: 'desliga' agora desliga na hora (atalho local + prazos curtos).")


# ───────────────────────── prompt ─────────────────────────
LANG_NEW = '''[LANGUAGE]
You speak Brazilian Portuguese (pt-BR). Always. Every reply, every proactive remark and every sentence you speak
is in Brazilian Portuguese, whatever language the transcript of his speech looks like, whatever language a tool
answered in, whatever is stored in memory and whatever language these instructions are written in. Wherever these
instructions say "the user's language" or "their language", it means Brazilian Portuguese.
The speech transcript is often wrong: noise, a low voice, a TV or another person can turn Portuguese into words
that look like English, Arabic, Spanish or anything else. NEVER take that as a reason to switch language, and never
answer in a language you only guessed from a garbled transcript. If you did not understand, say so in Portuguese
and ask him to repeat ("Não entendi, senhor, pode repetir?").
Only two things allow another language: (1) the owner EXPLICITLY asks you to speak another language ("fale em
inglês", "talk to me in English") — then use it until he asks you to go back; (2) he asks for a translation or how
to say something — give the foreign words, but frame and explain them in Portuguese.
Use "senhor" or "senhora" as the respectful form of address. Do not mix two languages in one reply (a foreign word
or name inside a Portuguese sentence is fine). Never save or change the user's language in memory: it is fixed as
Brazilian Portuguese.
'''
SHUT_OLD = "Only call shutdown_jarvis when the user explicitly ends the session.\n"
SHUT_PROMPT = ('When the user asks you to turn yourself off — "desliga", "desligar", "pode desligar", "se desliga", '
               '"encerra", "tchau, pode desligar" — call shutdown_jarvis IMMEDIATELY, in that same turn. Do not ask '
               '"are you sure", do not ask him to confirm and do not wait for a second request; say one short goodbye. '
               '"Desligar o computador" means the computer (a different tool, with an on-screen button); a plain '
               '"desliga" addressed to you means YOU.\n')
V3_ADD = '''
[WHO IS SPEAKING]
The tagged message [CONVIVIO_QUEM] tells you, from the camera, whom you are talking to: your owner, a person you know
by name, or someone you do not know. It arrives silently: never read the tag aloud, never reply to it by itself, just
follow it from your next answer on. People listed under "People in their life" in your memory are people the owner
introduced to you; you know their faces.
'''
MARK = "You speak Brazilian Portuguese (pt-BR). Always."


def patch_prompt():
    p = PROMPT.read_text(encoding="utf-8")
    if MARK in p:
        print("prompt.txt: já aplicado."); return
    m = re.search(r"\[LANGUAGE\]\n.*?(?=\n\[AUTONOMOUS DESKTOP MISSIONS\])", p, re.S)
    if not m or p.count(SHUT_OLD) != 1:
        fail("não achei as seções [LANGUAGE] / shutdown no prompt.txt (versão diferente?). Nada foi alterado.")
    backup(PROMPT)
    p = p[:m.start()] + LANG_NEW + p[m.end():]
    p = p.replace(SHUT_OLD, SHUT_PROMPT)
    if "[WHO IS SPEAKING]" not in p:
        p = p.rstrip() + "\n" + V3_ADD
    PROMPT.write_text(p, encoding="utf-8")
    print("prompt.txt: português sempre + 'desliga' = Jarvis + regra de quem fala.")


# ───────────────────────── memória de longo prazo ─────────────────────────
def patch_memory():
    if not LT.exists():
        print("long_term.json: não existe ainda; pulei."); return
    try:
        d = json.loads(LT.read_text(encoding="utf-8"))
    except Exception as e:
        print("long_term.json ilegível, pulei:", e); return
    ident = d.setdefault("identity", {})
    atual = ident.get("language")
    val = atual.get("value") if isinstance(atual, dict) else atual
    if val and str(val).lower().startswith("portuguese"):
        print("long_term.json: idioma já é português."); return
    backup(LT)
    ident["language"] = {"value": "Portuguese (Brazil)", "updated": date.today().isoformat()}
    LT.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"long_term.json: idioma gravado era '{val}' e passou a ser 'Portuguese (Brazil)'.")


if __name__ == "__main__":
    if not MAIN.exists() or not PROMPT.exists():
        fail("rode dentro da pasta do Jarvis (onde fica o main.py)")
    if not (ROOT / "core" / "desligar.py").exists():
        fail("copie primeiro o conteúdo deste pacote para a pasta do Jarvis (falta core/desligar.py)")
    patch_main(); patch_prompt(); patch_memory()
    print("\nPronto. Reinicie o Jarvis.")
