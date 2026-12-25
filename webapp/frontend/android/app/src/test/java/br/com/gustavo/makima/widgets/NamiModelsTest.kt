package br.com.gustavo.makima.widgets

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** O widget da Nami mostra o que o servidor mandou, e o modo discreto nunca deixa o valor passar. */
class NamiModelsTest {
    private val p = parseNami(JSONObject("""{"value":"R$ 210,00","label":"livre esta semana","inbox":3}"""))

    @Test
    fun leONumeroORotuloEAContagem() {
        assertEquals(NamiPayload("R$ 210,00", "livre esta semana", 3), p)
        assertEquals("3 pra conferir", inboxLabel(p.inbox))
        assertNull(inboxLabel(0))
        assertNull(parseNami(JSONObject("""{"value":null,"label":null,"inbox":2}""")).value)
    }

    @Test
    fun modoDiscretoEscondeOValorEORotulo() {
        val over = NamiPayload("R$ 80,00", "passou do que entra", 1)
        assertEquals(over, discreetNami(over, false))
        assertEquals(NamiPayload(null, null, 1), discreetNami(over, true))
    }

    @Test
    fun discretoEOutraFonteENuncaPedeOValor() {
        val normal = SourceKey.of(SourceKey.KIND_NAMI, JSONObject())!!
        val discreet = SourceKey.of(SourceKey.KIND_NAMI, JSONObject().put("discreet", true))!!
        assertEquals("/api/widgets/nami", SourceKey.path(normal))
        assertEquals("/api/widgets/nami?discreet=true", SourceKey.path(discreet))
        // Ligou o discreto: o valor guardado antes, de uma fonte que ninguém mais usa, sai do aparelho.
        assertEquals(setOf("cache_nami"), staleCacheKeys(setOf("cache_nami", "cache_habits", "cfg_7", "token"), setOf(discreet, "habits")))
    }

    @Test
    fun sairDaContaApagaTudoQueFoiGuardado() {
        val all = setOf("token", "undo", "cache_nami", "cache_tasks|view:today", "cfg_7", "api_base", "needs_login")
        assertEquals(setOf("token", "undo", "cache_nami", "cache_tasks|view:today"), logoutKeys(all))
    }

    @Test
    fun semInternetOBotaoDeLancarContinua() {
        for (l in listOf(Load.Unavailable, Load.Loading, Load.Data(p, 0L, stale = true))) assertTrue(canAddExpense(l))
        assertFalse(canAddExpense(Load.NeedsLogin))
    }
}
