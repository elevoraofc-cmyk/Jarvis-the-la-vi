package com.elevora.jarvis;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.media.audiofx.AcousticEchoCanceler;
import android.media.audiofx.NoiseSuppressor;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.LinkedBlockingQueue;

import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import okio.ByteString;

/**
 * Conversa por voz com o JARVIS usando o Gemini Live — o mesmo motor e a
 * mesma voz do PC. O microfone vai direto para o Gemini e a resposta volta
 * em áudio, sem abrir o app.
 */
public final class VozAoVivo {

    public interface Ouvinte {
        void estado(boolean ativo);
        void falando(boolean falando);
        void erro(String msg);
        void info(String msg);
    }

    private static final String[] MODELOS = {
            "models/gemini-3.8-live",
            "models/gemini-3.1-flash-live-preview",
            "models/gemini-2.5-flash-native-audio-preview-12-2025",
    };
    private static final String[] VOZES = {"Charon", "Puck", "Kore", "Fenrir", "Aoede", "Orus", "Iapetus",
            "Schedar", "Alnilam", "Sadaltager", "Rasalgethi", "Algenib", "Enceladus", "Umbriel", "Achird",
            "Zubenelgenubi", "Gacrux", "Zephyr", "Leda", "Callirrhoe", "Autonoe", "Algieba", "Despina",
            "Erinome", "Laomedeia", "Achernar", "Pulcherrima", "Vindemiatrix", "Sadachbia", "Sulafat"};
    private static final long OCIOSO_MS = 120_000;   // desliga sozinho depois de 2 min parado

    private final Context ctx;
    private final Ouvinte ouvinte;
    private volatile boolean ativo = false;
    private volatile WebSocket ws;
    private volatile AudioRecord rec;
    private volatile AudioTrack track;
    private final LinkedBlockingQueue<byte[]> filaAudio = new LinkedBlockingQueue<>();
    private volatile long ultimaAtividade;
    private volatile int tentativa = 0;
    private Nuvem nuvem;
    private String sistema;
    private final StringBuilder falaUsuario = new StringBuilder();
    private final StringBuilder falaJarvis = new StringBuilder();
    private volatile String ultimoMotivo = "";
    private volatile boolean ouviuAlgo = false;

    public VozAoVivo(Context ctx, Ouvinte ouvinte) {
        this.ctx = ctx.getApplicationContext();
        this.ouvinte = ouvinte;
    }

    public boolean ativo() { return ativo; }

    private SharedPreferences prefs() { return ctx.getSharedPreferences(Nuvem.PREFS, Context.MODE_PRIVATE); }

    private String voz() {
        String v = prefs().getString("voz", "Charon");
        for (String x : VOZES) if (x.equals(v)) return v;
        return "Charon";
    }

    /** Lista de modelos começando pelo que funcionou da última vez. */
    private String modelo(int i) {
        String ok = prefs().getString("live_modelo", MODELOS[0]);
        if (i == 0) return ok;
        int k = 0;
        for (String m : MODELOS) {
            if (m.equals(ok)) continue;
            if (++k == i) return m;
        }
        return null;
    }

    public void ligar() {
        if (ativo) return;
        nuvem = Nuvem.carregar(ctx);
        if (nuvem == null) {
            ouvinte.erro("Abra o app do JARVIS e conecte com o QR code do PC primeiro.");
            return;
        }
        ativo = true;
        tentativa = 0;
        ultimaAtividade = System.currentTimeMillis();
        ouvinte.estado(true);
        ouvinte.info("Conectando…");
        new Thread(() -> {
            sistema = nuvem.sistema();
            conectar();
        }, "jarvis-conectar").start();
    }

    public void desligar() {
        if (!ativo) return;
        ativo = false;
        pararMicrofone();
        WebSocket w = ws;
        ws = null;
        if (w != null) w.close(1000, "fim");
        pararSaida();
        salvarTurno();
        ouvinte.falando(false);
        ouvinte.estado(false);
    }

    // ── Gemini Live ─────────────────────────────────────────────────────────

