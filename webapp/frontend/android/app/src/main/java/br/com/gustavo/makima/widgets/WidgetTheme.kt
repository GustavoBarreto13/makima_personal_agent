package br.com.gustavo.makima.widgets

import androidx.compose.ui.graphics.Color

/** `#RRGGBB` → [Color]; ilegível = null. */
fun hexColor(hex: String?): Color? {
    val h = hex?.trim()?.removePrefix("#") ?: return null
    if (h.length != 6 || !h.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) return null
    return Color(0xFF000000L or h.toLong(16))
}

/** Texto branco ou quase preto, o que contrastar mais com o fundo [bg] (a cor de um calendário pode ser clara ou escura). */
fun onColor(bg: Color): Color {
    fun lin(c: Float) = if (c <= 0.03928f) c / 12.92f else Math.pow(((c + 0.055f) / 1.055f).toDouble(), 2.4).toFloat()
    val lum = 0.2126f * lin(bg.red) + 0.7152f * lin(bg.green) + 0.0722f * lin(bg.blue)
    return if (lum > 0.4f) Color(0xFF16181B) else Color.White
}

/**
 * As cores de um widget de dia e de noite.
 * Os valores vêm de [WidgetPalette], gerada dos tokens `--ds-*` do Design System — não inventar cor aqui.
 *
 * @param theme `auto` segue o celular; `light` ou `dark` usa a mesma paleta de dia e de noite.
 */
class WColors(agent: String, theme: String = "auto") {
    constructor(agent: String, cfg: WidgetConfig) : this(agent, cfg.theme)

    val light: WidgetColors = WidgetPalette.of(agent, dark = theme == "dark")
    val dark: WidgetColors = WidgetPalette.of(agent, dark = theme != "light")
}
