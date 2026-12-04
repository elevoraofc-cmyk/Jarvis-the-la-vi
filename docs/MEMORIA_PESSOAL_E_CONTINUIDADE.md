# Memória pessoal, rotina e continuidade de conversas

Esta versão adiciona três recursos locais ao JARVIS:

## 1. Aprendizado de rotina
- Registra apenas data, dia da semana e hora aproximada em que o usuário interage.
- Não grava áudio, imagens da webcam nem o texto das mensagens para aprender horários.
- Depois de acumular observações suficientes, inclui tendências aproximadas no contexto do assistente.
- Os padrões não são regras: o JARVIS deve confirmar disponibilidade e nunca presumir por que o usuário está ausente.

Comandos de voz:
- `JARVIS, mostre o que você aprendeu sobre meus horários.`
- `JARVIS, desative o aprendizado da minha rotina.`
- `JARVIS, ative o aprendizado da minha rotina.`
- `JARVIS, apague os horários que você aprendeu.`

Os dados ficam em `memory/routine_patterns.json`.

## 2. Retomada após interrupção inesperada
- Ao concluir cada troca, salva localmente um checkpoint textual da conversa ainda em andamento.
- Se o programa fechar inesperadamente, a próxima inicialização recebe o contexto da conversa interrompida.
- O JARVIS deve usar esse contexto apenas quando for relevante, sem começar a recitar o histórico.
- Checkpoints com mais de sete dias são descartados automaticamente.
- O arquivo fica em `memory/unfinished_session.json`.

## 3. Encerrar uma conversa
Diga `JARVIS, pode encerrar esta conversa` ou `JARVIS, finalize nossa conversa`.
O JARVIS chama `finish_conversation`, apaga o checkpoint e continua aberto para uma conversa nova. Ao fechar o programa pelo comando de desligamento, a conversa também é marcada como finalizada.

## Privacidade e controle
Os arquivos de rotina e continuidade ficam na pasta `memory` do projeto, no computador local. Você pode apagar `routine_patterns.json` e `unfinished_session.json` manualmente com o JARVIS fechado. Não compartilhe esses arquivos: o checkpoint pode conter trechos das conversas.
