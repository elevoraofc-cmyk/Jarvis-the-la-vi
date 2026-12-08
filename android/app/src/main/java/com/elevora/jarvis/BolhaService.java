package com.elevora.jarvis;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/**
 * A barrinha do JARVIS por cima de qualquer app, igual à do PC:
 * toque no meio = abre o JARVIS; segure e arraste = move;
 * microfone = fala com o JARVIS sem abrir nada (fica verde enquanto ouve).
 */
public class BolhaService extends Service implements VozAoVivo.Ouvinte {

    public static final String ACAO_MOSTRAR = "mostrar";
    public static final String ACAO_ESCONDER = "esconder";
    public static final String ACAO_PARAR = "parar";
    private static final String CANAL = "jarvis";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private WindowManager wm;
    private LinearLayout barra;
    private WindowManager.LayoutParams lp;
    private MicView mic;
    private VozAoVivo voz;
    private boolean visivel = false;
    private boolean emPrimeiroPlano = false;

    /** O serviço rodando agora (o app mostra/esconde a barra direto por aqui). */
    public static volatile BolhaService instancia;

    public static void enviar(Context ctx, String acao) {
        Intent i = new Intent(ctx, BolhaService.class).setAction(acao);
        try {
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i);
            else ctx.startService(i);
        } catch (Exception ignored) { }
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        voz = new VozAoVivo(this, this);
        instancia = this;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (!emPrimeiroPlano) { primeiroPlano(); emPrimeiroPlano = true; }
        String acao = intent != null ? intent.getAction() : ACAO_MOSTRAR;
        if (ACAO_PARAR.equals(acao)) {
            voz.desligar();
            esconder();
            stopForeground(true);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (ACAO_ESCONDER.equals(acao)) esconder();
        else mostrar();
        return START_STICKY;
    }

    @Override public void onDestroy() {
        instancia = null;
        voz.desligar();
        esconder();
        super.onDestroy();
    }

    // ── Notificação obrigatória do Android para usar o microfone ────────────

