package br.com.gustavo.makima.widgets

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** O que não pode dar errado num toque: gravar uma vez, no dia certo, poder voltar e não sumir com o widget antigo. */
class WidgetLogTest {
    // 2026-12-02 23:50 em São Paulo (já é dia 3 em UTC).
    private val noite = 1_796_223_600_000L + (11 * 60 + 50) * 60_000L
    private val min = 60_000L
    /** O que o servidor devolve numa gravação, para o widget mandar de volta no Desfazer. */
    private val VOLTA = """{"kind":"task","ref":2,"before":{"completion_id":7}}"""
    private val lista = JSONObject("""{"title":"Meu Dia","total":3,"items":[{"id":1,"title":"A"},{"id":2,"title":"B"},{"id":3,"title":"C"}]}""")

    private fun linhas(o: JSONObject) = o.getJSONArray("items").let { a -> (0 until a.length()).map { i -> a.getJSONObject(i).let { it.getInt("id").toString() + if (it.optBoolean("done")) "✓" else "" } } }
    private fun ActionLog.envia(now: Long): WidgetRequest = next()!!.let { sending(it.action.id); accepted(it, now, VOLTA); requestFor(it) }

    // ── Widget já instalado (FR-025) ──────────────────────────────────────────────────────────────────

    @Test
    fun configuracaoDeHojeContinuaValendo() {
        // Exatamente o que a versão 0.85 grava para cada widget.
        val tarefas = WidgetConfig.from(JSONObject("""{"discreet":true,"source":"list:7","groupByDay":true}"""))
        assertEquals("list:7", tarefas.source); assertTrue(tarefas.groupByDay); assertTrue(tarefas.private)
        assertEquals("auto", tarefas.theme); assertEquals(0, tarefas.transparency); assertNull(tarefas.sort)
        val agenda = WidgetConfig.from(JSONObject("""{"discreet":false,"days":90,"overdue":true,"sources":"gcal:c1,tasks"}"""))
        assertEquals(90, agenda.days); assertEquals("gcal:c1,tasks", agenda.sources); assertFalse(agenda.private)
        assertEquals(12, WidgetConfig.from(JSONObject("""{"discreet":false,"habitId":12}""")).habitId)
        assertEquals(WidgetConfig(), WidgetConfig.from(JSONObject())) // nunca configurado
        // Desligar o modo privado na versão nova vale mais do que o campo antigo; valor absurdo vira o padrão.
        val nova = WidgetConfig.from(JSONObject("""{"private":false,"discreet":true,"theme":"roxo","transparency":95,"buttons":[]}"""))
        assertFalse(nova.private); assertEquals("auto", nova.theme); assertEquals(60, nova.transparency); assertEquals(4, nova.buttons.size)
    }

    // ── Gravar uma vez, no dia certo (FR-002, FR-006, FR-037) ─────────────────────────────────────────

    @Test
    fun envioAtrasadoLevaODiaDoToqueEAMesmaChave() {
        val log = ActionLog()
        log.add("a1", ActionKind.HABIT, 5, "Ler", noite)
        val primeiro = requestFor(log.next()!!)
        log.sending("a1")
        // O app morreu e a internet só voltou no dia seguinte: o pedido é idêntico.
        val depois = requestFor(ActionLog(log.toJson()).next()!!)
        assertEquals(primeiro.key, depois.key)
        assertEquals("2026-12-02", depois.body!!.getString("day"))
        assertEquals("2026-12-02T23:50:00-03:00", depois.body!!.getString("at"))
    }

    @Test
    fun toqueRepetidoValeUmaVezEItensDiferentesValemTodos() {
        val log = ActionLog()
        assertEquals("a1", log.add("a1", ActionKind.TASK, 1, "", noite)?.id)
        assertNull(log.add("a2", ActionKind.TASK, 1, "", noite + 300))
        log.add("a3", ActionKind.TASK, 2, "", noite + 400)
        assertEquals(listOf("/api/widgets/tasks/1/complete", "/api/widgets/tasks/2/complete"), listOf(log.envia(noite + 500).path, log.envia(noite + 600).path))
        assertNull(log.next())
        // Dedo que bateu duas vezes: o segundo toque caiu na linha já concluída e não pode desfazer.
        assertFalse(log.undo("a1", noite + 700, byRow = true))
        assertTrue(log.undo("a1", noite + 5_000, byRow = true))
        // O mesmo hábito, sem internet, em dois dias: são duas marcas.
        log.add("h1", ActionKind.HABIT, 5, "", noite)
        assertEquals("h2", log.add("h2", ActionKind.HABIT, 5, "", noite + 20 * min)?.id)
    }

