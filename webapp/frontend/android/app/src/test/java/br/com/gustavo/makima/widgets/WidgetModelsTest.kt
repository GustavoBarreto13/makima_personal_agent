package br.com.gustavo.makima.widgets

import androidx.compose.ui.graphics.toArgb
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
        val payload = parseAgenda(
            JSONObject("""{"days":[{"date":"2026-12-02","items":[{"kind":"event","title":"Reunião","time":"14:30","source":"gcal"}]},{"date":"2026-12-03","items":[]}]}"""),
        )
        val days = payload.days
        assertEquals(2, days.size)
        assertEquals("14:30", days[0].items[0].time)
        assertTrue(days[1].items.isEmpty())
    }

    @Test
    fun leCorFimELocalDoEvento() {
        val d = parseAgenda(JSONObject("""{"days":[{"date":"2026-12-02","items":[
            {"kind":"event","title":"Reunião","time":"14:30","end":"15:15","loc":"Sala 2","color":"#039BE5","source":"gcal:c1","id":null},
            {"kind":"task","title":"Pagar","time":null,"end":null,"loc":null,"color":null,"source":"kaguya","id":42}]}]}"""))
        val (ev, tarefa) = d.days[0].items
        assertEquals("15:15", ev.end); assertEquals("Sala 2", ev.loc); assertEquals("#039BE5", ev.color); assertNull(ev.id)
        assertEquals(42, tarefa.id); assertNull(tarefa.color)
    }

    @Test
    fun corHexELegibilidadeDoTexto() {
        assertNull(hexColor("banana")); assertNull(hexColor(null)); assertNull(hexColor("#12345"))
        assertEquals(0xFF039BE5L.toInt(), hexColor("#039BE5")!!.toArgb())
        // Fundo escuro pede texto claro; fundo claro (amarelo do Google) pede texto escuro.
        assertEquals(androidx.compose.ui.graphics.Color.White, onColor(hexColor("#3F51B5")!!))
        assertEquals(androidx.compose.ui.graphics.Color(0xFF16181B), onColor(hexColor("#F6BF26")!!))
    }

    @Test
    fun chaveDeCacheEPathDaFonte() {
        val key = SourceKey.of(SourceKey.KIND_TASKS, WidgetConfig(view = "list", source = "tag:#estudo"))
        // Modo do app (spec 101): só o widget ligado muda, e só no dia dele.
        val mode = JSONObject("""{"widgets":[7],"buttons":["nota"],"project":{"id":"3","name":"Casa"},"day":"2026-12-27"}""")
        assertEquals(WidgetConfig(view = "list", filters = mapOf("list_id" to "3"), title = "Casa", buttons = listOf("nota")), WidgetConfig().under(mode, 7, "2026-12-27"))
        assertEquals(WidgetConfig(), WidgetConfig().under(mode, 8, "2026-12-27"))
        assertEquals(WidgetConfig(), WidgetConfig().under(mode, 7, "2026-12-28"))
        assertEquals("tasks|tag:#estudo", key)
        assertEquals("day", SourceKey.of(SourceKey.KIND_TASKS, WidgetConfig()))
        assertNull(SourceKey.of(SourceKey.KIND_CARE, WidgetConfig(private = true))) // Maomao privada não busca nada
        assertEquals("/api/widgets/tasks?source=tag%3A%23estudo", SourceKey.path(key!!))
        // Sem fontes escolhidas, o servidor usa o que o Calendário da Kaguya mostra; o período padrão é de 30 dias (sem o limite de 7).
        assertEquals("/api/widgets/agenda?days=30&overdue=false", SourceKey.path(SourceKey.of(SourceKey.KIND_AGENDA, WidgetConfig())!!))
        assertEquals("/api/widgets/agenda?days=90&sources=tasks,nami&overdue=false", SourceKey.path(SourceKey.of(SourceKey.KIND_AGENDA, WidgetConfig(days = 90, sources = "tasks,nami"))!!))
        assertEquals("/api/widgets/habits", SourceKey.path(SourceKey.of(SourceKey.KIND_HABITS, WidgetConfig())!!))
    }

    @Test
    fun gradeDoMesTemSemanasInteirasADeDomingo() {
        val dez = monthCells("2026-12") // dia 1 é terça
        assertEquals(0, dez.size % 7); assertEquals("2026-12-01", dez[2]); assertNull(dez[1]); assertEquals(31, dez.count { it != null })
        assertEquals(28, monthCells("2026-02").size) // fevereiro que começa no domingo: quatro semanas exatas
    }
}
