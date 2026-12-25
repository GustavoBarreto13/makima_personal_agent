package br.com.gustavo.makima.bank

import br.com.gustavo.makima.replyShouldRetry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** As regras do leitor do banco, sem Android: o que entra, a ordem, e nunca duas vezes a mesma. */
class BankQueueTest {
    private val nu = "com.nu.production"
    private val compra = "Compra de R$ 8,50 aprovada em Café"

    @Test
    fun soOsBancosDaListaESoComValorSaemDoCelular() {
        assertEquals(setOf("com.nu.production", "com.itau"), BANK_APPS.keys)
        for (app in listOf("com.whatsapp", "com.nu.production.falso", "", "COM.ITAU")) assertNull(pickText(app, "Compra", compra, null))
        assertNull(pickText(nu, "Código", "Seu código é 123456", null))
        assertEquals(compra, pickText(nu, "Compra", "Toque para ver", compra)?.second)       // o curto não dizia o valor
        assertEquals(compra, pickText(nu, "Compra", " $compra ", "$compra. Limite R$ 900,00")?.second)
    }

    @Test
    fun aMesmaNotificacaoEntraUmaVezEDuasIguaisSaoDuas() {
        val q = BankQueue()
        assertTrue(q.add("k1", nu, "Compra", compra, 1_000))
        assertFalse(q.add("k1", nu, "Compra", compra, 1_000))   // o serviço reconectou
        assertFalse(q.add("k1", nu, "Compra", compra, 4_000))   // o banco só atualizou a mesma notificação
        assertTrue(q.add("k2", nu, "Compra", compra, 4_000))    // outra notificação: outro café
        assertTrue(q.add("k1", nu, "Compra", compra, 90_000))   // mesma identidade, bem depois: outra compra
        assertTrue(q.add("k3", nu, "Compra", compra, -5L, now = 1_796_223_600_000L))   // relógio errado: vale a hora de agora
        assertTrue(q.toJson().contains("\"quando\":1796223600000"))
        assertEquals(4, q.size)
    }

    @Test
    fun filaSobreviveAoReinicioEmOrdemESoSaiOQueFoiConfirmado() {
        var q = BankQueue()
        for (i in 1..3) q.add("k$i", nu, "Compra $i", compra, i * 60_000L)
        q = BankQueue(q.toJson())
        val primeiro = q.peek()!!
        assertEquals("Compra 1", primeiro.getString("titulo"))
        assertEquals(60_000L, primeiro.getLong("quando"))       // guarda a hora da compra, não a do envio
        assertTrue(primeiro.getString("id").matches(Regex("^[a-f0-9]{16,64}$")))   // o formato que o servidor aceita
        q.done(primeiro.getString("id"))
        q = BankQueue(q.toJson())
        assertEquals("Compra 2", q.peek()!!.getString("titulo"))
        assertFalse(q.add("k1", nu, "Compra 1", compra, 60_000L)) // já enviada: não volta para a fila
        assertFalse(q.toJson().contains("Compra 1"))              // e não sobra texto dela no aparelho
        assertEquals(0, BankQueue("{isto não é json").size)       // arquivo estragado não derruba o serviço
    }

    @Test
    fun recusadaOuSemEspacoNaoSomeCaladaNemTravaAFila() {
        val q = BankQueue()
        for (i in 1..BankQueue.MAX_ITEMS + 1) assertTrue(q.add("k$i", nu, "Compra", "R$ $i,00", i * 60_000L))
        assertEquals(listOf("R$ 1,00"), q.refusedItems().map { it.second })         // não coube: sai da fila, mas fica à vista
        for (i in 1..BankQueue.MAX_ITEMS + 1) assertFalse(q.add("k$i", nu, "Compra", "R$ $i,00", i * 60_000L))
        q.refuse(q.peek()!!.getString("id"))
        val depois = BankQueue(q.toJson())
        assertEquals(listOf("R$ 2,00", "R$ 1,00"), depois.refusedItems().map { it.second })
        // "Já lancei" tira só aquele, e o Desfazer o traz de volta, mesmo depois de reabrir o app.
        val id = depois.refusedItems().first().first
        depois.dismissRefused(id)
        val reaberto = BankQueue(depois.toJson())
        assertEquals(listOf("R$ 1,00"), reaberto.refusedItems().map { it.second })
        reaberto.restoreRefused(id)
        assertEquals(listOf("R$ 2,00", "R$ 1,00"), reaberto.refusedItems().map { it.second })
        assertEquals("R$ 3,00", depois.peek()!!.getString("texto"))
    }

    @Test
    fun soSaiDaFilaSozinhoOQueOServidorAceitou() {
        for (c in listOf(200, 202)) assertEquals(SendResult.REMOVE, afterSend(c))
        for (c in listOf(400, 413, 422)) assertEquals(SendResult.REFUSE, afterSend(c))
        for (c in listOf(null, 404, 408, 500, 503)) assertEquals(SendResult.RETRY_LATER, afterSend(c))
        for (c in listOf(401, 403)) assertEquals(SendResult.WAIT_LOGIN, afterSend(c))
        assertEquals(SendResult.SLOW_DOWN, afterSend(429))
        // "Ainda não" sem internet segue a mesma ideia: insiste só quando a falha passa.
        for (c in listOf(null, 408, 429, 500)) assertTrue("$c", replyShouldRetry(c))
        for (c in listOf(200, 401, 409)) assertFalse("$c", replyShouldRetry(c))
    }
}
