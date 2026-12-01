package br.com.gustavo.makima.widgets

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A lógica pura dos widgets (datas no fuso de São Paulo e leitura das respostas da API), sem Android. */
class WidgetModelsTest {
    // 2026-12-02 12:00 UTC-3 = 15:00 UTC; 2026-12-02 23:30 UTC-3 = 2026-12-03 02:30 UTC (o dia local NÃO vira).
    private val meioDia = 1_796_223_600_000L
    private val quaseMeiaNoite = meioDia + (11 * 60 + 30) * 60_000L

    @Test
    fun diaLocalNaoViraDepoisDas21h() {
        assertEquals("2026-12-02", dayKey(0, meioDia))
        assertEquals("2026-12-02", dayKey(0, quaseMeiaNoite)) // 23:30 em SP ainda é dia 2, apesar de ser dia 3 em UTC
        assertEquals("2026-12-03", dayKey(1, quaseMeiaNoite))
    }

    @Test
    fun diaDaSemanaComecaNoDomingo() {
        assertEquals(3, dowOf("2026-12-02")) // quarta
        assertEquals(0, dowOf("2026-11-29")) // domingo
        assertEquals("Amanhã", dayLabel("2026-12-02", today = "2026-12-01"))
        assertEquals("Ontem", dayLabel("2026-11-30", today = "2026-12-01"))
        assertEquals("qui 3", dayLabel("2026-12-03", today = "2026-12-01"))
        assertEquals("2027-01-01", shiftDay("2026-12-31", 1)) // vira o ano
    }

    @Test
    fun rotuloDoDia() {
        assertEquals("Hoje", dayLabel(dayKey(), dayKey()))
        assertNull(dayLabel(null))
    }

    @Test
    fun leTarefasComCamposNulos() {
        val p = parseTasks(
            JSONObject("""{"title":"Meu Dia","total":2,"late":1,"items":[
                {"id":1,"title":"A","due":"2026-12-01","time":null,"priority":3,"late":true},
                {"id":2,"title":"B","due":null,"time":"09:30","priority":0,"late":false}]}"""),
        )
        assertEquals(2, p.items.size)
        assertNull(p.items[0].time) // JSON null vira null de verdade, não a string "null"
        assertNull(p.items[1].due)
        assertEquals("09:30", p.items[1].time)
        assertTrue(p.items[0].late)
    }

    @Test
    fun leHabitosESemana() {
        val p = parseHabits(
            JSONObject("""{"today_index":3,"items":[{"id":5,"name":"Meditar","color":null,"consistency":72,"recent_done":10,"recent_total":14,"done_today":false,
                "week":["done","miss","done","pending","future","future","future"]}]}"""),
        )
        assertEquals(3, p.todayIndex)
        assertEquals("pending", p.items[0].week[p.todayIndex])
        assertNull(p.items[0].color)
    }

    @Test
    fun leAgendaPorDia() {
        val days = parseAgenda(
            JSONObject("""{"days":[{"date":"2026-12-02","items":[{"kind":"event","title":"Reunião","time":"14:30","source":"gcal"}]},{"date":"2026-12-03","items":[]}]}"""),
        )
        assertEquals(2, days.size)
        assertEquals("14:30", days[0].items[0].time)
        assertTrue(days[1].items.isEmpty())
    }

    private fun item(t: String) = AgendaItem("task", t, null, "kaguya")

    @Test
    fun diaCheioEhCortadoNaoDescartado() {
        // Regressão: hoje com 5 itens num widget de 3 linhas sumia inteiro e o widget ficava vazio.
        val hoje = AgendaDay("2026-12-01", (1..5).map { item("T$it") })
        val amanha = AgendaDay("2026-12-02", listOf(item("A")))
        val plan = planAgenda(listOf(hoje, amanha), today = "2026-12-01", budget = 3, discreet = false)
        assertEquals(1, plan.days.size)
        assertEquals(listOf("T1", "T2", "T3"), plan.days[0].items.map { it.title })
        assertEquals(3, plan.hidden) // 2 de hoje + 1 de amanhã
    }

    @Test
    fun diaLivreSoGastaLinhaSeForHoje() {
        val livre = AgendaDay("2026-12-02", emptyList())
        val hojeLivre = AgendaDay("2026-12-01", emptyList())
        val com = AgendaDay("2026-12-03", listOf(item("X")))
        val plan = planAgenda(listOf(hojeLivre, livre, com), today = "2026-12-01", budget = 3, discreet = false)
        assertEquals(listOf("2026-12-01", "2026-12-03"), plan.days.map { it.day.date })
        assertEquals(0, plan.hidden)
    }

    @Test
    fun modoDiscretoGastaUmaLinhaPorDia() {
        val d1 = AgendaDay("2026-12-01", (1..4).map { item("T$it") })
        val d2 = AgendaDay("2026-12-02", listOf(item("A")))
        val plan = planAgenda(listOf(d1, d2), today = "2026-12-01", budget = 3, discreet = true)
        assertEquals(2, plan.days.size)
        assertEquals(0, plan.hidden)
    }

    @Test
    fun chaveDeCacheEPathDaFonte() {
        val key = SourceKey.of(SourceKey.KIND_TASKS, JSONObject().put("source", "tag:#estudo"))
        assertEquals("tasks|tag:#estudo", key)
        assertEquals("/api/widgets/tasks?source=tag%3A%23estudo", SourceKey.path(key!!))
        assertEquals("/api/widgets/agenda?days=3&kinds=task,event", SourceKey.path(SourceKey.of(SourceKey.KIND_AGENDA, JSONObject().put("days", 3).put("kinds", "task,event"))!!))
        assertEquals("/api/widgets/habits", SourceKey.path(SourceKey.of(SourceKey.KIND_HABITS, JSONObject())!!))
    }
}
