package com.jarvis.overlay

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.Manifest
import android.content.pm.PackageManager
import android.speech.RecognizerIntent
import android.widget.Toast
import android.provider.Settings
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.view.Gravity
import android.graphics.Color

class MainActivity : Activity() {
    private val voiceRequest = 9021
    private val audioPermissionRequest = 9022
    private val appUrl = "https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (intent.getBooleanExtra("start_voice_capture", false)) { startVoiceCapture(); return }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(28, 28, 28, 28)
            setBackgroundColor(Color.rgb(7, 9, 15))
        }
        val title = TextView(this).apply {
            text = "J A R V I S"
            textSize = 27f
            setTextColor(Color.rgb(0, 212, 255))
            gravity = Gravity.CENTER
        }
        val info = TextView(this).apply {
            text = "Ative a pílula flutuante para acessar o JARVIS sobre outros aplicativos."
            textSize = 15f
            setTextColor(Color.LTGRAY)
            gravity = Gravity.CENTER
            setPadding(0, 22, 0, 22)
        }
        val activate = Button(this).apply {
            text = "ATIVAR PÍLULA FLUTUANTE"
            setOnClickListener { activateOverlay() }
        }
        val open = Button(this).apply {
            text = "ABRIR JARVIS"
            setOnClickListener { openJarvis() }
        }
        root.addView(title)
        root.addView(info)
        root.addView(activate)
        root.addView(open)
        setContentView(root)
    }

    private fun startVoiceCapture() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), audioPermissionRequest)
            return
        }
        launchRecognizer()
    }

    private fun launchRecognizer() {
        try {
            val voice = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "pt-BR")
                putExtra(RecognizerIntent.EXTRA_PROMPT, "Fale com o JARVIS")
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            }
            startActivityForResult(voice, voiceRequest)
        } catch (_: Exception) {
            Toast.makeText(this, "Reconhecimento de voz indisponível neste aparelho.", Toast.LENGTH_LONG).show()
            openJarvis()
            finish()
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == audioPermissionRequest) {
            if (grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) launchRecognizer()
            else {
                Toast.makeText(this, "Permita o microfone para falar com o JARVIS.", Toast.LENGTH_LONG).show()
                openJarvis()
                finish()
            }
        }
    }

    @Deprecated("Deprecated Android callback retained for compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == voiceRequest) {
            val spoken = if (resultCode == RESULT_OK) data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() else null
            if (!spoken.isNullOrBlank()) {
                val uri = Uri.parse(appUrl).buildUpon().appendQueryParameter("voz", spoken).build()
                startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            } else openJarvis()
            finish()
        }
    }

    private fun activateOverlay() {
        if (!Settings.canDrawOverlays(this)) {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        }
        val service = Intent(this, FloatingPillService::class.java)
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service) else startService(service)
        openJarvis()
    }

    private fun openJarvis() {
        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(appUrl)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
