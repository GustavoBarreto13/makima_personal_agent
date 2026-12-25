package br.com.gustavo.makima.widgets

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/** O widget da Nami mostra o que o servidor mandou, e o modo discreto nunca deixa o valor passar. */
class NamiModelsTest {
    private val p = parseNami(JSONObject("""{"value":"R$ 210,00","label":"livre esta semana","inbox":3}"""))

    @Test
    fun leONumeroOPrazoEAContagem() {
        assertEquals(NamiPayload("R$ 210,00", "livre esta semana", 3), p)
        assertEquals("3 pra conferir", inboxLabel(p.inbox))
        assertNull(inboxLabel(0))
        assertEquals("—", parseNami(JSONObject()).value)
    }

    @Test
    fun modoDiscretoEscondeOValor() {
        assertEquals("R$ 210,00", shownValue(p, false))
        assertFalse(shownValue(p, true).contains("210"))
    }

    @Test
    fun fonteDoWidget() {
        assertEquals("nami", SourceKey.of(SourceKey.KIND_NAMI, JSONObject()))
        assertEquals("/api/widgets/nami", SourceKey.path("nami"))
    }
}
