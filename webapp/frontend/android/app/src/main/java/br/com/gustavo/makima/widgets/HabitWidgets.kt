package br.com.gustavo.makima.widgets

import android.content.Context
import android.widget.RemoteViews
import br.com.gustavo.makima.R

// Hábitos e Um hábito (spec 098, US4). Um toque marca, outro desmarca. Nada de porcentagem, sequência ou dia perdido
// (FR-047).

/** Os nomes destas classes não mudam nunca: é por eles que o Android acha os widgets que já estão na tela. */
class HabitsReceiver : ViewsReceiver()
class HabitReceiver : ViewsReceiver()

/** No modo privado o nome não é guardado nem na lista de ações. Quem veio marcado do servidor é desmarcado com outra ação. */
private fun toggle(ctx: Context, h: HabitItem, private: Boolean) = when {
    !h.doneToday -> Taps.act(ActionKind.HABIT, h.id, if (private) "" else h.name)
    WidgetStore.actions(ctx).undoable(ActionKind.HABIT, h.id, System.currentTimeMillis()) != null -> Taps.undoRow(ActionKind.HABIT, h.id)
    else -> Taps.act(ActionKind.HABIT_OFF, h.id, if (private) "" else h.name)
}

private fun say(h: HabitItem) = if (h.doneToday) "${h.name}, marcado. Toque para desmarcar" else "Marcar ${h.name}"

fun drawHabits(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val now = System.currentTimeMillis()
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_HABITS, cfg), ActionKind.HABITS, ::parseHabits)
    // Os que faltam primeiro. O que acabou de ser marcado fica no lugar até o Desfazer acabar, para a linha não fugir do dedo.
    val fresh = WidgetStore.actions(ctx).all.filter { it.kind == ActionKind.HABIT && now - it.at < WidgetAction.UNDO_WINDOW_MS }.map { it.ref }
    val habits = (load as? Load.Data)?.value?.items.orEmpty().sortedBy { it.doneToday && it.id !in fresh }
    return Pen(ctx, id, cfg, "kaguya").run {
        frame(if (g.rows > 1 || load !is Load.Data) "Hábitos" else null, "makima://kaguya/habitos", foot, footed = g.rows > 2 || (g.rows == 2 && speaks(foot))).apply {
            if (state(load)) return@apply
            val left = habits.count { !it.doneToday }
            when {
                habits.isEmpty() -> message("Nenhum hábito para hoje.")
                cfg.private -> message(if (left == 0) "Tudo marcado por hoje." else "$left para hoje")
                else -> list(habits.map { h -> h.id.toLong() to habit(h) }, types = 1)
            }
        }
    }
}

private fun Pen.habit(h: HabitItem): RemoteViews = piece(R.layout.widget_row_task).apply {
    setImageViewResource(R.id.wg_check, if (h.doneToday) R.drawable.wg_ring_on else R.drawable.wg_ring_off)
    tint(R.id.wg_check) { hexColor(h.color) ?: it.accent }
    setContentDescription(R.id.wg_check, say(h))
    setTextViewText(R.id.wg_row_title, h.name)
    ink(R.id.wg_row_title) { if (h.doneToday) it.ink3 else it.ink1 }
    show(R.id.wg_row_detail, false); show(R.id.wg_row_time, false)
    setInt(R.id.wg_rule, "setImageAlpha", 0)
    val tap = toggle(ctx, h, private = false)
    setOnClickFillInIntent(R.id.wg_check, tap)
    setOnClickFillInIntent(R.id.wg_row, tap)
}

/** Um hábito só: o cartão inteiro é o botão. */
fun drawHabit(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_HABITS, cfg), ActionKind.HABITS, ::parseHabits)
    val h = (load as? Load.Data)?.value?.items?.let { all -> all.firstOrNull { it.id == cfg.habitId } ?: all.firstOrNull() }
    return Pen(ctx, id, cfg, "kaguya").run {
        frame(null, "makima://kaguya/habitos", null, footed = false).apply {
            if (state(load)) return@apply
            if (h == null) return@apply message("Escolha um hábito.", "Escolher", Taps.adjust())
            val name = if (cfg.private) "Hábito" else h.name
            val mark = piece(R.layout.widget_tool).apply {
                setImageViewResource(R.id.wg_tool, if (h.doneToday) R.drawable.wg_ring_on else R.drawable.wg_ring_off)
                tint(R.id.wg_tool) { hexColor(h.color) ?: it.accent }
                flush()
            }
            val said = (foot as? Foot.Note)?.text ?: if (h.doneToday) "Marcado hoje" else "Toque para marcar"
            if (g.rows <= 1) body(line(R.layout.widget_line_fill, mark, piece(R.layout.widget_two_lines).apply {
                setTextViewText(R.id.wg_row_title, name); ink(R.id.wg_row_title) { it.ink1 }
                line(R.id.wg_row_detail, said) { it.ink3 }
            })) else body(mark, text(R.layout.widget_text_fill, name, 16f, 2) { it.ink1 }, text(R.layout.widget_text, said, 12f, 2) { it.ink3 })
            setContentDescription(android.R.id.background, if (cfg.private) "$name, $said" else say(h))
            setOnClickPendingIntent(android.R.id.background, tap(toggle(ctx, h, cfg.private)))
        }
    }
}
