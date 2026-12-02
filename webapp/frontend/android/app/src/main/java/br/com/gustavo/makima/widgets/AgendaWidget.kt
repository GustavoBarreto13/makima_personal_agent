package br.com.gustavo.makima.widgets

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.LocalContext
import androidx.glance.action.actionParametersOf
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.ColumnScope
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.unit.ColorProvider
import androidx.glance.unit.ColorProvider as FixedColor
import org.json.JSONObject

/** Agenda: tarefas, eventos, aniversários, contas e cinema dos próximos dias (período e tipos configuráveis). */
class AgendaWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val cfg = WidgetStore.config(context, GlanceAppWidgetManager(context).getAppWidgetId(id))
        val load = loadSource(context, SourceKey.of(SourceKey.KIND_AGENDA, cfg), ::parseAgenda)
        provideContent { AgendaContent(context, cfg, load) }
    }
}

class AgendaReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = AgendaWidget()
    override fun onEnabled(context: Context) = WidgetUpdater.schedule(context)
    override fun onDeleted(context: Context, appWidgetIds: IntArray) = appWidgetIds.forEach { WidgetStore.deleteConfig(context, it) }
}

/** Cada tipo de item usa o acento do agente de onde vem (Kaguya, Komi, Nami, Akane, Frieren, Violet) — o mesmo do mockup. */
private fun agentOf(kind: String) = when (kind) { "birthday" -> "komi"; "bill" -> "nami"; "session" -> "akane"; "reading" -> "frieren"; "diary" -> "violet"; else -> "kaguya" }
private fun glyph(kind: String) = when (kind) { "task" -> "☐"; "birthday" -> "✦"; "bill" -> "R$"; "session" -> "▶"; "reading" -> "▤"; "diary" -> "✎"; else -> "◷" }

@Composable
private fun AgendaContent(ctx: Context, cfg: JSONObject, load: Load<AgendaPayload>) {
    val c = WColors("kaguya")
    val g = gridOf(LocalSize.current)
    val discreet = cfg.optBoolean("discreet")
    val days = cfg.optInt("days", SourceKey.DEFAULT_AGENDA_DAYS)
    val today = dayKey()

    WidgetCard(c, onClick = openApp(ctx, "makima://kaguya")) {
        Column(modifier = GlanceModifier.fillMaxSize()) {
            if (StateBody(c, ctx, load)) return@Column
            val data = load as Load.Data<AgendaPayload>
            val all = data.value.days
            val late = data.value.overdue
            val flat = all.flatMap { d -> d.items.map { d to it } }
            val title = if (days == 1) "Hoje" else if (days <= 7) "Próx. $days dias" else "Agenda"
            if (g.cols <= 2 && g.rows <= 2) {
                NextEvent(c, ctx, flat, late, discreet, today)
            } else {
                WidgetHeader(c, title, null, if (data.stale) null else openApp(ctx, "makima://kaguya/nova"), narrow = g.cols <= 2)
                if (flat.isEmpty() && late.isEmpty()) Message(c, if (days == 1) "Dia livre" else "Período livre") else DayList(c, ctx, all, late, g, discreet, today)
            }
            StaleLine(c, load)
        }
    }
}

/** 2×2: o PRÓXIMO compromisso (não tarefa) em destaque, e o que vem depois. */
@Composable
private fun NextEvent(c: WColors, ctx: Context, flat: List<Pair<AgendaDay, AgendaItem>>, late: List<TaskItem>, discreet: Boolean, today: String) {
    // Só atrasadas (nada marcado daqui para a frente): a mais antiga em destaque, com a caixinha de concluir.
    if (flat.isEmpty() && late.isNotEmpty()) {
        val t = late.first()
        if (discreet) return Message(c, "${late.size} ${if (late.size == 1) "atrasada" else "atrasadas"}")
        Column(modifier = GlanceModifier.fillMaxSize().clickable(openApp(ctx, "makima://kaguya/tarefa/${t.id}"))) {
            WText("Atrasada", c.danger, 12, bold = true)
            WText(t.title, c.ink1, 16, bold = true, maxLines = 4, modifier = GlanceModifier.defaultWeight())
            Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                WText((t.due?.let { pastLabel(it, today) } ?: "") + if (late.size > 1) " · +${late.size - 1}" else "", c.danger, 12, modifier = GlanceModifier.defaultWeight())
                CheckBox(c, false, t.priority, actionRunCallback<CompleteTaskAction>(actionParametersOf(KEY_ID to t.id, KEY_TITLE to t.title)))
            }
        }
        return
    }
    val first = flat.firstOrNull { it.second.kind != "task" } ?: flat.firstOrNull() ?: return Message(c, "Nada marcado")
    val second = flat.firstOrNull { it !== first && it.second.kind != "task" } ?: flat.firstOrNull { it !== first }
    val k = WColors(agentOf(first.second.kind))
    Column(modifier = GlanceModifier.fillMaxSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            hexColor(first.second.color)?.let { Dot(FixedColor(it), 8); Spacer(GlanceModifier.width(6.dp)) }
            WText((dayLabel(first.first.date, today) ?: "") + (timeLabel(first.second)?.let { " · $it" } ?: ""), k.accentText, 12, bold = true)
        }
        WText(if (discreet) "${flat.size} ${if (flat.size == 1) "compromisso" else "compromissos"}" else first.second.title, c.ink1, 16, bold = true, maxLines = 3, modifier = GlanceModifier.defaultWeight())
        if (!discreet && second != null) WText(second.second.title, c.ink3, 12)
        WText("${flat.size} ${if (flat.size == 1) "item" else "itens"}" + if (late.isNotEmpty()) " · ${late.size} atrasadas" else "", if (late.isNotEmpty()) c.danger else c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
    }
}

