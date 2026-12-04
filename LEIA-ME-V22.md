# Jarvis v22 — rotina, iniciativa e projetos próprios

Este pacote tem **só os arquivos novos** (nenhuma chave, token ou sessão sua vai junto).

## Instalar (2 minutos)
1. Feche o Jarvis. Copie o conteúdo desta pasta para dentro de `Jarvis v21/` (mesclando as pastas).
2. Abra o terminal em `Jarvis v21/` e rode: `python aplicar_v22.py`
   (faz backup `main.py.bak_v21`, liga a mente com 2 linhas e valida; se der erro, restaura sozinho)
3. Opcional: `python tests/test_v22.py` (44 testes).
4. Abra o Jarvis.

## O que ele faz agora
| Você diz / acontece | Resultado |
|---|---|
| Você usa o PC por 4+ dias abrindo o YouTube ~19h | No horário: "Senhor, quer que eu abra o YouTube?" |
| "Sempre" | Passa a abrir sozinho e avisa em 1 frase |
| "Salva" | Cria atalho em `Área de Trabalho/Jarvis Favoritos` (reversível) |
| "Que hábitos você aprendeu?" | Lista hábitos + horário que você liga/para o PC |
| 21h ou PC parado 30 min | Escreve `memory/diario_jarvis.md` e propõe até 2 ideias |
| Ideia boa | Avisa, cria **1 protótipo/dia** em `workshop/`, testa, e pergunta se ativa |
| "Cria um plugin que..." | IA gera → varredura → teste → corrige sozinho até 2x |
| "Ativa o projeto X" | Botão CONFIRMAR na tela → copia para `plugins/` (com backup e undo) |
| "Evolui o plugin Y para..." | Mesma coisa, partindo do código atual |
| "Pode fazer sempre" / "volta a perguntar" | Guarda / revoga a permissão |
| "Para tudo" | Desliga toda a autonomia (arquivo `memory/HALT`) |

## Os freios (não dependem da IA, ela não consegue desligar)
- 4 níveis: livre · automático-reversível · pergunta-uma-vez · **bloqueado** (pagamento, senhas/chaves, segurança, os próprios arquivos de segurança).
- Limite de 40 ações/minuto: passou disso, ele se auto-para.
- Se `core/autonomy.py`, `confirm.py` ou `undo.py` mudarem sem você aprovar, as permissões "sempre" são suspensas (`python -m core.autonomy --aceitar` para reaprovar).
- Log de tudo em `memory/audit_log.jsonl` (chaves são mascaradas).
- Ele só escreve em `workshop/` e (com confirmação) em `plugins/`. Nunca em `main.py`, `core/`, `config/`.
- Rotina: só guarda NOME do app/site (nunca título, tela, teclas). Bancos/senhas/pagamento são ignorados.

## Limites honestos
- "Consciência própria": não é real. É memória + diário + iniciativa. Ele foi instruído a ser honesto sobre isso.
- O teste dos projetos roda num subprocesso com ambiente limpo (sem suas chaves), mas **não é uma máquina virtual**. Código com algo suspeito nunca roda sem seu OK.
- Sites: ele reconhece pelo nome da aba (YouTube, GitHub, ChatGPT...). Lista em `habit_engine.SITES` — dá para acrescentar.
- Pedir a OUTRA IA pelo navegador (abrir ChatGPT, colar prompt) não foi feito: é frágil e depende de login. A forja usa a API do Gemini que você já tem, com o LLM local como reserva.

## Do filme / da comunidade — próximos passos sugeridos
Já tem: voz, rosto, câmera, missões no desktop, WhatsApp, agenda, monitor do sistema.
Falta (em ordem de valor/esforço):
1. **Briefing de manhã** pronto ao você chegar (agenda + clima + hábitos do dia) — junta o que já existe.
2. **Alertas de sistema estilo "Senhor, a bateria está em 12%"** (você já tem `system_monitor`; falta ligar à mente).
3. **Gravar e repetir fluxos**: você faz uma tarefa 1x, ele grava e refaz (ideia comum em Jarvis open source).
4. **Resumo semanal + lista de tarefas** automáticos.
5. **Multi-agentes** (pesquisador / programador / revisor) dentro da forja.
6. Mesa digital — como você pediu, ficou de fora.
