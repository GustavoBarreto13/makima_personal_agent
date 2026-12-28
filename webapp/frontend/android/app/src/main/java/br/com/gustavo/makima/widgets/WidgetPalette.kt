// GERADO por webapp/frontend/scripts/gen-widget-colors.mjs a partir dos tokens do Design System. NÃO EDITE.
// Para mudar uma cor: edite src/design/tokens.json, rode `npm run tokens` e `npm run tokens:android`.
package br.com.gustavo.makima.widgets

import androidx.compose.ui.graphics.Color

/** Um conjunto de cores de widget para UM agente em UM tema (os mesmos tokens `--ds-*` do app). */
data class WidgetColors(
    val card: Color,
    val card2: Color,
    val ink1: Color,
    val ink2: Color,
    val ink3: Color,
    val line: Color,
    val danger: Color,
    val warn: Color,
    val success: Color,
    val onAccent: Color,
    val accent: Color,
    val tint: Color,
    val accentText: Color,
)

object WidgetPalette {
    /** Acento do agente: id como em `agents.json` (kaguya, makima, frieren…). Desconhecido cai no da Kaguya. */
    fun of(agent: String, dark: Boolean): WidgetColors = (if (dark) DARK else LIGHT)[agent] ?: (if (dark) DARK else LIGHT).getValue("kaguya")

    private val LIGHT: Map<String, WidgetColors> = mapOf(
        "makima" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFFBE222A), Color(0xFFF7E4E5), Color(0xFF8D1D23)),
        "nami" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFFB04100), Color(0xFFF6E8E0), Color(0xFF833305)),
        "kaguya" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF0D6ABB), Color(0xFFE2EDF7), Color(0xFF0D518B)),
        "frieren" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF007E78), Color(0xFFE0F0EF), Color(0xFF045F5B)),
        "akane" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFFAF306A), Color(0xFFF5E6ED), Color(0xFF822751)),
        "marin" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF007C8C), Color(0xFFE0EFF1), Color(0xFF045D6A)),
        "mai" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF4662B9), Color(0xFFE9ECF7), Color(0xFF364B8A)),
        "komi" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF6756B9), Color(0xFFEDEBF7), Color(0xFF4E428A)),
        "violet" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF216BB3), Color(0xFFE4EDF6), Color(0xFF1C5186)),
        "yato" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF0E7397), Color(0xFFE2EEF3), Color(0xFF0E5771)),
        "kurisu" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF00769C), Color(0xFFE0EFF3), Color(0xFF045975)),
        "futaba" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF008125), Color(0xFFE0F0E5), Color(0xFF04611F)),
        "maomao" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF2E7C35), Color(0xFFE6EFE7), Color(0xFF255D2B)),
        "lucy" to WidgetColors(Color(0xFFFFFFFF), Color(0xFFEEF0F3), Color(0xFF0E0F11), Color(0xFF414244), Color(0xFF57585A), Color(0xFFD9DBDD), Color(0xFFBA0329), Color(0xFF8A5600), Color(0xFF006B3D), Color(0xFFFFFFFF), Color(0xFF9E3F84), Color(0xFFF3E8F0), Color(0xFF763264)),
    )

    private val DARK: Map<String, WidgetColors> = mapOf(
        "makima" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFFFF6A65), Color(0xFF3B2425), Color(0xFFFC918D)),
        "nami" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFFF58028), Color(0xFF3A281B), Color(0xFFF5A161)),
        "kaguya" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF57A8FF), Color(0xFF202E3E), Color(0xFF83BEFC)),
        "frieren" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF1DBCB5), Color(0xFF173132), Color(0xFF59CCC7)),
        "akane" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFFF571A6), Color(0xFF3A2530), Color(0xFFF596BC)),
        "marin" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF00BBCB), Color(0xFF123135), Color(0xFF45CBD7)),
        "mai" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF7FA0FC), Color(0xFF272D3D), Color(0xFFA0B8FA)),
        "komi" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFFA193FC), Color(0xFF2C2B3D), Color(0xFFB9AEFA)),
        "violet" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF61A9F6), Color(0xFF222E3C), Color(0xFF8ABEF6)),
        "yato" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF5BB0D7), Color(0xFF212F37), Color(0xFF86C3DF)),
        "kurisu" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF39B4DD), Color(0xFF1C3038), Color(0xFF6EC6E4)),
        "futaba" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF48C063), Color(0xFF1E3225), Color(0xFF78CF8C)),
        "maomao" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFF6DBA70), Color(0xFF243127), Color(0xFF93CB95)),
        "lucy" to WidgetColors(Color(0xFF161719), Color(0xFF252628), Color(0xFFF5F5F5), Color(0xFFC9CACD), Color(0xFFA9ABAD), Color(0xFF313336), Color(0xFFFD7273), Color(0xFFE9B452), Color(0xFF5ECA91), Color(0xFF141014), Color(0xFFE17CC2), Color(0xFF362734), Color(0xFFE79ED0)),
    )
}
