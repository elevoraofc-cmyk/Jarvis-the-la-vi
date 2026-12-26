# Integração ComandoVoz ↔ JARVIS

Este diretório registra a integração incremental. O JARVIS continua sendo o aplicativo principal.

## Estado desta branch

| Recurso | Estado | Observação |
|---|---|---|
| Gerar imagem | Experimental | Ação create_image; depende de Codex CLI autenticado e da disponibilidade da ferramenta de imagem na conta. |
| Abrir imagem no Paint | Implementado | open_image_in_paint; abre arquivo existente sem sobrescrever. |
| Criar desenho e abrir no Paint | Implementado (vetorial/raster simples) | draw_in_paint; aceita traços e formas, gera PNG e abre no Paint. Não equivale ao pintor multiagente original. |
| Mascote flutuante | Pendente | Requer adaptar a janela do ComandoVoz de PySide6 para PyQt6 ou isolar o processo e desenhar IPC. |
| Escuta contínua / Whisper / interrupção | Pendente | O JARVIS já possui pipeline de voz próprio; integração requer compatibilização, não duplicar microfones. |
| Pintor multiagente do ComandoVoz | Pendente | O módulo original automatiza a interface clássica do Paint do Windows 10 em português e depende de UI Automation, COM e geometria específica. |
| Agentes de desktop / controle Windows | Pendente | Mapear as ações já existentes no JARVIS antes de portar para evitar comandos duplicados ou permissões excessivas. |
| Volume por aplicativo / mídia | Pendente | Comparar com os controles de áudio atuais e manter restauração segura dos níveis. |
| Casa inteligente Alexa/Tuya | Pendente | Credenciais e configuração devem ser opt-in e armazenadas localmente; nunca copiar chaves do projeto de origem. |
| PDF / slides / documentos | Pendente | Portar por recurso, verificando dependências e preservando os arquivos do JARVIS. |
| MCP server | Pendente | Definir autenticação local, permissões e escopo antes de expor controle do computador. |

## Decisão de interface

O JARVIS atual usa PyQt6. O ComandoVoz usa PySide6 e QtWebEngine. Não importar as duas bindings Qt no mesmo processo. A implementação do mascote deve ser portada para PyQt6 (incluindo o componente web, se mantido) ou executada num processo separado com IPC restrito. A troca da janela principal só deve ocorrer quando o adaptador preservar integralmente o contrato público de JarvisUI usado por JarvisLive.

## Segurança e compatibilidade

- Não importar nem versionar config/api_keys.json, tokens OAuth, memória, bancos de dados, perfis de voz ou credenciais de Alexa/Tuya.
- Ações de energia, exclusão, instalação, pagamentos, mensagens e automação externa exigem confirmação explícita e interrupção acessível.
- O pintor original depende de detalhes do Paint clássico do Windows 10, idioma português e automação UIA; não presumir compatibilidade com Paint novo/Windows 11.
- O ComandoVoz informa que parte do material de treino do chamado usa ESC-50 sob CC BY-NC; não redistribuir esse material como se fosse MIT. Manter avisos e licenças de terceiros.
- Os recursos externos (Codex, Claude, Gemini, Alexa, Tuya) dependem de conta, disponibilidade, limites e/ou credenciais do usuário. Não são ilimitados nem necessariamente gratuitos.

## Próximas etapas para a integração completa

1. Implementar e testar um adaptador de mascote PyQt6 que mantenha todos os sinais, propriedades e callbacks esperados por JarvisLive.
2. Rodar a aplicação com o adaptador sem desativar HUD, câmera, laboratório 3D, plugins ou integração móvel.
3. Portar o pintor multiagente em módulos isolados e validar em Windows 10/11, com cancelamento e restauração de foco.
4. Integrar áudio/Whisper somente depois de mapear o pipeline atual e garantir que exista um único proprietário do microfone.
5. Portar cada família de ações com permissões mínimas, confirmações e testes automatizados.
6. Executar testes de inicialização, reconexão, encerramento, voz, câmera, Paint, geração de imagens e regressão no Windows real.

Esta branch não deve ser mesclada como uma atualização completa até que os testes acima sejam concluídos.
