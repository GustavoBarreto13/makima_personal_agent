package br.com.gustavo.makima.widgets

import br.com.gustavo.makima.lock.LockStore
import android.content.Context
import android.widget.RemoteViews
import androidx.compose.ui.graphics.Color
import br.com.gustavo.makima.R

// Widget Agenda (spec 098, US2), parecido com o do Google Calendar: o dia em UMA linha acima dos blocos, que usam a
// largura toda. A visão de mês está em AgendaMonth.kt.

/** O nome da classe não muda nunca: é por ele que o Android acha os widgets que já estão na tela de quem atualizou. */
class AgendaReceiver : ViewsReceiver()

/** Linhas demais deixam a entrega ao Android pesada. O resto está no Calendário, a um toque. */
private const val MAX_ROWS = 90

fun drawAgenda(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val small = g.cols <= 2 || g.rows <= 1
    if (cfg.view == "month" && !small && g.rows >= 3) return drawMonth(ctx, id, g, cfg)
    // No tamanho pequeno o mês não cabe: a fonte é a da lista, sem mudar a escolha guardada.
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_AGENDA, if (cfg.view == "month") cfg.copy(view = "list") else cfg), setOf(ActionKind.TASK), { parseAgenda(it).without(LockStore.agents(ctx)) })
    val today = dayKey()
    val clock = clockLabel(System.currentTimeMillis())
    val days = (load as? Load.Data)?.value?.days.orEmpty()

    return Pen(ctx, id, cfg, "kaguya").run {
        val tools = listOf(Tool(R.drawable.wg_ic_days, "Ver o mês", Taps.option("view", "month")), Tool(R.drawable.wg_ic_add, "Adicionar", Taps.write("tarefa", day = today)))
        val head = if (small && load is Load.Data) null else monthName(today, today)
        frame(head, "makima://kaguya/calendario", foot, footed = !small || (g.rows > 1 && speaks(foot)), big = !small, tools = if (small || load !is Load.Data) emptyList() else tools).apply {
            if (state(load)) return@apply
            if (small) {
                // Hoje e o próximo que ainda não acabou. Se o próximo é de outro dia, a linha do dia diz qual.
                val next = nextBlock(days, today, clock)
                val open = tap(Taps.open("makima://kaguya/calendario"))
                val parts = listOf(dayLine(next?.date ?: today, today), if (next == null) free() else block(next, today, cfg.private, inList = false, place = false))
                body(*parts.toTypedArray())
                setOnClickPendingIntent(R.id.wg_body, open)
            } else list(agendaRows(days, today, clock).take(MAX_ROWS).map { agendaRow(it, today, cfg.private) }, types = 5)
        }
    }
}

private fun Pen.agendaRow(row: AgendaRow, today: String, private: Boolean): Pair<Long, RemoteViews> = when (row) {
    is AgendaRow.Day -> rowId("day/" + row.date) to inset(dayLine(row.date, today), top = 8).apply { setOnClickFillInIntent(R.id.wg_row, Taps.open("makima://kaguya/calendario")) }
    is AgendaRow.Block -> {
        // Uma tarefa pode aparecer em dois dias (repetição): o dia entra no número da linha.
        val key = "block/${row.date}/" + if (row.item.id != null) "task/${row.item.id}" else "${row.n}/${row.item.title}/${row.item.time}"
        rowId(key) to inset(block(row, today, private, inList = true), top = 5)
    }
    AgendaRow.Now -> rowId("now") to inset(piece(R.layout.widget_now_line).apply { tint(R.id.wg_rule) { it.ink1 }; tint(R.id.wg_day_dot) { it.ink1 } })
    AgendaRow.Free -> rowId("free") to inset(free(), view = R.id.wg_text)
}

/**
 * A lista vai até a borda do cartão: a margem fica dentro de cada linha.
 *
 * A margem entra na própria peça, sem uma caixa por fora. O Android reaproveita as linhas ao rolar e ao atualizar, e
 * numa caixa reaproveitada a peça nova se SOMARIA às antigas (foi assim que "28 segunda-feira" se repetiu na tela).
 *
 * @param top A folga de cima que o desenho da peça já tem: `setViewPadding` troca as quatro margens de uma vez.
 * @param view A parte de fora da peça.
 */
private fun Pen.inset(v: RemoteViews, top: Int = 0, view: Int = R.id.wg_row): RemoteViews = v.apply { setViewPadding(view, px(14), px(top), px(14), 0) }