/**
 * Todos os dias com algo (e hoje), numa lista que ROLA — nada é cortado nem some. Antes a agenda tinha um "orçamento" de
 * linhas e, com muitos eventos de hoje, o resto (tarefas, animes, aniversários) ficava de fora.
 * No modo discreto cada dia mostra só a contagem.
 */
@Composable
private fun ColumnScope.DayList(c: WColors, ctx: Context, all: List<AgendaDay>, late: List<TaskItem>, g: Grid, discreet: Boolean, today: String) {
    val pendingToday = all.firstOrNull { it.date == today }?.items?.count { it.kind == "task" } ?: 0
    LazyColumn(modifier = GlanceModifier.fillMaxWidth().defaultWeight()) {
        // "Atrasadas" no topo, como em Hoje na Kaguya: tarefas abertas que venceram antes de hoje (a grade do calendário só olha para a frente).
        if (late.isNotEmpty()) {
            item { WText("Atrasadas · ${late.size}", c.danger, 12, bold = true, modifier = GlanceModifier.fillMaxWidth().padding(top = 2.dp, bottom = 2.dp)) }
            if (discreet) item { WText("${late.size} ${if (late.size == 1) "tarefa" else "tarefas"}", c.ink3, 12, modifier = GlanceModifier.padding(bottom = 4.dp)) }
            else items(late.size) { i -> OverdueRow(c, late[i], today) }
        }
        if (pendingToday > 0 && g.rows >= 3) item {
            WText("$pendingToday ${if (pendingToday == 1) "tarefa pendente" else "tarefas pendentes"}", c.accentText, 12, bold = true, modifier = GlanceModifier.padding(bottom = 4.dp))
        }
        items(all.size) { i -> DayRow(c, ctx, all[i], discreet, today, wide = g.cols >= 3) }
    }
}

@Composable
private fun OverdueRow(c: WColors, t: TaskItem, today: String) {
    Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        CheckBox(c, false, t.priority, actionRunCallback<CompleteTaskAction>(actionParametersOf(KEY_ID to t.id, KEY_TITLE to t.title)))
        Column(modifier = GlanceModifier.defaultWeight().clickable(openApp(LocalContext.current, "makima://kaguya/tarefa/${t.id}"))) { WText(t.title, c.ink1, 14, maxLines = 2) }
        Spacer(GlanceModifier.width(8.dp))
        WText(t.due?.let { pastLabel(it, today) } ?: "", c.danger, 12)
    }
}

@Composable
private fun DayRow(c: WColors, ctx: Context, d: AgendaDay, discreet: Boolean, today: String, wide: Boolean) {
    Row(modifier = GlanceModifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Column(modifier = GlanceModifier.width(36.dp).clickable(openApp(ctx, "makima://kaguya/calendario")), horizontalAlignment = Alignment.CenterHorizontally) {
            WText(dowShort(d.date), c.ink3, 11)
            if (d.date == today) Dot(c.accent, 26) { WText("${d.date.takeLast(2).toInt()}", c.onAccent, 13, bold = true) }
            else WText("${d.date.takeLast(2).toInt()}", c.ink1, 15, bold = true)
        }
        Spacer(GlanceModifier.width(8.dp))
        Column(modifier = GlanceModifier.defaultWeight()) {
            when {
                d.items.isEmpty() -> WText("Nada marcado", c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
                discreet -> WText("${d.items.size} ${if (d.items.size == 1) "item" else "itens"}", c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
                else -> d.items.forEach { Pill(ctx, it, wide) }
            }
        }
    }
}

/** Texto de horário como no widget do Google: "14:30–15:15", ou só o início quando não há fim. */
private fun timeLabel(item: AgendaItem): String? = item.time?.let { t -> if (item.end != null && item.end != t) "$t–${item.end}" else t }

/** Toque no item: a tarefa abre no app; o resto abre o Calendário da Kaguya. */
private fun itemLink(item: AgendaItem) = if (item.kind == "task" && item.id != null) "makima://kaguya/tarefa/${item.id}" else "makima://kaguya/calendario"

@Composable
private fun Pill(ctx: Context, item: AgendaItem, wide: Boolean) {
    val own = hexColor(item.color)
    val k = WColors(agentOf(item.kind))
    // Com cor de calendário: pílula sólida nessa cor (como no Google); sem cor: o tom do agente de onde o item vem.
    val bg: ColorProvider = own?.let { FixedColor(it) } ?: k.tint
    val fg: ColorProvider = own?.let { FixedColor(onColor(it)) } ?: k.accentText
    val glyph = if (item.kind == "event") null else glyph(item.kind)
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(bottom = 2.dp).background(bg).cornerRadius(10.dp).padding(horizontal = 8.dp, vertical = 4.dp).clickable(openApp(ctx, itemLink(item))),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (glyph != null) { WText(glyph, fg, 12, bold = true); Spacer(GlanceModifier.width(6.dp)) }
        Column(modifier = GlanceModifier.defaultWeight()) {
            WText(item.title, fg, 13)
            if (wide && !item.loc.isNullOrBlank()) WText(item.loc, fg, 11)
        }
        timeLabel(item)?.let { Spacer(GlanceModifier.width(6.dp)); WText(it, fg, 12) }
    }
}
