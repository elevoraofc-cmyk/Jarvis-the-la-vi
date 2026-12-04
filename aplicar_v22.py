"""Aplica o Jarvis v22 por cima do v21. Rode DENTRO da pasta do Jarvis:  python aplicar_v22.py

• faz backup de main.py e core/prompt.txt (*.bak_v21)
• liga a "mente" no main.py (2 linhas) e acrescenta o texto novo ao prompt
• valida a sintaxe; se algo der errado, restaura o backup sozinho
• se rodar de novo, não duplica nada
"""
import py_compile, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN, PROMPT = ROOT / "main.py", ROOT / "core" / "prompt.txt"
ADD = ROOT / "core" / "prompt_v22.txt"

IMPORT_ANCHOR = "from core                      import undo as undo_stack\n"
IMPORT_NEW = IMPORT_ANCHOR + "from core                      import mind as jarvis_mind_core\n"
INIT_ANCHOR = "        self._proactive        = ProactiveEngine()\n"
INIT_NEW = INIT_ANCHOR + "        self._mind             = jarvis_mind_core.start(self)   # v22: rotina, diário, iniciativa\n"
MARK = "[MIND, HABITS AND PERMISSIONS]"


def fail(msg):
    print("ERRO:", msg)
    sys.exit(1)


def main():
    if not MAIN.exists() or not PROMPT.exists():
        fail("rode este arquivo dentro da pasta 'Jarvis v21' (onde fica o main.py)")
    src = MAIN.read_text(encoding="utf-8")
    if "jarvis_mind_core" not in src:
        if src.count(IMPORT_ANCHOR) != 1 or src.count(INIT_ANCHOR) != 1:
            fail("não achei os pontos de encaixe no main.py (versão diferente?). Nada foi alterado.")
        shutil.copy2(MAIN, MAIN.with_name("main.py.bak_v21"))
        MAIN.write_text(src.replace(IMPORT_ANCHOR, IMPORT_NEW).replace(INIT_ANCHOR, INIT_NEW), encoding="utf-8")
        try:
            py_compile.compile(str(MAIN), doraise=True)
        except Exception as e:
            shutil.copy2(MAIN.with_name("main.py.bak_v21"), MAIN)
            fail(f"main.py não compilou, restaurei o backup: {e}")
        print("main.py: mente ligada.")
    else:
        print("main.py: já estava aplicado.")
    p = PROMPT.read_text(encoding="utf-8")
    if MARK not in p and ADD.exists():
        shutil.copy2(PROMPT, PROMPT.with_name("prompt.txt.bak_v21"))
        PROMPT.write_text(p.rstrip() + "\n" + ADD.read_text(encoding="utf-8"), encoding="utf-8")
        print("prompt.txt: seção nova acrescentada.")
    else:
        print("prompt.txt: já estava aplicado.")
    try:
        sys.path.insert(0, str(ROOT))
        from core import autonomy
        autonomy.accept_current_state()
        print("Arquivos de segurança aprovados como linha de base.")
    except Exception as e:
        print("Aviso: não consegui gravar a linha de base de segurança:", e)
    print("Pronto. Reinicie o Jarvis. Para desfazer: restaure main.py.bak_v21 e prompt.txt.bak_v21.")


main()
