package br.com.gustavo.makima.widgets

import androidx.compose.ui.graphics.Color
import androidx.glance.color.ColorProvider
import androidx.glance.unit.ColorProvider as FixedColor

/**
 * As cores de um widget como [androidx.glance.unit.ColorProvider] dia/noite (seguem o tema do sistema).
 * Os valores vêm de [WidgetPalette], gerada dos tokens `--ds-*` do Design System — não inventar cor aqui.
 */
class WColors(agent: String) {
    private val l = WidgetPalette.of(agent, dark = false)
    private val d = WidgetPalette.of(agent, dark = true)

    private fun pick(f: (WidgetColors) -> Color) = ColorProvider(day = f(l), night = f(d))

    val card = pick { it.card }
    val card2 = pick { it.card2 }
    val ink1 = pick { it.ink1 }
    val ink2 = pick { it.ink2 }
    val ink3 = pick { it.ink3 }
    val line = pick { it.line }
    val danger = pick { it.danger }
    val success = pick { it.success }
    val onAccent = pick { it.onAccent }
    val accent = pick { it.accent }
    val tint = pick { it.tint }
    val accentText = pick { it.accentText }

    /** Cor de um hábito/fonte: o hex do servidor (`#RRGGBB`), igual nos dois temas; sem cor válida, o acento. */
    fun custom(hex: String?): androidx.glance.unit.ColorProvider = parseHex(hex)?.let { FixedColor(it) } ?: accent

    private fun parseHex(hex: String?): Color? {
        val h = hex?.trim()?.removePrefix("#") ?: return null
        if (h.length != 6 || !h.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) return null
        return Color(0xFF000000L or h.toLong(16))
    }
}
