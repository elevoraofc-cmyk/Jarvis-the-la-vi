# JARVIS — pílula flutuante para Android

Aplicativo complementar nativo. Não altera os arquivos do PWA nem o código da câmera existente.

## Gerar o APK
1. Abra a pasta `android-overlay` no Android Studio.
2. Aguarde a sincronização do Gradle.
3. Use **Build > Build Bundle(s) / APK(s) > Build APK(s)**.

## Ativar no celular
1. Instale o APK.
2. Abra **JARVIS Flutuante**.
3. Toque em **ATIVAR PÍLULA FLUTUANTE**.
4. Autorize **Aparecer sobre outros apps** nas configurações do Android.
5. Volte ao app. Arraste a pílula para reposicionar e toque nela para abrir o JARVIS.
6. O botão à direita também abre o JARVIS. A captura de áudio começa somente com o JARVIS em primeiro plano, respeitando as permissões do Android.

A pílula depende do serviço em primeiro plano e da permissão de sobreposição. Alguns fabricantes podem encerrar serviços por economia de bateria.