    private void primeiroPlano() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CANAL) == null) {
            NotificationChannel c = new NotificationChannel(CANAL, "JARVIS ativo", NotificationManager.IMPORTANCE_LOW);
            c.setShowBadge(false);
            nm.createNotificationChannel(c);
        }
        int f = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
        PendingIntent abrir = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), f);
        PendingIntent parar = PendingIntent.getService(this, 1,
                new Intent(this, BolhaService.class).setAction(ACAO_PARAR), f);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CANAL) : new Notification.Builder(this);
        Notification n = b.setSmallIcon(R.drawable.ic_notif)
                .setContentTitle("JARVIS")
                .setContentText("Barrinha ativa · toque no microfone para falar")
                .setContentIntent(abrir)
                .addAction(new Notification.Action.Builder(null, "Fechar barrinha", parar).build())
                .setOngoing(true)
                .build();
        try {
            if (Build.VERSION.SDK_INT >= 30) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            else startForeground(1, n);
        } catch (Exception e) {
            // Sem permissão de microfone o Android não deixa: a barra funciona, só não ouve.
            try { startForeground(1, n); } catch (Exception ignored) { }
        }
    }

    // ── A barrinha ──────────────────────────────────────────────────────────

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    public void mostrar() {
        if (!Settings.canDrawOverlays(this)) return;
        if (barra == null) criar();
        if (visivel) return;
        try {
            wm.addView(barra, lp);
            visivel = true;
        } catch (Exception ignored) { }
    }

    public void esconder() {
        if (barra != null && visivel) {
            try { wm.removeView(barra); } catch (Exception ignored) { }
        }
        visivel = false;
    }

    private void criar() {
        final int altura = dp(46);
        barra = new LinearLayout(this);
        barra.setOrientation(LinearLayout.HORIZONTAL);
        barra.setGravity(Gravity.CENTER_VERTICAL);
        barra.setPadding(dp(12), 0, dp(6), 0);
        GradientDrawable fundo = new GradientDrawable();
        fundo.setColor(Color.parseColor("#050505"));
        fundo.setCornerRadius(altura / 2f);
        fundo.setStroke(dp(1), Color.parseColor("#30343a"));
        barra.setBackground(fundo);
        barra.setElevation(dp(6));

        ImageView icone = new ImageView(this);
        icone.setImageResource(R.drawable.jarvis_mini);
        barra.addView(icone, new LinearLayout.LayoutParams(dp(26), dp(26)));

        TextView nome = new TextView(this);
        nome.setText("J.A.R.V.I.S");
        nome.setTextColor(Color.parseColor("#e8f7ff"));
        nome.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        nome.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        LinearLayout.LayoutParams lpNome = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        lpNome.leftMargin = dp(9);
        barra.addView(nome, lpNome);

        mic = new MicView(this);
        mic.setOnClickListener(v -> {
            if (voz.ativo()) voz.desligar();
            else voz.ligar();
        });
        barra.addView(mic, new LinearLayout.LayoutParams(dp(38), dp(38)));

        int tipo = Build.VERSION.SDK_INT >= 26
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        lp = new WindowManager.LayoutParams(dp(220), altura, tipo,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        SharedPreferences p = getSharedPreferences(Nuvem.PREFS, MODE_PRIVATE);
        int larguraTela = getResources().getDisplayMetrics().widthPixels;
        lp.x = p.getInt("barra_x", (larguraTela - dp(220)) / 2);
        lp.y = p.getInt("barra_y", dp(36));

        final int slop = ViewConfiguration.get(this).getScaledTouchSlop();
        barra.setOnTouchListener(new View.OnTouchListener() {
            float rx, ry; int x0, y0; boolean arrastando;

            @Override public boolean onTouch(View v, MotionEvent e) {
                switch (e.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        rx = e.getRawX(); ry = e.getRawY(); x0 = lp.x; y0 = lp.y; arrastando = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = e.getRawX() - rx, dy = e.getRawY() - ry;
                        if (!arrastando && Math.abs(dx) + Math.abs(dy) > slop) arrastando = true;
                        if (arrastando) {
                            lp.x = x0 + (int) dx;
                            lp.y = Math.max(0, y0 + (int) dy);
                            try { wm.updateViewLayout(barra, lp); } catch (Exception ignored) { }
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (arrastando) {
                            getSharedPreferences(Nuvem.PREFS, MODE_PRIVATE).edit()
                                    .putInt("barra_x", lp.x).putInt("barra_y", lp.y).apply();
                        } else {
                            abrirApp();
                        }
                        return true;
                    default:
                        return false;
                }
            }
        });
    }

    private void abrirApp() {
        Intent i = new Intent(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        try { startActivity(i); } catch (Exception ignored) { }
    }

    // ── VozAoVivo.Ouvinte (chega de outras threads) ─────────────────────────

    @Override public void estado(boolean ativo) { ui.post(() -> { if (mic != null) mic.setAtivo(ativo); }); }

    @Override public void falando(boolean falando) { ui.post(() -> { if (mic != null) mic.setFalando(falando); }); }

    @Override public void erro(String msg) {
        ui.post(() -> Toast.makeText(this, "JARVIS: " + msg, Toast.LENGTH_LONG).show());
    }

    @Override public void info(String msg) {
        ui.post(() -> Toast.makeText(this, "JARVIS: " + msg, Toast.LENGTH_SHORT).show());
    }

    /** Microfone desenhado: azul parado, verde ouvindo (pulsa quando o JARVIS fala). */
    static final class MicView extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private boolean ativo = false, falando = false;

        MicView(Context c) {
            super(c);
            setClickable(true);
            setContentDescription("Falar com o JARVIS");
        }

        void setAtivo(boolean a) { ativo = a; if (!a) falando = false; invalidate(); }

        void setFalando(boolean f) { falando = f; invalidate(); }

        @Override protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight(), cx = w / 2f, cy = h / 2f;
            float u = Math.min(w, h) / 38f;
            int cor = ativo ? Color.parseColor("#22c55e") : Color.parseColor("#35d7ff");
            if (ativo) {
                p.setStyle(Paint.Style.FILL);
                p.setColor(Color.argb(falando ? 90 : 55, 34, 197, 94));
                c.drawCircle(cx, cy, Math.min(w, h) / 2f - u, p);
            }
            p.setColor(cor);
            p.setStyle(Paint.Style.FILL);
            c.drawRoundRect(new RectF(cx - 4 * u, cy - 10 * u, cx + 4 * u, cy + 3 * u), 4 * u, 4 * u, p);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(2.2f * u);
            p.setStrokeCap(Paint.Cap.ROUND);
            c.drawArc(new RectF(cx - 7.5f * u, cy - 7 * u, cx + 7.5f * u, cy + 6.5f * u), 0, 180, false, p);
            c.drawLine(cx, cy + 6.5f * u, cx, cy + 10 * u, p);
            c.drawLine(cx - 4 * u, cy + 10 * u, cx + 4 * u, cy + 10 * u, p);
        }
    }
}
