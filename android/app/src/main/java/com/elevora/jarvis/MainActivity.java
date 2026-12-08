package com.elevora.jarvis;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Tela principal: o mesmo app do JARVIS (GitHub Pages) dentro do aplicativo.
 * Ao sair do app, a barrinha flutuante aparece por cima das outras telas.
 */
public class MainActivity extends Activity {

    private static final String APP_URL = "https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/";
    private WebView web;
    private boolean perguntouSobreposicao = false;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(Color.parseColor("#07090f"));
        getWindow().setNavigationBarColor(Color.parseColor("#07090f"));

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#07090f"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String url) {
                copiarConfig();
                // O som do Gemini toca por um AudioContext que o WebView cria
                // "suspenso". Qualquer toque na tela destrava, e ele é
                // destravado de novo sempre que uma resposta chega.
                v.evaluateJavascript(
                        "(function(){if(window.__jarvisSom)return;window.__jarvisSom=1;"
                        + "function d(){try{if(typeof ativarAudio==='function')ativarAudio();}catch(e){}"
                        + "try{if(window.audioCtx&&audioCtx.state!=='running')audioCtx.resume();}catch(e){}}"
                        + "['touchstart','pointerdown','click','keydown'].forEach(function(t){"
                        + "document.addEventListener(t,d,{capture:true,passive:true});});"
                        + "setInterval(function(){try{if(typeof audioCtx!=='undefined'&&audioCtx&&audioCtx.state==='suspended')audioCtx.resume();}catch(e){}},700);"
                        + "})()", null);
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            // Microfone/câmera do app (o próprio app já pede ao usuário).
            @Override public void onPermissionRequest(final PermissionRequest r) {
                runOnUiThread(() -> r.grant(r.getResources()));
            }
        });
        setContentView(web);

        String url = APP_URL;
        Intent i = getIntent();
        if (i != null && i.getData() != null && "https".equals(i.getData().getScheme())) url = i.getData().toString();
        if (b != null) web.restoreState(b);
        else web.loadUrl(url);

        pedirPermissoes();
    }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (i != null && i.getData() != null && "https".equals(i.getData().getScheme())) web.loadUrl(i.getData().toString());
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override protected void onResume() {
        super.onResume();
        web.onResume();
        // O serviço é iniciado com o app NA TELA: é a única hora em que o
        // Android deixa ele ganhar o direito de usar o microfone em segundo plano.
        if (podeBarra()) {
            BolhaService srv = BolhaService.instancia;
            if (srv == null) BolhaService.enviar(this, BolhaService.ACAO_ESCONDER);
            else srv.esconder();
        } else if (!perguntouSobreposicao && temMicrofone()) {
            perguntouSobreposicao = true;
            pedirSobreposicao();
        }
    }

    @Override protected void onPause() {
        copiarConfig();
        super.onPause();
    }

    @Override protected void onStop() {
        super.onStop();
        web.onPause();      // a página solta câmera/microfone: a barrinha usa o microfone sozinha
        BolhaService srv = BolhaService.instancia;
        if (srv != null && !isChangingConfigurations()) srv.mostrar();
    }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);       // não fecha o JARVIS: só vai para a barrinha
    }

    // ── Permissões ──────────────────────────────────────────────────────────

    private boolean temMicrofone() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean podeBarra() {
        return Settings.canDrawOverlays(this) && temMicrofone();
    }

    private void pedirPermissoes() {
        List<String> faltam = new ArrayList<>();
        if (!temMicrofone()) faltam.add(Manifest.permission.RECORD_AUDIO);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
            faltam.add(Manifest.permission.CAMERA);
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            faltam.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!faltam.isEmpty()) requestPermissions(faltam.toArray(new String[0]), 1);
    }

    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        super.onRequestPermissionsResult(code, perms, res);
        if (temMicrofone() && !Settings.canDrawOverlays(this) && !perguntouSobreposicao) {
            perguntouSobreposicao = true;
            pedirSobreposicao();
        } else if (podeBarra() && BolhaService.instancia == null) {
            BolhaService.enviar(this, BolhaService.ACAO_ESCONDER);
        }
    }

    private void pedirSobreposicao() {
        new AlertDialog.Builder(this)
                .setTitle("Barrinha do JARVIS")
                .setMessage("Para a barrinha do JARVIS aparecer por cima dos outros apps, ative "
                        + "\"Sobrepor a outros apps\" (ou \"Exibir sobre outros apps\") para o JARVIS na próxima tela.")
                .setPositiveButton("Ativar", (d, w) -> {
                    try {
                        startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                                Uri.parse("package:" + getPackageName())));
                    } catch (Exception ignored) { }
                })
                .setNegativeButton("Agora não", null)
                .show();
    }

    // ── Copia o pareamento do app (feito pelo QR code) para a barrinha ──────

    private void copiarConfig() {
        if (web == null) return;
        web.evaluateJavascript(
                "(function(){try{return JSON.stringify({c:localStorage.getItem('jarvis_cfg'),"
                        + "v:localStorage.getItem('jarvis_voice_name')||localStorage.getItem('jarvis_voz_nome')})}"
                        + "catch(e){return ''}})()",
                valor -> {
                    try {
                        if (valor == null || valor.equals("null") || valor.length() < 3) return;
                        String json = new JSONArray("[" + valor + "]").getString(0);
                        JSONObject o = new JSONObject(json);
                        String cfg = o.optString("c", "");
                        if (cfg.isEmpty() || cfg.equals("null")) return;
                        new JSONObject(cfg);               // confere que é válido
                        android.content.SharedPreferences.Editor e =
                                getSharedPreferences(Nuvem.PREFS, MODE_PRIVATE).edit().putString("cfg", cfg);
                        String v = o.optString("v", "");
                        if (!v.isEmpty() && !v.equals("null")) {
                            // o app guarda com JSON.stringify: "\"Charon\""
                            if (v.startsWith("\"")) v = new JSONArray("[" + v + "]").getString(0);
                            e.putString("voz", v);
                        }
                        e.apply();
                    } catch (Exception ignored) { }
                });
    }
}
