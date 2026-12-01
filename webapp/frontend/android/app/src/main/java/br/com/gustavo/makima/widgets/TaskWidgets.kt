package br.com.gustavo.makima.widgets

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.actionParametersOf
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.ColumnScope
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.appwidget.provideContent
import org.json.JSONObject

/** Lista de tarefas da Kaguya: qualquer visão, lista, filtro salvo ou tag (configurável, ver [WidgetConfigActivity]). */
class TasksWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val cfg = WidgetStore.config(context, GlanceAppWidgetManager(context).getAppWidgetId(id))
        val load = loadSource(context, SourceKey.of(SourceKey.KIND_TASKS, cfg), ::parseTasks)
        provideContent { TasksContent(context, cfg, load) }
    }
}

class TasksReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = TasksWidget()
    override fun onEnabled(context: Context) = WidgetUpdater.schedule(context)
    override fun onDeleted(context: Context, appWidgetIds: IntArray) = appWidgetIds.forEach { WidgetStore.deleteConfig(context, it) }
}

/** O que vai à direita da linha: "Ontem" em vermelho (atrasada), a hora (hoje/agrupado) ou o dia + hora. */
private fun metaOf(t: TaskItem, grouped: Boolean, today: String): Pair<String?, Boolean> = when {
    t.late -> (dayLabel(t.due, today) ?: "Atrasada") to true
    t.due == today || grouped -> t.time to false
    else -> (listOfNotNull(dayLabel(t.due, today), t.time).joinToString(" ").ifBlank { null }) to false
}

@Composable
private fun TasksContent(ctx: Context, cfg: JSONObject, load: Load<TasksPayload>) {
    val c = WColors("kaguya")
    val g = gridOf(LocalSize.current)
    val narrow = g.cols <= 2
    val discreet = cfg.optBoolean("discreet")
    val groupByDay = cfg.optBoolean("groupByDay")
    val today = dayKey()

    WidgetCard(c) {
        Column(modifier = GlanceModifier.fillMaxSize()) {
            if (StateBody(c, ctx, load)) return@Column
            val data = load as Load.Data<TasksPayload>
            val p = data.value
            if (narrow && g.rows <= 2) {
                NextTask(c, ctx, p, discreet, today)
            } else {
                WidgetHeader(c, if (discreet) "Tarefas" else p.title, p.total, if (data.stale || discreet) null else openApp(ctx, "makima://kaguya/nova"), narrow)
                when {
                    discreet -> CountBlock(c, p)
                    p.items.isEmpty() -> Message(c, "Tudo em dia")
                    else -> TaskList(c, p.items, groupByDay, narrow, today)
                }
                if (g.rows >= 3 && !narrow && !data.stale) WText("atualizado às ${clockLabel(data.fetchedAt)}", c.ink3, 11, modifier = GlanceModifier.fillMaxWidth().padding(top = 4.dp))
            }
            StaleLine(c, load)
            UndoLine(c, ctx, "task")
        }
    }
}

/** 2×2: a PRÓXIMA tarefa em destaque, com a caixinha de concluir (uma lista não cabe em 144×176 dp). */
@Composable
private fun ColumnScope.NextTask(c: WColors, ctx: Context, p: TasksPayload, discreet: Boolean, today: String) {
    val next = p.items.firstOrNull()
    if (discreet) return CountBlock(c, p)
    if (next == null) return Message(c, "Tudo em dia")
    val (meta, late) = metaOf(next, false, today)
    Column(modifier = GlanceModifier.fillMaxSize().clickable(openApp(ctx, "makima://kaguya"))) {
        WText(if (next.late) "Atrasada" else "Próxima", if (next.late) c.danger else c.accentText, 12, bold = true)
        WText(next.title, c.ink1, 16, bold = true, maxLines = 4, modifier = GlanceModifier.defaultWeight())
        Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            WText((meta ?: "sem hora") + if (p.total > 1) " · +${p.total - 1}" else "", if (late) c.danger else c.ink3, 12, modifier = GlanceModifier.defaultWeight())
            CheckBox(c, false, next.priority, actionRunCallback<CompleteTaskAction>(actionParametersOf(KEY_ID to next.id, KEY_TITLE to next.title)))
        }
    }
}

/** Modo discreto: só a contagem ("6 tarefas · 2 atrasadas"), sem nenhum título. */
@Composable
private fun CountBlock(c: WColors, p: TasksPayload) {
    Column(modifier = GlanceModifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically, horizontalAlignment = Alignment.CenterHorizontally) {
        WText("${p.total}", c.accentText, 40, bold = true)
        WText(
            (if (p.total == 1) "tarefa" else "tarefas") + if (p.late > 0) " · ${p.late} " + (if (p.late == 1) "atrasada" else "atrasadas") else "",
            if (p.late > 0) c.danger else c.ink3, 13, maxLines = 2,
        )
    }
}

private sealed interface TaskRow {
    data class Head(val label: String, val late: Boolean) : TaskRow
    data class Item(val t: TaskItem) : TaskRow
}

@Composable
private fun ColumnScope.TaskList(c: WColors, items: List<TaskItem>, groupByDay: Boolean, narrow: Boolean, today: String) {
    var last = ""
    val rows = buildList<TaskRow> {
        for (t in items) {
            if (groupByDay) {
                val g = if (t.late) "Atrasadas" else dayLabel(t.due, today) ?: "Sem data"
                if (g != last) { add(TaskRow.Head(g, g == "Atrasadas")); last = g }
            }
            add(TaskRow.Item(t))
        }
    }
    LazyColumn(modifier = GlanceModifier.fillMaxWidth().defaultWeight()) {
        items(rows.size) { i ->
            when (val r = rows[i]) {
                is TaskRow.Head -> WText(r.label, if (r.late) c.danger else c.ink3, 12, bold = true, modifier = GlanceModifier.fillMaxWidth().padding(top = 6.dp, bottom = 2.dp))
                is TaskRow.Item -> {
                    val (meta, late) = metaOf(r.t, groupByDay, today)
                    Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        CheckBox(c, false, r.t.priority, actionRunCallback<CompleteTaskAction>(actionParametersOf(KEY_ID to r.t.id, KEY_TITLE to r.t.title)))
                        Column(modifier = GlanceModifier.defaultWeight()) {
                            WText(r.t.title, c.ink1, 14, maxLines = if (narrow) 2 else 1)
                            if (narrow && meta != null) WText(meta, if (late) c.danger else c.ink3, 11)
                        }
                        if (!narrow && meta != null) {
                            Spacer(GlanceModifier.width(8.dp))
                            WText(meta, if (late) c.danger else c.ink3, 12)
                        }
                    }
                }
            }
        }
    }
}
