package br.com.gustavo.makima.widgets

import android.content.Context
import android.widget.RemoteViews
import br.com.gustavo.makima.R

// Widget Tarefas (spec 098, US2): Meu dia, ou uma lista com filtros. Concluir leva um toque, e a linha fica no lugar até
// o Desfazer acabar. Nada aqui conta atraso (FR-023).

/** O nome da classe não muda nunca: é por ele que o Android acha os widgets que já estão na tela de quem atualizou. */
class TasksReceiver : ViewsReceiver()

/** O que o widget precisa saber, venha de Meu dia ou de uma lista. */
private class Board(val title: String, val rows: List<TaskRow>, val first: TaskItem?, val left: Int)

private const val EMPTY = "Nada pedindo você agora."

fun drawTasks(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val day = cfg.view == "day"
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_TASKS, cfg), setOf(ActionKind.TASK)) { json ->
        if (day) parseDay(json).let { p -> Board("Meu dia", dayRows(p, cfg.open), p.priorities.firstOrNull(), p.priorities.count { !it.done }) }
        else parseTasks(json).let { p -> Board(cfg.title ?: p.title, listRows(p.items, cfg.sort, cfg.open, dayKey()), p.items.firstOrNull(), p.total) }
    }
    val small = g.cols <= 2
    val filtered = !day && cfg.filters.isNotEmpty()
    // O registro novo nasce no contexto do widget: na lista filtrada, ou para hoje em Meu dia.
    val add = Tool(R.drawable.wg_ic_add, "Adicionar tarefa", Taps.write("tarefa", cfg.filters["list_id"] ?: cfg.source.takeIf { !day && it.startsWith("project:") }?.substringAfter(":"), dayKey().takeIf { day }))
    val tools = if (small) listOf(add) else listOf(add, Tool(R.drawable.wg_ic_filter, "Filtros", Taps.adjust()), Tool(R.drawable.wg_ic_more, "Opções", Taps.adjust()))
    val board = (load as? Load.Data)?.value
    val title = when { cfg.private -> "Tarefas"; board != null -> board.title; day -> "Meu dia"; else -> cfg.title ?: "Tarefas" }

    return Pen(ctx, id, cfg, "kaguya").run {
        val one = small && !cfg.private && board?.first != null
        frame(if (one) null else title, "makima://kaguya", foot, footed = g.rows > 1, tools = if (load is Load.Data) tools else emptyList()).apply {
            if (state(load)) return@apply
            when {
                // Privado: as caixinhas somem, para ninguém concluir sem saber o quê.
                cfg.private -> message(if (day) "${board!!.left} para hoje" else "${board!!.left} na lista")
                board!!.rows.isEmpty() -> if (filtered) message("Nada com esses filtros.", "Limpar filtros", Taps.clearFilters()) else message(EMPTY)
                one -> body(first(board.first!!))
                else -> list(board.rows.map { row(it, board, cfg) }, types = 3)
            }
        }
    }
}

/** O widget pequeno: só a primeira prioridade. */
private fun Pen.first(t: TaskItem): RemoteViews = piece(R.layout.widget_first_task).apply {
    checkInto(this, t)
    setTextViewText(R.id.wg_row_title, t.title)
    strike(R.id.wg_row_title, t.done)
    ink(R.id.wg_row_title) { if (t.done) it.ink3 else it.ink1 }
    line(R.id.wg_row_detail, t.time) { it.ink3 }
    setOnClickPendingIntent(R.id.wg_check, tap(checkTap(t.id, t.title, t.done, t.payment)))
    setOnClickPendingIntent(R.id.wg_row_title, tap(if (t.done) checkTap(t.id, t.title, true) else Taps.open("makima://kaguya/tarefa/${t.id}")))
}

private fun Pen.row(row: TaskRow, board: Board, cfg: WidgetConfig): Pair<Long, RemoteViews> = when (row) {
    is TaskRow.Head -> rowId("head/" + row.key) to piece(R.layout.widget_row_head).apply {
        setImageViewResource(R.id.wg_arrow, if (row.open) R.drawable.wg_ic_down else R.drawable.wg_ic_right)
        tint(R.id.wg_arrow) { it.ink3 }
        setTextViewText(R.id.wg_row_title, row.label)
        ink(R.id.wg_row_title) { it.ink1 }
        line(R.id.wg_row_detail, if (row.open) null else "${row.count}") { it.ink3 }
        setContentDescription(R.id.wg_row, "${row.label}, ${row.count} ${if (row.count == 1) "tarefa" else "tarefas"}, ${if (row.open) "aberto" else "recolhido"}")
        // O toque já leva a lista de grupos abertos como ela fica depois dele.
        val open = board.rows.filterIsInstance<TaskRow.Head>().filter { it.open != (it.key == row.key) }.map { it.key }
        setOnClickFillInIntent(R.id.wg_row, Taps.option("open", open.joinToString(",")))
    }
    is TaskRow.More -> rowId("more/" + row.key) to piece(R.layout.widget_row_more).apply {
        setTextViewText(R.id.wg_row, "Mais ${row.n} na Kaguya")
        ink(R.id.wg_row) { it.accentText }
        setOnClickFillInIntent(R.id.wg_row, Taps.open(cfg.filters["list_id"]?.let { "makima://kaguya/lista/$it" } ?: "makima://kaguya"))
    }
    is TaskRow.Item -> row.t.id.toLong() to taskRow(row.t, first = board.rows.getOrNull(board.rows.indexOf(row) - 1) is TaskRow.Head)
}

/** A caixinha: 19 dp de desenho em 48 de toque, com a cor da prioridade. A prioridade também vai escrita no detalhe. */
private fun Pen.checkInto(v: RemoteViews, t: TaskItem) = v.run {
    setImageViewResource(R.id.wg_check, if (t.done) R.drawable.wg_check_on else R.drawable.wg_check_off)
    tint(R.id.wg_check) { if (t.done) it.ink3 else when (t.priority) { 3 -> it.danger; 2 -> it.warn; 1 -> it.accent; else -> it.ink3 } }
    setContentDescription(R.id.wg_check, if (t.payment && !t.done) "Abrir ${t.title}" else checkLabel(t.title, t.done))
}

/** @param first Logo abaixo do nome do grupo: não precisa do risco que separa da tarefa de cima. */
fun Pen.taskRow(t: TaskItem, first: Boolean): RemoteViews = piece(R.layout.widget_row_task).apply {
    checkInto(this, t)
    setTextViewText(R.id.wg_row_title, t.title)
    strike(R.id.wg_row_title, t.done)
    ink(R.id.wg_row_title) { if (t.done) it.ink3 else it.ink1 }
    line(R.id.wg_row_detail, if (t.private) null else detailOf(t, full = true)) { it.ink3 }
    line(R.id.wg_row_time, t.time) { if (t.done) it.ink3 else it.ink1 }
    tint(R.id.wg_rule) { if (first) it.card else soft(it) }
    setInt(R.id.wg_rule, "setImageAlpha", if (first) 0 else 255)
    val tap = checkTap(t.id, t.title, t.done, t.payment)
    setOnClickFillInIntent(R.id.wg_check, tap)
    // Concluída, a linha inteira desfaz: é o alvo que a pessoa procura quando tocou sem querer.
    setOnClickFillInIntent(R.id.wg_row, if (t.done) tap else Taps.open("makima://kaguya/tarefa/${t.id}"))
}
