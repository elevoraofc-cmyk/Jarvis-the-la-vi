# JARVIS para Android (APK)

App nativo com a **barrinha flutuante** igual à do PC, por cima de qualquer app:

- **Toque no meio** → abre o JARVIS.
- **Segure e arraste** → move a barrinha (ela lembra a posição).
- **Microfone** → fala com o JARVIS sem abrir nada. Fica **verde** enquanto ouve;
  toque de novo para parar (desliga sozinho depois de 2 minutos parado).

Usa o mesmo Gemini ao vivo, a mesma voz, memória e agenda do PC.

## Como gerar o APK (o GitHub faz sozinho)
1. Suba a pasta `android/` e o arquivo `.github/workflows/android.yml` para o repositório.
2. Na aba **Actions** do GitHub aparece "APK do JARVIS (Android)" rodando (uns 5 minutos).
3. Quando ficar verde, o APK está em **Releases → JARVIS Android → JARVIS.apk**:
   `https://github.com/elevoraofc-cmyk/Jarvis-the-la-vi/releases/download/android/JARVIS.apk`

## Instalar no celular
1. Abra o link acima no celular e baixe o `JARVIS.apk`.
2. Toque no arquivo. Se pedir, permita "instalar apps desconhecidos" para o Chrome/Arquivos.
3. Abra o JARVIS e permita **microfone**, **câmera** e **notificações**.
4. Ele pede **"Sobrepor a outros apps"**: ative para o JARVIS e volte.
5. Na primeira vez, conecte: no app do Chrome, ⚙ → **Copiar código**; no app novo, cole o
   código na tela de conexão (segure no campo → Colar) e toque **Conectar**.
6. Saia do app (botão início): a barrinha aparece no topo da tela.

A notificação "JARVIS · Barrinha ativa" é obrigatória no Android para usar o microfone
em segundo plano. "Fechar barrinha" nela desliga tudo até você abrir o app de novo.

Se o celular fechar o JARVIS sozinho depois de um tempo, em Configurações → Apps → JARVIS →
Bateria, escolha **Sem restrições**.
