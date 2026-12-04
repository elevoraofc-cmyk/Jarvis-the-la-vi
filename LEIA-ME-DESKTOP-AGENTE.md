# JARVIS — aplicativo Windows com ícone próprio

## Aplicativo sem CMD

1. Execute `BUILD_JARVIS_EXE.bat` uma vez. Ele cria `dist/JARVIS/JARVIS.exe` usando PyInstaller `--windowed`, com o ícone `config/jarvis.ico`.
2. Execute `INSTALAR_JARVIS_DESKTOP.bat` uma vez. Ele cria atalhos no Desktop, Menu Iniciar e Inicialização do Windows, todos apontando diretamente para o EXE compilado.
3. Depois, abra pelo ícone JARVIS na Área de Trabalho, Menu Iniciar ou pela inicialização do Windows. Não é necessário entrar na pasta do projeto.


O atalho de uso diário aponta diretamente para o EXE gráfico, sem CMD e sem janela do Python. A build `--windowed` não cria console para o programa.


`DESATIVAR_INICIALIZACAO_JARVIS.bat` remove somente o atalho da Inicialização do Windows.


## Agente

O projeto inclui `actions/mission_agent.py`, registrado pelo carregador de ações. Ele executa missões de múltiplas etapas, observa a tela entre etapas e registra progresso na HUD. Ações sensíveis (envio, compra, pagamento, instalação, exclusões e mudanças de credenciais/permissões) pedem confirmação. F12 interrompe uma missão.


## Privacidade

A build local inclui a pasta `config`, que pode conter chaves e tokens. Não compartilhe `dist/JARVIS` ou o EXE resultante sem revisar e remover segredos.
