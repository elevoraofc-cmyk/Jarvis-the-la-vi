package com.jarvis.overlay

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.speech.SpeechRecognizer
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.os.Bundle
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.BitmapFactory
import android.widget.ImageView
import java.net.URL
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.abs

class FloatingPillService : Service() {
    private lateinit var wm: WindowManager
    private var pill: View? = null
    private var speechRecognizer: SpeechRecognizer? = null
    private var micView: PillIconView? = null
    private var listening = false
    private lateinit var params: WindowManager.LayoutParams
    private val channelId = "jarvis_overlay_active"
    private val appUrl = "https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/"

    override fun onCreate() {
        super.onCreate()
        createChannel()
        val notification = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, channelId)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("JARVIS flutuante ativo")
                .setContentText("Toque na pílula para voltar ao JARVIS.")
                .setOngoing(true).build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("JARVIS flutuante ativo")
                .setContentText("Toque na pílula para voltar ao JARVIS.")
                .setOngoing(true).build()
        }
        startForeground(731, notification)
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        showPill()
    }

    private fun showPill() {
        if (pill != null) return
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(20, 10, 20, 10)
            background = GradientDrawable().apply {
                setColor(Color.rgb(7, 12, 22)); cornerRadius = 100f
                setStroke(2, Color.rgb(0, 190, 230))
            }
            elevation = 16f
        }
        val logo = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            contentDescription = "Logo JARVIS"
        }
        Thread {
            try {
                val bitmap = URL("https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/icon-192.png").openStream().use { BitmapFactory.decodeStream(it) }
                if (bitmap != null) logo.post { logo.setImageBitmap(bitmap) }
            } catch (_: Exception) {}
        }.start()
        val spacer = View(this)
        val mic = PillIconView(this, true).apply {
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.rgb(12, 38, 51))
                setStroke(1, Color.rgb(0, 170, 210))
            }
            contentDescription = "Abrir JARVIS para falar"
        }
        root.addView(logo, LinearLayout.LayoutParams(42, 42))
        root.addView(spacer, LinearLayout.LayoutParams(1, 1, 1f))
        root.addView(mic, LinearLayout.LayoutParams(52, 52))
        micView = mic

        val overlayType = if (Build.VERSION.SDK_INT >= 26)
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        else @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE
        params = WindowManager.LayoutParams(
            350, 88, overlayType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL; x = 0; y = 100 }

        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0; var moved = false
        root.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX; downY = event.rawY
                    startX = params.x; startY = params.y; moved = false; true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (abs(dx) > 8 || abs(dy) > 8) moved = true
                    if (moved) {
                        params.x = startX + dx; params.y = startY + dy
                        try { wm.updateViewLayout(root, params) } catch (_: Exception) {}
                    }
                    true
                }
                MotionEvent.ACTION_UP -> { if (!moved) openJarvis(); true }
                MotionEvent.ACTION_CANCEL -> true
                else -> true
            }
        }
        mic.setOnClickListener { toggleListening() }
        wm.addView(root, params)
        pill = root
    }

    private inner class PillIconView(context: android.content.Context, private val microphone: Boolean) : View(context) {
        private var active = false
        fun setListening(value: Boolean) { active = value; invalidate() }
        private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.rgb(0, 212, 255)
            style = Paint.Style.STROKE
            strokeWidth = 2.8f
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val cx = width / 2f
            val cy = height / 2f
            if (!microphone) {
                paint.style = Paint.Style.STROKE
                canvas.drawCircle(cx, cy, 15f, paint)
                paint.style = Paint.Style.FILL
                paint.typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
                paint.textSize = 21f
                val bounds = android.graphics.Rect()
                paint.getTextBounds("J", 0, 1, bounds)
                canvas.drawText("J", cx - bounds.exactCenterX(), cy - bounds.exactCenterY(), paint)
            } else {
                paint.color = if (active) Color.rgb(40, 230, 100) else Color.rgb(0, 212, 255)
                paint.style = Paint.Style.STROKE
                canvas.drawRoundRect(RectF(cx - 5.5f, cy - 12f, cx + 5.5f, cy + 7f), 6f, 6f, paint)
                canvas.drawArc(RectF(cx - 11f, cy - 5f, cx + 11f, cy + 13f), 0f, 180f, false, paint)
                canvas.drawLine(cx, cy + 13f, cx, cy + 18f, paint)
                canvas.drawLine(cx - 6f, cy + 18f, cx + 6f, cy + 18f, paint)
            }
        }
    }

    private fun toggleListening() {
        if (listening) {
            stopListening()
            return
        }
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            updateMic(false)
            return
        }
        try {
            if (speechRecognizer == null) {
                speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this).apply {
                    setRecognitionListener(object : RecognitionListener {
                        override fun onReadyForSpeech(params: Bundle?) { updateMic(true) }
                        override fun onBeginningOfSpeech() { updateMic(true) }
                        override fun onRmsChanged(rmsdB: Float) {}
                        override fun onBufferReceived(buffer: ByteArray?) {}
                        override fun onEndOfSpeech() { updateMic(false) }
                        override fun onError(error: Int) { updateMic(false) }
                        override fun onResults(results: Bundle?) {
                            updateMic(false)
                            val spoken = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                            if (!spoken.isNullOrBlank()) {
                                val resultIntent = Intent(MainActivity.ACTION_VOICE_RESULT).apply {
                                    setPackage(packageName)
                                    putExtra("recognized_text", spoken)
                                }
                                sendBroadcast(resultIntent)
                            }
                        }
                        override fun onPartialResults(partialResults: Bundle?) {}
                        override fun onEvent(eventType: Int, params: Bundle?) {}
                    })
                }
            }
            val voiceIntent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            }
            speechRecognizer?.startListening(voiceIntent)
            updateMic(true)
        } catch (_: Exception) {
            updateMic(false)
        }
    }

    private fun stopListening() {
        try { speechRecognizer?.cancel() } catch (_: Exception) {}
        updateMic(false)
    }

    private fun updateMic(active: Boolean) {
        listening = active
        micView?.setListening(active)
    }

    private fun startVoiceFlow() {
        val intent = Intent(this, MainActivity::class.java)
            .putExtra("start_voice_capture", true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try { startActivity(intent) } catch (_: Exception) { openJarvis() }
    }

    private fun openJarvis() {
        val intent = Intent(this, MainActivity::class.java)
            .putExtra("show_jarvis", true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        try { startActivity(intent) } catch (_: Exception) {}
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(channelId, "Pílula flutuante do JARVIS", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    override fun onDestroy() {
        pill?.let { try { wm.removeView(it) } catch (_: Exception) {} }
        pill = null
        try { speechRecognizer?.destroy() } catch (_: Exception) {}
        speechRecognizer = null
        super.onDestroy()
    }
    override fun onBind(intent: Intent?): IBinder? = null
}