private fun Pen.free() = text(R.layout.widget_text, "Nada marcado hoje") { it.ink3 }

/** "26 sábado", numa linha só, com hoje dentro de um círculo. */
fun Pen.dayLine(date: String, today: String): RemoteViews = piece(R.layout.widget_day).apply {
    val isToday = date == today
    show(R.id.wg_day_dot, isToday); show(R.id.wg_day_today, isToday); show(R.id.wg_day_number, !isToday)
    tint(R.id.wg_day_dot) { it.accent }
    val number = "${date.takeLast(2).toInt()}"
    setTextViewText(R.id.wg_day_today, number); ink(R.id.wg_day_today) { it.onAccent }
    setTextViewText(R.id.wg_day_number, number); ink(R.id.wg_day_number) { it.ink1 }
    setTextViewText(R.id.wg_day_name, dowLong(date)); ink(R.id.wg_day_name) { it.ink1 }
    setContentDescription(R.id.wg_row, (if (isToday) "Hoje, " else "") + "$number, ${dowLong(date)}")
}

/** As cores de um bloco: a do calendário. O que já passou e as tarefas ficam mais claros, com texto escuro. */
private class Hue(val item: AgendaItem, val past: Boolean) {
    private val color = hexColor(item.color)
    private val light = past || item.kind == "task"
    fun back(p: WidgetColors): Color = when { item.private && item.kind != "task" -> soft(p); light -> mix(color ?: p.accent, p.card, if (past) 0.16f else 0.22f); else -> color ?: p.accent }
    fun text(p: WidgetColors): Color = when { item.done || past -> p.ink3; light || item.private -> p.ink1; else -> color?.let(::onColor) ?: p.onAccent }
    fun ring(p: WidgetColors): Color = if (item.done) p.ink3 else color ?: p.accent
}

/** @param inList Na lista o toque é uma linha do aviso único; fora dela, um aviso próprio. */
private fun Pen.block(row: AgendaRow.Block, today: String, private: Boolean, inList: Boolean, place: Boolean = true): RemoteViews {
    val i = row.item
    val hue = Hue(i, row.past)
    val task = i.kind == "task" && i.id != null
    val allDay = i.time == null && !task
    val title = if (private) "Ocupado" else listOfNotNull(i.title, i.part).joinToString(", ")
    return piece(if (allDay) R.layout.widget_block_day else R.layout.widget_block).apply {
        tint(R.id.wg_block, hue::back)
        setTextViewText(R.id.wg_row_title, title)
        ink(R.id.wg_row_title, hue::text)
        strike(R.id.wg_row_title, i.done)
        line(R.id.wg_row_detail, listOfNotNull(timeLabel(i), i.loc.takeIf { place && !private }).joinToString(" · "), hue::text)
        val when_ = listOfNotNull(dayLabel(row.date, today)?.lowercase(), i.time?.let { spoken(it, i.end) }).joinToString(", ")
        setContentDescription(R.id.wg_row, "$title, $when_" + if (row.past) ", já passou" else "")
        // No modo privado a caixinha some: ninguém conclui sem saber o quê.
        show(R.id.wg_check, task && !private)
        val open = Taps.open(if (task) "makima://kaguya/tarefa/${i.id}" else "makima://kaguya/calendario")
        val tap = if (task && !private) checkTap(i.id!!, i.title, i.done) else null
        if (tap != null) {
            setImageViewResource(R.id.wg_check, if (i.done) R.drawable.wg_ring_on else R.drawable.wg_ring_off)
            tint(R.id.wg_check, hue::ring)
            setContentDescription(R.id.wg_check, checkLabel(i.title, i.done))
            if (inList) setOnClickFillInIntent(R.id.wg_check, tap) else setOnClickPendingIntent(R.id.wg_check, tap(tap))
        }
        val whole = if (i.done && tap != null) tap else open
        if (inList) setOnClickFillInIntent(R.id.wg_row, whole) else setOnClickPendingIntent(R.id.wg_row, tap(whole))
    }
}

/** "das 14 às 15 horas", "11 horas", "16 e 30": como o leitor de tela diz um horário. */
fun spoken(time: String, end: String?): String {
    fun say(t: String) = t.split(":").map { it.toInt() }.let { (h, m) -> if (m == 0) "$h" else "$h e $m" }
    return if (end != null && end != time) "das ${say(time)} às ${say(end)}" + (if (end.endsWith("00")) " horas" else "") else say(time) + if (time.endsWith("00")) " horas" else ""
}