    private void conectar() {
        final String m = modelo(tentativa);
        if (m == null || !ativo) {
            if (ativo) {
                ouvinte.erro("O Gemini ao vivo não conectou"
                        + (ultimoMotivo.isEmpty() ? "." : ": " + ultimoMotivo));
                desligar();
            }
            return;
        }
        Request q = new Request.Builder()
                .url("wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key="
                        + nuvem.chaveGemini())
                .build();
        final boolean[] prontoRef = {false};
        ws = Nuvem.HTTP.newWebSocket(q, new WebSocketListener() {
            private boolean pronto = false;

            @Override public void onOpen(WebSocket s, Response r) {
                try {
                    JSONObject setup = new JSONObject()
                            .put("model", m)
                            .put("generationConfig", new JSONObject()
                                    .put("responseModalities", new JSONArray().put("AUDIO"))
                                    .put("speechConfig", new JSONObject().put("voiceConfig", new JSONObject()
                                            .put("prebuiltVoiceConfig", new JSONObject().put("voiceName", voz())))))
                            .put("systemInstruction", new JSONObject().put("parts",
                                    new JSONArray().put(new JSONObject().put("text", sistema))))
                            .put("tools", Nuvem.ferramentas())
                            .put("inputAudioTranscription", new JSONObject())
                            .put("outputAudioTranscription", new JSONObject());
                    s.send(new JSONObject().put("setup", setup).toString());
                } catch (Exception e) {
                    s.close(1000, "setup");
                }
            }

            @Override public void onMessage(WebSocket s, String texto) { tratar(s, texto); }

            @Override public void onMessage(WebSocket s, ByteString bytes) { tratar(s, bytes.utf8()); }

            private void tratar(WebSocket s, String bruto) {
                if (s != ws) return;
                try {
                    JSONObject msg = new JSONObject(bruto);
                    if (msg.has("setupComplete")) {
                        pronto = true;
                        prontoRef[0] = true;
                        ouvinte.info("Pode falar");
                        prefs().edit().putString("live_modelo", m).apply();
                        iniciarSaida();
                        iniciarMicrofone();
                        return;
                    }
                    JSONObject tc = msg.optJSONObject("toolCall");
                    if (tc != null) {
                        JSONArray calls = tc.optJSONArray("functionCalls");
                        JSONArray resps = new JSONArray();
                        if (calls != null) for (int i = 0; i < calls.length(); i++) {
                            JSONObject c = calls.getJSONObject(i);
                            resps.put(new JSONObject().put("id", c.optString("id")).put("name", c.optString("name"))
                                    .put("response", nuvem.executar(c.optString("name"), c.optJSONObject("args"))));
                        }
                        s.send(new JSONObject().put("toolResponse",
                                new JSONObject().put("functionResponses", resps)).toString());
                        ultimaAtividade = System.currentTimeMillis();
                        return;
                    }
                    JSONObject sc = msg.optJSONObject("serverContent");
                    if (sc == null) return;
                    if (sc.optBoolean("interrupted")) pararSaida();
                    JSONObject in = sc.optJSONObject("inputTranscription");
                    if (in != null) { falaUsuario.append(in.optString("text")); ouviuAlgo = true; ultimaAtividade = System.currentTimeMillis(); }
                    JSONObject out = sc.optJSONObject("outputTranscription");
                    if (out != null) falaJarvis.append(out.optString("text"));
                    JSONObject turno = sc.optJSONObject("modelTurn");
                    JSONArray partes = turno != null ? turno.optJSONArray("parts") : null;
                    if (partes != null) for (int i = 0; i < partes.length(); i++) {
                        JSONObject dado = partes.getJSONObject(i).optJSONObject("inlineData");
                        if (dado == null) continue;
                        filaAudio.offer(Base64.decode(dado.optString("data"), Base64.DEFAULT));
                        ultimaAtividade = System.currentTimeMillis();
                    }
                    if (sc.optBoolean("turnComplete")) salvarTurno();
                } catch (Exception ignored) { }
            }

            @Override public void onClosing(WebSocket s, int code, String reason) { s.close(1000, null); }

            @Override public void onClosed(WebSocket s, int code, String reason) { fechou(s, code, reason); }

            @Override public void onFailure(WebSocket s, Throwable t, Response r) {
                fechou(s, -1, t != null ? String.valueOf(t.getMessage()) : "falha");
            }

            private void fechou(WebSocket s, int code, String reason) {
                if (s != ws || !ativo) return;
                if (reason != null && !reason.isEmpty()) ultimoMotivo = reason;
                if (!pronto) {                  // este modelo não serve: tenta o próximo
                    tentativa++;
                    conectar();
                    return;
                }
                ouvinte.erro("A conexão com o Gemini caiu" + (reason == null || reason.isEmpty() ? "." : ": " + reason));
                desligar();
            }
        });
        // Se o Gemini não confirmar em 15 s, não fica verde para sempre:
        // fecha e tenta o próximo modelo (ou avisa o erro).
        final WebSocket esta = ws;
        new Thread(() -> {
            try { Thread.sleep(15000); } catch (InterruptedException ignored) { }
            if (ativo && ws == esta && !prontoRef[0]) {
                ultimoMotivo = "o Gemini não respondeu à conexão (" + m.replace("models/", "") + ")";
                ws = null;
                esta.cancel();
                tentativa++;
                conectar();
            }
        }, "jarvis-limite").start();
    }

