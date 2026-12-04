# Patch de diagnostico para dependencia de captura de tela MSS.
# Mantem o modulo original; nao altera a captura nem outras funcoes.
# Este arquivo apenas torna a mensagem de falta do MSS mais clara.

from importlib.util import find_spec

def diagnostico_mss():
    if find_spec("mss") is None:
        return ("A biblioteca 'mss' nao esta instalada no Python que executa o Jarvis. "
                "Feche o Jarvis e execute instalar_mss.bat na pasta principal do projeto.")
    return "MSS instalado e importavel."
