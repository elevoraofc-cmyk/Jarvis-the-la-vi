# Atualização — autonomia e controle desktop

Esta versão integra o agente de missões ao registro de ferramentas do JARVIS.

## O que foi atualizado
- Planejamento visual em ciclo: captura de tela, decisão de uma ação, execução real e nova captura para verificar.
- Controle real de mouse e teclado, incluindo arrastar, digitar, atalhos, rolagem e cliques.
- Abertura de aplicativos e URLs, pesquisa no navegador, foco/listagem de janelas e localização de elementos visuais.
- Operações de arquivos e pastas: listar, localizar, consultar, criar pastas, mover, copiar e renomear.
- Organização da Área de Trabalho por tipos, com categoria separada para atalhos de aplicativos e histórico de desfazer.
- Minimização da HUD durante a organização da Área de Trabalho e tentativa de restauração ao final.
- Interrupção de emergência por F12.
- Regras de confirmação para ações externas, destrutivas ou de segurança.
- Instruções de autonomia e iniciativa atualizadas no prompt central.

## Remoção da mesa de projeção
Foram removidos os módulos, plugins, configurações, rotinas e documentação dedicados à mesa de projeção. O laboratório de simulações 3D independente foi preservado.

## Limites importantes
O agente usa as permissões da sessão Windows atual. Não contorna UAC, telas seguras, permissões administrativas ou proteções de aplicativos. Não executa scripts/comandos arbitrários gerados pelo modelo. Ações como apagar, enviar, publicar, comprar, pagar, instalar ou alterar credenciais/permissões exigem confirmação.

## Como testar
1. Extraia o ZIP.
2. Execute o inicializador habitual do JARVIS.
3. Diga: “JARVIS, organize minha Área de Trabalho.”
4. Observe as ações e pressione F12 se precisar interromper.
5. Teste também: “Abra o navegador e pesquise ...” ou “Abra o aplicativo Calculadora”.

O controle desktop requer as dependências declaradas em `requirements.txt` e uma sessão gráfica ativa no Windows.
