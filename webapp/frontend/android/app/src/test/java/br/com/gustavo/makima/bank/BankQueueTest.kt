package br.com.gustavo.makima.bank

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** As regras do leitor do banco, sem Android: o que entra, a ordem, e nunca duas vezes a mesma. */
class BankQueueTest {
    private val nu = "com.nu.production"
    private val compra = "Compra de R$ 8,50 aprovada em Café"

    @Test
    fun soOsBancosDaListaSaoLidos() {
        assertEquals(setOf("com.nu.production", "com.itau"), BANK_APPS.keys)
        assertNotNull(pickText(nu, "Compra", compra, null))
        assertNotNull(pickText("com.itau", "Compra", compra, null))
        for (app in listOf("com.whatsapp", "com.nu.production.falso", "", "COM.ITAU")) assertNull(pickText(app, "Compra", compra, null))
    }

    @Test
    fun semValorNaoSaiDoCelular() {
        assertNull(pickText(nu, "Código", "Seu código é 123456", null))
        assertNull(pickText(nu, null, null, null))
    }

    @Test
    fun usaOTextoLongoSoQuandoOCurtoNaoTemOValor() {
        assertEquals(compra, pickText(nu, "Compra", "Toque para ver", compra)?.second)
        assertEquals(compra, pickText(nu, "Compra", " $compra ", "$compra. Limite R$ 900,00")?.second)
        assertEquals(1000, pickText(nu, "Compra", "R$ " + "9".repeat(5000), null)?.second?.length)
    }

    @Test
    fun aMesmaNotificacaoEntraUmaVezEDuasIguaisSaoDuas() {
        val q = BankQueue()
        assertTrue(q.add("k1", nu, "Compra", compra, 1_000))
        assertFalse(q.add("k1", nu, "Compra", compra, 1_000))   // o serviço reconectou
        assertFalse(q.add("k1", nu, "Compra", compra, 4_000))   // o banco só atualizou a mesma notificação
        assertTrue(q.add("k2", nu, "Compra", compra, 4_000))    // outra notificação: outro café
        assertTrue(q.add("k1", nu, "Compra", compra, 90_000))   // mesma identidade, bem depois: outra compra
        assertEquals(3, q.size)
    }

    @Test
    fun filaSobreviveAoReinicioEmOrdemESoSaiOQueFoiConfirmado() {
        var q = BankQueue()
        for (i in 1..3) q.add("k$i", nu, "Compra $i", compra, i * 60_000L)
        q = BankQueue(q.toJson())
        val primeiro = q.peek()!!
        assertEquals("Compra 1", primeiro.getString("titulo"))
        assertEquals(60_000L, primeiro.getLong("quando"))       // guarda a hora da compra, não a do envio
        assertEquals("Compra 1", q.peek()!!.getString("titulo")) // olhar não tira
        q.done(primeiro.getString("id"))
        q = BankQueue(q.toJson())
        assertEquals("Compra 2", q.peek()!!.getString("titulo"))
        assertFalse(q.add("k1", nu, "Compra 1", compra, 60_000L)) // já enviada: não volta para a fila
    }

    @Test
    fun oNumeroEAceitoPeloServidorEOQueJaPassouFicaSemTexto() {
        val q = BankQueue()
        q.add("k", nu, "Compra", compra, 1)
        val id = q.peek()!!.getString("id")
        assertTrue(id.matches(Regex("^[a-f0-9]{16,64}$")))
        q.done(id)
        assertFalse(q.toJson().contains("Caf"))
    }

    @Test
    fun arquivoEstragadoComecaVazio() {
        assertEquals(0, BankQueue("{isto não é json").size)
        assertEquals(0, BankQueue("{\"items\":[1,null]}").size)
    }

    @Test
    fun respostaDoServidorDecideOQueFazerComOItem() {
        for (c in listOf(200, 202)) assertEquals(SendResult.REMOVE, afterSend(c))
        for (c in listOf(400, 413, 422)) assertEquals(SendResult.REFUSE, afterSend(c))
        for (c in listOf(null, 404, 408, 500, 503)) assertEquals(SendResult.RETRY_LATER, afterSend(c))
        for (c in listOf(401, 403)) assertEquals(SendResult.WAIT_LOGIN, afterSend(c))
        assertEquals(SendResult.SLOW_DOWN, afterSend(429))          // muitas de uma vez: espera, nunca joga fora
    }

    @Test
    fun recusadaPeloServidorSaiDaFilaMasNaoSomeCalada() {
        var q = BankQueue()
        q.add("k1", nu, "Compra", compra, 60_000L)
        q.add("k2", nu, "Compra", "Compra de R$ 9,00 aprovada em Bar", 120_000L)
        q.refuse(q.peek()!!.getString("id"))
        q = BankQueue(q.toJson())
        assertEquals("Compra de R$ 9,00 aprovada em Bar", q.peek()!!.getString("texto"))   // não travou a próxima
        assertEquals(listOf(compra), q.refusedTexts())
        q.clearRefused()
        assertEquals(0, BankQueue(q.toJson()).refusedTexts().size)
    }

    @Test
    fun filaCheiaNaoPerdeNemRepete() {
        val q = BankQueue()
        for (i in 1..BankQueue.MAX_ITEMS + 1) assertTrue(q.add("k$i", nu, "Compra", compra, i * 60_000L))
        assertEquals(BankQueue.MAX_ITEMS, q.size)
        assertEquals(1, q.refusedTexts().size)                      // a que não coube fica à vista
        for (i in 1..BankQueue.MAX_ITEMS + 1) assertFalse(q.add("k$i", nu, "Compra", compra, i * 60_000L))   // o serviço reconectou
        assertEquals(BankQueue.MAX_ITEMS, q.size)
    }

    @Test
    fun relogioErradoViraAHoraDeAgora() {
        for (errado in listOf(-5L, 0L)) {
            val q = BankQueue()
            q.add("k", nu, "Compra", compra, errado, now = 1_796_223_600_000L)
            assertEquals(1_796_223_600_000L, q.peek()!!.getLong("quando"))
            assertFalse(q.add("k", nu, "Compra", compra, errado, now = 1_796_223_700_000L))
        }
    }
}
