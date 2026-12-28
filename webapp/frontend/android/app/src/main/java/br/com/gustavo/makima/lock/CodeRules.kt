package br.com.gustavo.makima.lock

/**
 * As regras do código próprio da Makima (spec 100, US6). Sem nada de Android: dá para testar no computador.
 *
 * O padrão é guardado como os números dos pontos, na ordem do desenho:
 *
 *     1 2 3
 *     4 5 6
 *     7 8 9
 */
object CodeRules {
    const val PIN = "pin"
    const val PATTERN = "pattern"
    const val PASSWORD = "password"
    val KINDS = setOf(PIN, PATTERN, PASSWORD)

    const val FREE_ERRORS = 5
    const val FIRST_WAIT_MS = 30_000L
    const val MAX_WAIT_MS = 15 * 60_000L
    /** De quanto em quanto tempo o código é pedido no lugar da digital. */
    const val CODE_EVERY_MS = 3 * 86_400_000L

    private val COMMON = listOf("password", "senha", "makima", "qwerty", "asdfgh", "abcdef", "iloveyou")

    /** Por que este código não serve, em português, ou `null` se serve. */
    fun problem(kind: String, code: String): String? = when (kind) {
        PIN -> when {
            code.any { it !in '0'..'9' } || code.length !in 6..12 -> "Use de 6 a 12 números."
            isRun(code) || repeats(code) -> "Esse é fácil de adivinhar. Tente outro."
            else -> null
        }
        PATTERN -> when {
            code.any { it !in '1'..'9' } || code.toSet().size != code.length -> "Desenhe o padrão de novo."
            code.length < 5 -> "Ligue pelo menos 5 pontos."
            isRun(code) || turns(code) <= 1 -> "Esse desenho é fácil de adivinhar. Faça mais curvas."
            else -> null
        }
        PASSWORD -> when {
            code.length < 8 -> "Use pelo menos 8 caracteres."
            code.length > 64 -> "Use no máximo 64 caracteres."
            isRun(code) || repeats(code) || weakWord(code) -> "Essa é fácil de adivinhar. Tente outra."
            else -> null
        }
        else -> "Tipo de código desconhecido."
    }

    /** Uma sequência só, para cima ou para baixo: 123456, 987654, abcdefgh. */
    private fun isRun(s: String): Boolean = s.zipWithNext { a, b -> b - a }.let { steps -> steps.isNotEmpty() && (steps.all { it == 1 } || steps.all { it == -1 }) }

    /** Um pedaço curto repetido: 111111, 121212, 123123. */
    private fun repeats(s: String): Boolean = (1..s.length / 2).any { n -> s.length % n == 0 && s.chunked(n).toSet().size == 1 }

    /** Uma palavra muito usada com até três letras ou números a mais. */
    private fun weakWord(s: String): Boolean = s.lowercase().let { t -> COMMON.any { it in t && t.length - it.length <= 3 } }

    /** Quantas vezes o desenho muda de direção. Uma linha reta tem 0; um L tem 1. */
    private fun turns(s: String): Int {
        val steps = s.map { (it - '1') / 3 to (it - '1') % 3 }.zipWithNext { a, b -> direction(b.first - a.first, b.second - a.second) }
        return steps.zipWithNext().count { (a, b) -> a != b }
    }

    /** O mesmo rumo com passo curto ou longo conta como o mesmo: de 1 para 3 é igual a de 1 para 2. */
    private fun direction(row: Int, col: Int): Pair<Int, Int> = if (row % 2 == 0 && col % 2 == 0) row / 2 to col / 2 else row to col

    /** Espera depois de [errors] erros seguidos: nada até 4, 30 s no quinto, e o dobro a cada novo erro, até 15 minutos. */
    fun waitAfter(errors: Int): Long {
        if (errors < FREE_ERRORS) return 0
        val doubled = FIRST_WAIT_MS shl minOf(errors - FREE_ERRORS, 10)
        return minOf(doubled, MAX_WAIT_MS)
    }

    /**
     * Quanto falta de espera. O relógio usado é o que conta desde que o celular ligou, porque a hora do aparelho pode ser
     * mudada. Se o celular reiniciou no meio, a espera recomeça inteira: reiniciar nunca encurta.
     *
     * @param since Quando a espera começou, no relógio [uptime], ou `null` se o celular reiniciou desde então.
     */
    fun waitLeft(errors: Int, since: Long?, uptime: Long): Long {
        val total = waitAfter(errors)
        return if (since == null || uptime < since) total else maxOf(0, total - (uptime - since))
    }

    /** Por que a digital não basta agora, ou `null` se basta. */
    fun codeNeeded(sameBoot: Boolean, lastCodeAt: Long, now: Long, fingersChanged: Boolean): String? = when {
        fingersChanged -> "fingers"
        !sameBoot -> "reboot"
        now - lastCodeAt > CODE_EVERY_MS || now < lastCodeAt - 60_000L -> "days"
        else -> null
    }
}