    @Test
    fun itemQueFalhaNaoPrendeOsOutros() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 1, "", noite); log.add("a2", ActionKind.TASK, 2, "", noite)
        assertEquals("a2", log.next(skip = setOf("task/1"))!!.action.id)
    }

    // ── Desfazer (FR-016) ─────────────────────────────────────────────────────────────────────────────

    @Test
    fun desfazerAntesDeSairNaoMandaNada() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 2, "", noite)
        assertTrue(log.undo("a1", noite + 3_000))
        assertNull(log.next())
        assertEquals(listOf("1", "2", "3"), linhas(applyActions(lista, noite - min, log.all, noite + 4_000)))
    }

    @Test
    fun desfazerDepoisDeSairMandaAVoltaComOutraChave() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 2, "", noite)
        val ida = log.next()!!
        log.sending("a1") // saiu, e a resposta ainda não chegou
        assertTrue(log.undo("a1", noite + 3_000))
        log.accepted(ida, noite + 3_500, VOLTA)
        val volta = log.next()!!
        // A volta leva, sem mexer, o que o servidor devolveu na ida.
        assertEquals("/api/widgets/undo", requestFor(volta).path)
        assertEquals(7, requestFor(volta).body!!.getJSONObject("before").getInt("completion_id"))
        assertNotEquals(requestFor(ida).key, requestFor(volta).key)
        log.accepted(volta, noite + 4_000)
        assertEquals(0, log.waiting())
        // Já estava concluída antes do toque: não há o que voltar, e o widget diz isso em vez de fingir.
        log.add("a2", ActionKind.TASK, 9, "", noite); val outra = log.next()!!; log.sending("a2"); log.accepted(outra, noite + 100, null)
        assertFalse(log.undo("a2", noite + 2_000))
    }

    // ── Tela primeiro (FR-001, FR-003, FR-038) ────────────────────────────────────────────────────────

    @Test
    fun linhaConcluidaFicaNoLugarAteOPrazoAcabar() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 2, "", noite)
        val naHora = applyActions(lista, noite - min, log.all, noite + 100)
        assertEquals(listOf("1", "2✓", "3"), linhas(naHora)); assertEquals(2, naHora.getInt("total"))
        log.envia(noite + 500)
        // Uma busca nova já não traz a tarefa: ela continua na tela, no mesmo lugar.
        val nova = holdRows(lista, JSONObject("""{"total":2,"items":[{"id":1,"title":"A"},{"id":3,"title":"C"}]}"""), log.all, noite + 20_000)
        val durante = applyActions(nova, noite + 20_000, log.all, noite + 21_000)
        assertEquals(listOf("1", "2✓", "3"), linhas(durante)); assertEquals(2, durante.getInt("total"))
        // Passou o prazo: some, e a contagem do servidor não muda.
        val depois = applyActions(nova, noite + 20_000, log.all, noite + 61_000)
        assertEquals(listOf("1", "3"), linhas(depois)); assertEquals(2, depois.getInt("total"))
        // Desfeita depois da busca nova: volta para o lugar, aberta.
        log.undo("a1", noite + 30_000)
        val voltou = applyActions(nova, noite + 20_000, log.all, noite + 30_100)
        assertEquals(listOf("1", "2", "3"), linhas(voltou)); assertEquals(3, voltou.getInt("total"))
    }

    @Test
    fun semInternetAConcluidaNaoReaparece() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 2, "", noite)
        // Uma hora depois, ainda sem envio: o servidor continua mandando a tarefa como aberta.
        assertEquals(listOf("1", "3"), linhas(applyActions(lista, noite + 59 * min, log.all, noite + 60 * min)))
        // Reaberta em outro lugar depois do envio: vale o que o servidor diz.
        log.envia(noite + 61 * min)
        assertEquals(listOf("1", "2", "3"), linhas(applyActions(lista, noite + 70 * min, log.all, noite + 71 * min)))
    }

    @Test
    fun recusaDevolveOItemComOMotivo() {
        val log = ActionLog()
        log.add("a1", ActionKind.TASK, 2, "", noite)
        val passo = log.next()!!
        log.sending("a1"); log.refused(passo, 409, "Tem subtarefas abertas. Abra o app para concluir.", noite + 800)
        assertEquals(listOf("1", "2", "3"), linhas(applyActions(lista, noite - min, log.all, noite + 900)))
        assertEquals(Foot.Note("Tem subtarefas abertas. Abra o app para concluir."), footOf(log.all, setOf(ActionKind.TASK), noite, false, noite + 900))
        // Depois da recusa dá para tentar de novo.
        assertEquals("a2", log.add("a2", ActionKind.TASK, 2, "", noite + 5_000)?.id)
    }

    @Test
    fun habitoMarcaEDesmarcaNaTela() {
        val semana = JSONObject("""{"today_index":3,"items":[{"id":5,"done_today":false,"week":["done","miss","done","pending","future","future","future"]}]}""")
        fun hoje(log: ActionLog, now: Long) = parseHabits(applyActions(semana, noite - min, log.all, now)).items[0].let { it.doneToday to it.week[3] }
        val log = ActionLog()
        log.add("h1", ActionKind.HABIT, 5, "", noite)
        assertEquals(true to "done", hoje(log, noite + 100))
        log.undo("h1", noite + 5_000)
        assertEquals(false to "pending", hoje(log, noite + 5_100))
    }

    @Test
    fun soRedesenhaQuemMostraOItem() {
        val tarefa = WidgetAction("a", ActionKind.TASK, 2, "", "2026-12-02", noite)
        val agenda = JSONObject("""{"days":[{"date":"2026-12-02","items":[{"kind":"event","id":2},{"kind":"task","id":9}]}]}""")
        assertTrue(showsItem(lista, tarefa))
        assertFalse(showsItem(agenda, tarefa)) // o 2 da agenda é um evento, não a tarefa 2
        assertTrue(showsItem(agenda, tarefa.copy(ref = 9)))
        assertFalse(showsItem(JSONObject("""{"today_index":3,"items":[{"id":2}]}"""), tarefa))
    }

    // ── A linha de baixo e o que fica guardado ────────────────────────────────────────────────────────

    @Test
    fun linhaDeBaixoDizUmaCoisaPorVez() {
        val log = ActionLog(); val so = setOf(ActionKind.TASK)
        assertEquals(Foot.Updated("Atualizado às 23:50", false), footOf(log.all, so, noite, false, noite))
        assertEquals(Foot.Updated("De 23:50", true), footOf(log.all, so, noite, true, noite))
        log.add("a1", ActionKind.TASK, 1, "", noite); log.add("a2", ActionKind.TASK, 2, "", noite + 10)
        assertEquals(Foot.Undo("Concluída", "a2"), footOf(log.all, so, noite, false, noite + 100))
        assertEquals(Foot.Note("2 registros esperam internet"), footOf(log.all, so, noite, false, noite + 2 * min))
        assertEquals(Foot.Updated("Atualizado às 23:50", false), footOf(log.all, setOf(ActionKind.HABIT), noite, false, noite + 100))
        log.undo("a2", noite + 200)
        assertEquals(Foot.Note("Voltou como estava"), footOf(log.all, so, noite, false, noite + 300))
    }

    @Test
    fun guardaCinquentaPorSeteDiasMasNuncaPerdeOQueEsperaEnvio() {
        val log = ActionLog()
        log.add("esperando", ActionKind.TASK, 999, "", noite - 30 * 86_400_000L)
        for (i in 1..60) { log.add("a$i", ActionKind.TASK, i, "", noite + i); log.next(setOf("task/999"))!!.let { log.sending(it.action.id); log.accepted(it, noite + i, VOLTA) } }
        log.add("fim", ActionKind.TASK, 500, "", noite + 100)
        assertEquals("esperando", log.next()!!.action.id)
        assertEquals(50, log.all.count { !it.waiting }); assertNull(log.find("a1"))
        // Registro estragado não derruba o widget nem leva os outros.
        assertEquals(1, ActionLog("""[{"x":1},${log.find("fim")!!.toJson()}]""").all.size)
        assertTrue(ActionLog("lixo").all.isEmpty())
    }

    // ── Refeição, água e Captura ────────────────────────────────────────────────────────────

    @Test
    fun aguaSomaCadaGarrafaUmaVezEVoltaNoDesfazer() {
        val dia = JSONObject("""{"day":"2026-12-02","blocks":[{"block":"almoco","state":"open"}],"water_ml":500,"bottles":[{"id":3,"volume_ml":1000}]}""")
        fun ml(log: ActionLog, fetched: Long, now: Long) = parseCare(applyActions(dia, fetched, log.all, now)).waterMl
        val log = ActionLog()
        log.add("w1", ActionKind.WATER, 3, "", noite, JSONObject().put("quantity", 0.5).put("ml", 500))
        log.add("w2", ActionKind.WATER, 3, "", noite + 5_000, JSONObject().put("quantity", 0.5).put("ml", 500))
        assertEquals(1500, ml(log, noite - min, noite + 6_000)) // duas meias garrafas são dois registros
        log.undo("w2", noite + 7_000)
        assertEquals(1000, ml(log, noite - min, noite + 7_100))
        // Virou o dia sem internet: começa do zero, nunca com o de ontem.
        assertEquals(0, ml(ActionLog(), noite - min, noite + 20 * min))
    }

    @Test
    fun capturaSaiUmaVezComOQueAPessoaEscreveu() {
        val log = ActionLog()
        val texto = JSONObject().put("kind", "task").put("text", "Comprar café").put("typed", "Comprar café").put("fields", JSONObject().put("project_id", 12))
        log.add("c1", ActionKind.CAPTURE, 0, "", noite, texto)
        assertNull(log.add("c2", ActionKind.CAPTURE, 0, "", noite + 200, texto)) // dedo que bateu duas vezes
        val pedido = log.envia(noite + 500)
        assertEquals("/api/widgets/capture", pedido.path); assertEquals("Comprar café", pedido.body!!.getString("text"))
        assertEquals(12, pedido.body!!.getJSONObject("fields").getInt("project_id"))
        assertFalse(pedido.body!!.has("typed")) // o rascunho é só do aparelho
    }
}
