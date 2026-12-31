package br.com.gustavo.makima

import br.com.gustavo.makima.focus.FocusState
import br.com.gustavo.makima.focus.LockRule
import br.com.gustavo.makima.lock.CodeHash
import br.com.gustavo.makima.lock.CodeRules
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** O código próprio e o relógio do foco (spec 100). */
class ProtectionTest {
    @Test fun recusaCodigoFacil() {
        for (pin in listOf("12345", "123456", "987654", "111111", "121212", "123123", "12a456")) assertNotNull(pin, CodeRules.problem(CodeRules.PIN, pin))
        assertNull(CodeRules.problem(CodeRules.PIN, "284915"))
        // Poucos pontos, ponto repetido, linhas em ordem, um L e um V reto.
        for (p in listOf("1236", "12321", "12345", "14789", "74123", "15963")) assertNotNull(p, CodeRules.problem(CodeRules.PATTERN, p))
        assertNull(CodeRules.problem(CodeRules.PATTERN, "15738"))
        for (s in listOf("curta", "aaaaaaaa", "senha123", "Makima12", "abcdefgh")) assertNotNull(s, CodeRules.problem(CodeRules.PASSWORD, s))
        assertNull(CodeRules.problem(CodeRules.PASSWORD, "chuva no telhado"))
    }

    @Test fun esperaDobraENaoEncurtaAoReiniciar() {
        assertEquals(listOf(0L, 30_000L, 60_000L, 120_000L), listOf(4, 5, 6, 7).map(CodeRules::waitAfter))
        assertEquals(CodeRules.MAX_WAIT_MS, CodeRules.waitAfter(60))
        assertEquals(20_000L, CodeRules.waitLeft(5, since = 1_000, uptime = 11_000))
        // Reiniciou: a contagem volta ao começo, mesmo que a hora do aparelho tenha mudado.
        assertEquals(30_000L, CodeRules.waitLeft(5, since = null, uptime = 9_999_999))
    }

    @Test fun pedeOCodigoNoLugarDaDigital() {
        val day = 86_400_000L
        assertNull(CodeRules.codeNeeded(true, 0, 2 * day, false))
        assertEquals("reboot", CodeRules.codeNeeded(false, 0, 1, false))
        assertEquals("days", CodeRules.codeNeeded(true, 0, 3 * day + 1, false))
        assertEquals("fingers", CodeRules.codeNeeded(true, 0, 1, true))
        // Voltar o relógio do celular não estica os três dias.
        assertEquals("days", CodeRules.codeNeeded(true, 5 * day, day, false))
    }

    @Test fun oCodigoNaoFicaLegivel() {
        val saved = CodeHash.make("284915", rounds = 1_000)
        assertFalse(saved.toString().contains("284915"))
        assertTrue(CodeHash.matches(saved, "284915"))
        assertFalse(CodeHash.matches(saved, "284916"))
        assertFalse(saved.getString("hash") == CodeHash.make("284915", rounds = 1_000).getString("hash"))
        val r = CodeHash.recovery()
        assertEquals(16, CodeHash.cleanRecovery(r).length)
        assertEquals(CodeHash.cleanRecovery(r), CodeHash.cleanRecovery(r.lowercase().replace("-", " ")))
    }

    @Test fun pausarRetomarEEsticarOFoco() {
        val min = 60_000L
        val f = FocusState(7, 42, "Ler", endsAt = 25 * min, breakEndsAt = 30 * min)
        val p = f.pause(10 * min)
        assertEquals(15 * min, p.left(99 * min)) // parado, o que falta não anda
        assertEquals(35 * min, p.resume(20 * min).endsAt)
        assertEquals(40 * min, p.resume(20 * min).breakEndsAt) // a pausa vem depois do foco, então anda junto
        assertEquals(30 * min, f.extend(25 * min).endsAt)
        assertEquals(35 * min, f.extend(25 * min).breakEndsAt)
        assertEquals(25 * min, f.extend(10 * min).endsAt) // nunca encurta
        assertEquals(p, FocusState.from(p.toJson()))
        // Cronômetro: guardado no aparelho, continua contando para cima, desde a hora certa mesmo depois de uma pausa
        val up = FocusState.from(FocusState(8, 0, "Banho", endsAt = 730 * min, minutes = 720, countUp = true).pause(20 * min).resume(25 * min).toJson())
        assertEquals(true to 15 * min, up.countUp to up.since)
    }

    /** Errar aqui tira a árvore de quem não saiu, ou de quem já tinha chegado ao fim. */
    @Test fun aTravaSoCobraDeQuemSaiuNoMeioDoFoco() {
        val min = 60_000L
        val f = FocusState(7, 0, "Ler", endsAt = 25 * min, breakEndsAt = 30 * min)
        assertTrue(LockRule.holds(f, 7, 10 * min))
        assertFalse(LockRule.holds(f, 6, 10 * min)) // a trava era de outro foco
        assertFalse(LockRule.holds(f.pause(5 * min), 7, 10 * min))
        assertFalse(LockRule.holds(f, 7, 25 * min)) // chegou ao fim
        assertTrue(LockRule.lights(f, 7, 27 * min)) // a tela segue acesa na pausa
        assertFalse(LockRule.lights(f, 7, 30 * min))
        assertEquals(10 * min + 15_000, LockRule.backBy(f, 10 * min))
        assertNull(LockRule.backBy(f, 25 * min - 14_000)) // o foco acaba antes do prazo: a árvore é da pessoa
    }
}
