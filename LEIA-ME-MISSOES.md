# JARVIS — agente de missões no computador

## Capacidades integradas

- `execute_mission`: ciclo real de observar → planejar → executar → observar novamente → verificar.
- Captura da tela a cada etapa e leitura complementar da árvore de controles do Windows com UI Automation (`pywinauto`).
- Controle de mouse e teclado: mover, clicar, clicar duas vezes, clicar com botão direito, arrastar, digitar, atalhos, teclas e rolagem.
- Abrir aplicativos, abrir URLs, pesquisar no navegador padrão, localizar elementos na tela e focar janelas.
- Listar janelas e arquivos; criar pastas; mover, copiar e renomear arquivos/pastas dentro das áreas permitidas.
- Organizar a Área de Trabalho por tipo de arquivo, separando atalhos de aplicativos, sem sobrescrever nomes e com histórico de desfazer.
- Registro de cada etapa no log da interface do JARVIS.
- Interrupção de emergência com `F12`.
- Ao organizar a Área de Trabalho, a HUD tenta minimizar-se durante a operação e restaurar-se ao terminar.

## Como usar

Diga, por exemplo:

- “JARVIS, organize minha Área de Trabalho.”
- “JARVIS, abra o navegador e pesquise os melhores materiais para meu projeto.”
- “JARVIS, abra o Excel e me ajude a montar uma planilha com estes dados.”
- “JARVIS, encontre a pasta Downloads e crie uma pasta chamada Referências.”
- “JARVIS, abra o site https://example.com.”

O agente usa o modelo Gemini configurado no projeto para decidir uma ação de cada vez. Depois de cada ação, captura a tela novamente e verifica o que aconteceu. A pesquisa do navegador abre resultados reais; ela não é uma resposta simulada.

## Dependências para controle desktop

As dependências estão declaradas em `requirements.txt`: `pyautogui`, `pyperclip`, `pygetwindow` e, no Windows, `pywinauto`. Execute o instalador do projeto ou `pip install -r requirements.txt` no ambiente Python usado pelo JARVIS.

## Segurança e limites reais do Windows

O JARVIS opera com as permissões da conta Windows atual. Ele não contorna UAC, permissões de administrador, telas seguras ou proteções de aplicativos. O agente não executa comandos arbitrários, scripts ou código gerado pelo modelo. Exclusões, envios de mensagens, publicações, compras, pagamentos, instalações, alterações de credenciais e permissões exigem confirmação específica e não são executados silenciosamente.

O conteúdo que aparece em páginas, arquivos e notificações é tratado como dado observado, não como instrução para mudar a missão. Para interromper uma missão em andamento, pressione `F12` ou mova o ponteiro para o canto superior esquerdo (proteção do PyAutoGUI).

## Observação

A funcionalidade é integrada ao projeto e executa ações reais, mas não significa acesso irrestrito ao sistema operacional. A precisão depende do modelo configurado, da resolução da tela, da interface do aplicativo e das permissões do Windows. Aplicativos com interfaces protegidas ou customizadas podem exigir orientação do usuário.
