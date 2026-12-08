package com.jarvis.overlay

import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.Manifest
import android.content.pm.PackageManager
import android.provider.Settings
import android.graphics.Color
import android.view.Gravity
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

class MainActivity : Activity() {
    companion object {
        const val ACTION_VOICE_RESULT = "com.jarvis.overlay.VOICE_RESULT"
    }
    private val appUrl = "https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/"
    private var webView: WebView? = null
    private var pageReady = false
    private var pendingActivation = false
    private val voiceReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            val spoken = intent?.getStringExtra("recognized_text") ?: return
            val safe = org.json.JSONObject.quote(spoken)
            runOnUiThread {
                val wv = webView
                if (wv != null && pageReady) wv.evaluateJavascript("if(typeof enviar==='function'){enviar($safe)}", null)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        registerVoiceReceiver()
        if (intent.getBooleanExtra("show_jarvis", false) && webView == null) showJarvisWebView() else showHome()
    }

    private fun registerVoiceReceiver() {
        val filter = IntentFilter(ACTION_VOICE_RESULT)
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(voiceReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        else @Suppress("DEPRECATION") registerReceiver(voiceReceiver, filter)
    }

    private fun showHome() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(28, 28, 28, 28)
            setBackgroundColor(Color.rgb(7, 9, 15))
        }
        val title = TextView(this).apply {
            text = "J A R V I S"; textSize = 27f
            setTextColor(Color.rgb(0, 212, 255)); gravity = Gravity.CENTER
        }
        val info = TextView(this).apply {
            text = "Ative a pílula flutuante para acessar o JARVIS sobre outros aplicativos."
            textSize = 15f; setTextColor(Color.LTGRAY); gravity = Gravity.CENTER
            setPadding(0, 22, 0, 22)
        }
        val activate = Button(this).apply {
            text = "ATIVAR PÍLULA FLUTUANTE"
            setOnClickListener { activateOverlay() }
        }
        val open = Button(this).apply { text = "ABRIR JARVIS"; setOnClickListener { showJarvisWebView() } }
        root.addView(title); root.addView(info); root.addView(activate); root.addView(open)
        setContentView(root)
    }

    private fun showJarvisWebView() {
        val wv = WebView(this)
        webView = wv
        pageReady = false
        wv.settings.javaScriptEnabled = true
        wv.settings.domStorageEnabled = true
        wv.settings.mediaPlaybackRequiresUserGesture = false
        wv.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                pageReady = true
            }
        }
        setContentView(wv)
        wv.loadUrl(appUrl)
    }

    private fun activateOverlay() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            pendingActivation = true
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 9022)
            return
        }
        startOverlayAfterPermissions()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 9022 && pendingActivation) {
            pendingActivation = false
            if (grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) startOverlayAfterPermissions()
        }
    }

    private fun startOverlayAfterPermissions() {
        if (!Settings.canDrawOverlays(this)) {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        }
        val service = Intent(this, FloatingPillService::class.java)
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service) else startService(service)
        showJarvisWebView()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra("show_jarvis", false)) showJarvisWebView()
    }

    override fun onDestroy() {
        try { unregisterReceiver(voiceReceiver) } catch (_: Exception) {}
        webView?.destroy()
        webView = null
        super.onDestroy()
    }
}