    private void salvarTurno() {
        final String u = falaUsuario.toString().trim();
        final String j = falaJarvis.toString().trim();
        falaUsuario.setLength(0);
        falaJarvis.setLength(0);
        final Nuvem n = nuvem;
        if (n == null || (u.isEmpty() && j.isEmpty())) return;
        new Thread(() -> { n.gravarTurno("usuario", u); n.gravarTurno("jarvis", j); }, "jarvis-turno").start();
    }

    // ── Microfone → Gemini (16 kHz) ─────────────────────────────────────────

    @SuppressLint("MissingPermission")
    private void iniciarMicrofone() {
        final int taxa = 16000;
        int min = AudioRecord.getMinBufferSize(taxa, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        final AudioRecord r;
        try {
            r = new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, taxa,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, 6400));
            if (AcousticEchoCanceler.isAvailable()) {
                AcousticEchoCanceler aec = AcousticEchoCanceler.create(r.getAudioSessionId());
                if (aec != null) aec.setEnabled(true);
            }
            if (NoiseSuppressor.isAvailable()) {
                NoiseSuppressor ns = NoiseSuppressor.create(r.getAudioSessionId());
                if (ns != null) ns.setEnabled(true);
            }
            r.startRecording();
        } catch (Exception e) {
            ouvinte.erro("Não consegui usar o microfone. Permita o microfone para o JARVIS.");
            desligar();
            return;
        }
        rec = r;
        ouviuAlgo = false;
        new Thread(() -> {
            byte[] buf = new byte[3200];          // 100 ms
            long inicio = System.currentTimeMillis();
            int pico = 0;
            boolean avisado = false;
            while (ativo && rec == r) {
                int n = r.read(buf, 0, buf.length);
                for (int i = 0; i + 1 < n; i += 2) {
                    int v = Math.abs((short) ((buf[i] & 0xff) | (buf[i + 1] << 8)));
                    if (v > pico) pico = v;
                }
                if (!avisado && !ouviuAlgo && System.currentTimeMillis() - inicio > 6000) {
                    avisado = true;
                    if (pico < 40) ouvinte.erro("O Android está entregando o microfone MUDO para o JARVIS. "
                            + "Em Configurações → Apps → JARVIS: Permissões → Microfone → \"Permitir sempre\" "
                            + "(ou \"Durante o uso\") e Bateria → \"Sem restrições\". Depois abra o app uma vez.");
                }
                WebSocket w = ws;
                if (n > 0 && w != null) {
                    try {
                        String b64 = Base64.encodeToString(buf, 0, n, Base64.NO_WRAP);
                        w.send(new JSONObject().put("realtimeInput", new JSONObject().put("audio",
                                new JSONObject().put("data", b64).put("mimeType", "audio/pcm;rate=16000"))).toString());
                    } catch (Exception ignored) { }
                }
                if (System.currentTimeMillis() - ultimaAtividade > OCIOSO_MS && filaAudio.isEmpty()) {
                    desligar();
                    return;
                }
            }
        }, "jarvis-mic").start();
    }

    private void pararMicrofone() {
        AudioRecord r = rec;
        rec = null;
        if (r != null) {
            try { r.stop(); } catch (Exception ignored) { }
            r.release();
        }
    }

    // ── Gemini → alto-falante (24 kHz) ──────────────────────────────────────

    private void iniciarSaida() {
        final int taxa = 24000;
        int min = AudioTrack.getMinBufferSize(taxa, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
        final AudioTrack t = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(taxa)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setBufferSizeInBytes(Math.max(min, 9600))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build();
        t.play();
        track = t;
        new Thread(() -> {
            boolean falando = false;
            while (ativo && track == t) {
                try {
                    byte[] b = filaAudio.poll(250, java.util.concurrent.TimeUnit.MILLISECONDS);
                    if (b == null) {
                        if (falando) { falando = false; ouvinte.falando(false); }
                        continue;
                    }
                    if (!falando) { falando = true; ouvinte.falando(true); }
                    t.write(b, 0, b.length);
                } catch (InterruptedException e) {
                    return;
                } catch (Exception ignored) {
                    // a saída foi liberada enquanto escrevia: o laço termina sozinho
                }
            }
        }, "jarvis-voz").start();
    }

    /** Usuário falou por cima: corta o que o JARVIS estava falando. */
    private void pararSaida() {
        filaAudio.clear();
        AudioTrack t = track;
        if (t == null) return;
        try {
            t.pause();
            t.flush();
            if (ativo) t.play();
            else { track = null; t.release(); }
        } catch (Exception ignored) { }
    }
}
