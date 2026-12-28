package br.com.gustavo.makima.widgets

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

/** O valor nunca fica no aparelho com o modo discreto ligado, e sair da conta apaga tudo. */
class NamiModelsTest {
    @Test
    fun modoDiscretoELogoutNaoDeixamValorNoAparelho() {
        val discreet = SourceKey.of(SourceKey.KIND_NAMI, WidgetConfig(private = true))!!
        assertEquals("/api/widgets/nami", SourceKey.path(SourceKey.of(SourceKey.KIND_NAMI, WidgetConfig())!!))
        assertEquals("/api/widgets/nami?discreet=true", SourceKey.path(discreet))
        assertEquals(NamiPayload(null, null, 1), discreetNami(NamiPayload("R$ 80,00", "passou do que entra", 1), true))
        // Ligou o discreto: o valor guardado antes, de uma fonte que ninguém mais usa, sai do aparelho.
        assertEquals(setOf("cache_nami"), staleCacheKeys(setOf("cache_nami", "cache_habits", "cfg_7", "token"), setOf(discreet, "habits")))
        val all = setOf("token", "undo", "actions", "cache_nami", "try_nami", "cache_tasks|view:today", "cfg_7", "api_base", "needs_login")
        assertEquals(setOf("token", "undo", "actions", "cache_nami", "try_nami", "cache_tasks|view:today"), logoutKeys(all))
    }
}
