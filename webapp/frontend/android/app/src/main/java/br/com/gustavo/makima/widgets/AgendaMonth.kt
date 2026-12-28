package br.com.gustavo.makima.widgets

import br.com.gustavo.makima.lock.LockStore
import android.content.Context
import android.view.Gravity
import android.view.View
import android.widget.RemoteViews
import br.com.gustavo.makima.R

// A visão de mês da Agenda: sete colunas a partir de domingo, até duas faixas por dia e "+N".

private val LETTERS = listOf("D", "S", "T", "Q", "Q", "S", "S")

fun drawMonth(ctx: Context, id: Int, g: Grid, cfg: WidgetConfig): RemoteViews {
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_AGENDA, cfg), setOf(ActionKind.TASK), { parseAgenda(it).without(LockStore.agents(ctx)) })
    val today = dayKey()
    val month = cfg.ui.month ?: today.take(7)
    return Pen(ctx, id, cfg, "kaguya").run {
        val tools = listOfNotNull(
            Tool(R.drawable.wg_ic_left, "Mês anterior", Taps.look("month", shiftMonth(month, -1))),
            Tool(R.drawable.wg_ic_right, "Próximo mês", Taps.look("month", shiftMonth(month, 1))),
            Tool(R.drawable.wg_ic_list, "Ver em lista", Taps.option("view", "list")),
        )
        val back = if (month != today.take(7)) button(R.layout.widget_button_wrap, "Hoje", Taps.look("month", "")) else null
        // O mês usa toda a altura: a linha de baixo só aparece quando os dados estão velhos.
        val old = foot is Foot.Updated && foot.old
        frame(monthName(month, today), "makima://kaguya/calendario", foot, footed = old, big = true, tools = tools, first = back).apply {
            // Folhear nunca esvazia o cartão: enquanto a internet não responde, a grade já aparece, sem as faixas.
            if (load !is Load.Data && load !is Load.Loading) { state(load); return@apply }
            val items = (load as? Load.Data)?.value?.days.orEmpty().associate { it.date to it.items }
            val weeks = monthCells(month).chunked(7)
            // Cada semana precisa de 52 dp para duas faixas; com seis semanas, só num widget mais alto.
            val strips = if (g.rows >= if (weeks.size > 5) 5 else 4) 2 else 1
            body(
                piece(R.layout.widget_line_letters).apply { LETTERS.forEach { addView(R.id.wg_line, text(R.layout.widget_month_letter, it, 11f) { p -> p.ink3 }) } },
                *weeks.map { week -> piece(R.layout.widget_line_fill).apply { setInt(R.id.wg_line, "setGravity", Gravity.TOP); week.forEach { addView(R.id.wg_line, cell(it, items[it].orEmpty(), today, cfg.private, strips)) } } }.toTypedArray(),
            )
        }
    }
}

/** Os dias da grade, em semanas inteiras de domingo a sábado. Nulo = casa vazia, antes do dia 1 ou depois do último. */
fun monthCells(month: String): List<String?> {
    val first = "$month-01"
    val next = shiftMonth(month, 1)
    val days = generateSequence(first) { shiftDay(it, 1) }.takeWhile { !it.startsWith(next) }.toList()
    val padded = List<String?>(dowOf(first)) { null } + days
    return padded + List((7 - padded.size % 7) % 7) { null }
}

/** @param strips Quantas faixas cabem. Havendo mais itens, a última vira "+N"; quando só cabe uma, vira "3 itens". */
private fun Pen.cell(date: String?, items: List<AgendaItem>, today: String, private: Boolean, strips: Int): RemoteViews = piece(R.layout.widget_month_day).apply {
    if (date == null) { setViewVisibility(R.id.wg_row, View.INVISIBLE); return@apply }
    val number = date.takeLast(2).toInt()
    setTextViewText(R.id.wg_day_number, "$number")
    show(R.id.wg_day_dot, date == today)
    tint(R.id.wg_day_dot) { it.accent }
    ink(R.id.wg_day_number) { if (date == today) it.onAccent else it.ink1 }
    val shown = if (items.size <= strips) items.size else strips - 1
    for ((n, ids) in listOf(Triple(R.id.wg_strip1, R.id.wg_strip1_bg, R.id.wg_strip1_text), Triple(R.id.wg_strip2, R.id.wg_strip2_bg, R.id.wg_strip2_text)).withIndex()) {
        val i = items.take(shown).getOrNull(n)
        show(ids.first, i != null)
        if (i == null) continue
        val color = hexColor(i.color)
        tint(ids.second) { if (i.private) soft(it) else color ?: it.accent }
        setTextViewText(ids.third, if (private) "" else i.title)
        ink(ids.third) { if (i.private) it.ink1 else color?.let(::onColor) ?: it.onAccent }
    }
    line(R.id.wg_plus, when { items.size <= shown -> null; shown == 0 -> "${items.size} itens"; else -> "+${items.size - shown}" }) { it.ink3 }
    setContentDescription(R.id.wg_row, "$number de ${monthName(date, date).lowercase()}, " + when (items.size) { 0 -> "nenhum item"; 1 -> "1 item"; else -> "${items.size} itens" })
    setOnClickPendingIntent(R.id.wg_row, tap(Taps.open("makima://kaguya/calendario")))
}
