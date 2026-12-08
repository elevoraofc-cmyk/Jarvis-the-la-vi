package com.jarvis.overlay

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.view.Gravity
import android.graphics.Color

class MainActivity : Activity() {
    private val appUrl = "https://elevoraofc-cmyk.github.io/Jarvis-the-la-vi/app/"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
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
