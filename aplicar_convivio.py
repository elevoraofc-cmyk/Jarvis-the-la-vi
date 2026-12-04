"""Aplica tudo de uma vez. Rode DENTRO da pasta do Jarvis (onde está o main.py):  python aplicar_convivio.py

  1. convívio: liga no main.py o módulo que percebe quando você sai/volta e conhece as pessoas da casa
  2. câmera: liga o vigia que testa índices/métodos e insiste ~2,5 min (estava escrito, mas nada chamava)
  3. instância única: ao abrir, fecha outra cópia escondida do Jarvis (ela segura câmera e microfone)
  4. câmera mais leve: comprime no máx. 2 imagens/s quando ninguém está analisando

NÃO altera nada de voz, microfone, respostas ou configuração de áudio.
Backups: main.py.bak_conv, screen_processor.py.bak_conv.  Pode rodar de novo sem duplicar."""
import py_compile, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN, SP = ROOT / "main.py", ROOT / "actions" / "screen_processor.py"

IMP_A = "from core                      import undo as undo_stack\n"
IMP_N = IMP_A + "from core                      import convivio as _convivio_core\n"
INI_A = "        self._proactive        = ProactiveEngine()\n"
INI_N = INI_A + "        self._convivio         = _convivio_core.start(self)   # v22-convivio: sai/volta e pessoas da casa\n"

CAM_A = '''                self.ui.write_log("SYS: Não foi possível iniciar a webcam automaticamente.")
'''
CAM_N = CAM_A + '''            # v22-camera: vigia que testa todos os índices/métodos e insiste por ~2,5 min
            try:
                from core import camera_auto
                camera_auto.iniciar(self.ui)
            except Exception as _ca_exc:
                print(f"[CameraAuto] não iniciou: {_ca_exc}")
'''

MAIN_A = "def main():\n    try:\n        _memoria.iniciar()          # memória infinita: banco local + nuvem\n"
MAIN_N = ("def main():\n    # v22-inst: uma cópia só — fecha outra que esteja escondida segurando câmera/microfone\n"
          "    try:\n        from core.instancia import garantir_instancia_unica\n"
          "        garantir_instancia_unica()\n    except Exception as _inst_exc:\n"
          "        print(f\"[Instância] {_inst_exc}\")\n"
          "    try:\n        _memoria.iniciar()          # memória infinita: banco local + nuvem\n")

SP_A = "        if not boost or self._n % 6 == 0 or self._latest is None:\n"
SP_N = ("        _agora = time.monotonic()   # v22-inst: sem ninguém pedindo, comprime no máx. 2 imagens/s\n"
        "        if (self._latest is None or (boost and self._n % 6 == 0)\n"
        "                or (not boost and _agora - getattr(self, \"_enc_em\", 0.0) >= 0.5)):\n"
        "            self._enc_em = _agora\n")


def fail(m):
    print("ERRO:", m); sys.exit(1)


def aplicar(path: Path, trocas: list, mark: str, ok: str):
    s = path.read_text(encoding="utf-8")
    if mark in s:
        print(f"{path.name}: {mark} já aplicado."); return
    for velho, _ in trocas:
        if s.count(velho) != 1:
            fail(f"ponto de encaixe de '{mark}' não encontrado em {path.name} (versão diferente?). Nada foi alterado.")
    bak = path.with_name(path.name + ".bak_conv")
    if not bak.exists():
        shutil.copy2(path, bak)
    for velho, novo in trocas:
        s = s.replace(velho, novo)
    path.write_text(s, encoding="utf-8")
    try:
        py_compile.compile(str(path), doraise=True)
    except Exception as e:
        shutil.copy2(bak, path)
        fail(f"{path.name} não compilou; restaurei o backup: {e}")
    print(f"{path.name}: {ok}")


if __name__ == "__main__":
    if not MAIN.exists() or not SP.exists():
        fail("rode dentro da pasta do Jarvis (onde fica o main.py)")
    for f in ("core/convivio.py", "core/instancia.py", "core/camera_auto.py", "plugins/convivio.py", "plugins/convivio_saida.py"):
        if not (ROOT / f).exists():
            fail(f"copie primeiro a pasta do pacote para dentro da pasta do Jarvis (falta {f})")
    aplicar(MAIN, [(IMP_A, IMP_N), (INI_A, INI_N)], "v22-convivio", "convívio ligado.")
    aplicar(MAIN, [(CAM_A, CAM_N)], "v22-camera", "vigia da câmera ligado.")
    aplicar(MAIN, [(MAIN_A, MAIN_N)], "v22-inst", "proteção contra cópia duplicada ligada.")
    aplicar(SP, [(SP_A, SP_N)], "v22-inst", "câmera mais leve.")
    print("\nPronto. ANTES de abrir o Jarvis: Ctrl+Shift+Esc > aba Detalhes > encerre todos os python.exe e pythonw.exe.")
    print("Depois abra o Jarvis, fique sozinho na frente da câmera e diga: \"Jarvis, me conheça.\"")
