"""Atualização 4: documentos bonitos (Word, PDF, PowerPoint, Excel, código) + tela (ler texto, pular anúncios).
Rode DENTRO da pasta do Jarvis (onde está o main.py), depois de copiar o conteúdo do pacote por cima:
    python aplicar_v4.py            (instala o que faltar e liga o texto novo no prompt)
    python aplicar_v4.py --sem-pip  (não instala nada)
Backup: core/prompt.txt.bak_v4. Pode rodar de novo sem duplicar. NÃO mexe em voz, áudio nem no main.py."""
import importlib, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROMPT, REQ = ROOT / "core" / "prompt.txt", ROOT / "requirements.txt"
PRECISA = ["core/docs_estilo.py", "core/documentos.py", "core/tela.py", "plugins/documentos.py", "plugins/tela.py", "core/prompt_v23.txt"]
PACOTES = {"reportlab": "reportlab>=4,<5", "docx": "python-docx", "openpyxl": "openpyxl", "pptx": "python-pptx",
           "mss": "mss>=9,<11", "pyautogui": "pyautogui", "PIL": "pillow>=10,<13", "psutil": "psutil>=5.9,<8", "numpy": "numpy>=1.24,<3"}


def fail(m):
    print("ERRO:", m); sys.exit(1)


def main():
    if not (ROOT / "main.py").exists() or not PROMPT.exists():
        fail("rode dentro da pasta do Jarvis (onde fica o main.py)")
    falta = [f for f in PRECISA if not (ROOT / f).exists()]
    if falta:
        fail("copie primeiro o conteúdo do pacote para a pasta do Jarvis (faltam: " + ", ".join(falta) + ")")
    # 1) requirements.txt
    if REQ.exists() and "reportlab" not in REQ.read_text(encoding="utf-8"):
        with REQ.open("a", encoding="utf-8") as f:
            f.write("\n# v23 — documentos: PDF com visual profissional\nreportlab>=4,<5\n")
        print("requirements.txt: reportlab acrescentado.")
    # 2) dependências
    if "--sem-pip" not in sys.argv:
        faltando = []
        for mod, pip in PACOTES.items():
            try:
                importlib.import_module(mod)
            except Exception:
                faltando.append(pip)
        if faltando:
            print("Instalando:", ", ".join(faltando), "(pode levar um minuto)...")
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", *faltando])
            if r.returncode != 0:
                print("AVISO: o pip falhou. Rode manualmente:  python -m pip install " + " ".join(faltando))
        else:
            print("Dependências: tudo já instalado.")
    # 3) prompt
    p = PROMPT.read_text(encoding="utf-8")
    if "[SCREEN AND FILES]" in p:
        print("prompt.txt: já aplicado.")
    else:
        shutil.copy2(PROMPT, PROMPT.with_name("prompt.txt.bak_v4"))
        PROMPT.write_text(p.rstrip() + "\n" + (ROOT / "core" / "prompt_v23.txt").read_text(encoding="utf-8"), encoding="utf-8")
        print("prompt.txt: regras de tela e arquivos acrescentadas.")
    print("\nPronto. Reinicie o Jarvis. Teste: \"Jarvis, cria um documento Word bonito sobre ...\" ou \"Jarvis, lê o que está na tela\".")


main()
