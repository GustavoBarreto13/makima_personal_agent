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
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.width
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

/** Cada tipo de item usa o acento do agente de onde vem (Kaguya, Komi, Nami, Akane) — o mesmo do mockup. */
private fun agentOf(kind: String) = when (kind) { "birthday" -> "komi"; "bill" -> "nami"; "session" -> "akane"; else -> "kaguya" }
private fun glyph(kind: String) = when (kind) { "task" -> "☐"; "birthday" -> "✦"; "bill" -> "R$"; "session" -> "▶"; else -> "◷" }

@Composable
private fun AgendaContent(ctx: Context, cfg: JSONObject, load: Load<List<AgendaDay>>) {
    val c = WColors("kaguya")
    val g = gridOf(LocalSize.current)
    val discreet = cfg.optBoolean("discreet")
    val days = cfg.optInt("days", 7)
    val today = dayKey()

    WidgetCard(c, onClick = openApp(ctx, "makima://kaguya")) {
        Column(modifier = GlanceModifier.fillMaxSize()) {
            if (StateBody(c, ctx, load)) return@Column
            val data = load as Load.Data<List<AgendaDay>>
            val all = data.value
            val flat = all.flatMap { d -> d.items.map { d to it } }
            val title = if (days == 1) "Hoje" else "Próx. $days dias"
            if (g.cols <= 2 && g.rows <= 2) {
                NextEvent(c, flat, discreet, today)
            } else {
                WidgetHeader(c, title, null, null, narrow = g.cols <= 2)
                if (flat.isEmpty()) Message(c, if (days == 1) "Dia livre" else "Período livre") else DayList(c, all, flat.size, g, discreet, today)
            }
            StaleLine(c, load)
        }
    }
}

/** 2×2: o PRÓXIMO compromisso (não tarefa) em destaque, e o que vem depois. */
@Composable
private fun NextEvent(c: WColors, flat: List<Pair<AgendaDay, AgendaItem>>, discreet: Boolean, today: String) {
    val first = flat.firstOrNull { it.second.kind != "task" } ?: flat.firstOrNull() ?: return Message(c, "Nada marcado")
    val second = flat.firstOrNull { it !== first && it.second.kind != "task" } ?: flat.firstOrNull { it !== first }
    val k = WColors(agentOf(first.second.kind))
    Column(modifier = GlanceModifier.fillMaxSize()) {
        WText((dayLabel(first.first.date, today) ?: "") + (first.second.time?.let { " · $it" } ?: ""), k.accentText, 12, bold = true)
        WText(if (discreet) "${flat.size} ${if (flat.size == 1) "compromisso" else "compromissos"}" else first.second.title, c.ink1, 16, bold = true, maxLines = 3, modifier = GlanceModifier.defaultWeight())
        if (!discreet && second != null) WText(second.second.title, c.ink3, 12)
        WText("${flat.size} ${if (flat.size == 1) "item" else "itens"}", c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
    }
}

/** Um dia da agenda já cortado para caber: [items] são só os que cabem (vazio = "Nada marcado" ou, no modo discreto, só a contagem). */
data class PlannedDay(val day: AgendaDay, val items: List<AgendaItem>)

/** O que o widget consegue desenhar: os dias (cortados) e quantos itens ficaram de fora. */
data class AgendaPlan(val days: List<PlannedDay>, val hidden: Int)

/**
 * Decide o que cabe em [budget] linhas. Regra que importa: um dia com MAIS itens do que cabe **é cortado**, nunca descartado —
 * antes, hoje com 5 tarefas num widget de 3 linhas sumia inteiro e o widget ficava vazio.
 * No modo discreto cada dia custa uma linha (só a contagem).
 */
fun planAgenda(all: List<AgendaDay>, today: String, budget: Int, discreet: Boolean): AgendaPlan {
    var remaining = budget
    var shownItems = 0
    val days = mutableListOf<PlannedDay>()
    for (d in all) {
        if (remaining <= 0) break
        when {
            d.items.isEmpty() -> if (d.date == today) { days += PlannedDay(d, emptyList()); remaining -= 1 } // hoje livre aparece; outro dia livre não gasta linha
            discreet -> { days += PlannedDay(d, d.items); shownItems += d.items.size; remaining -= 1 }
            else -> { val take = d.items.take(remaining); days += PlannedDay(d, take); shownItems += take.size; remaining -= take.size }
        }
    }
    return AgendaPlan(days, all.sumOf { it.items.size } - shownItems)
}

@Composable
private fun DayList(c: WColors, all: List<AgendaDay>, total: Int, g: Grid, discreet: Boolean, today: String) {
    val pendingToday = all.firstOrNull { it.date == today }?.items?.count { it.kind == "task" } ?: 0
    val chipRow = if (pendingToday > 0 && g.rows >= 3) 1 else 0
    val budget = (if (g.rows >= 4) 6 else if (g.rows == 3) 4 else 3) - chipRow
    val plan = planAgenda(all, today, budget, discreet)
    Column(modifier = GlanceModifier.fillMaxWidth()) {
        if (chipRow > 0) WText("$pendingToday ${if (pendingToday == 1) "tarefa pendente" else "tarefas pendentes"}", c.accentText, 12, bold = true, modifier = GlanceModifier.padding(bottom = 4.dp))
        for (planned in plan.days) {
            val d = planned.day
            Row(modifier = GlanceModifier.fillMaxWidth().padding(vertical = 3.dp)) {
                Column(modifier = GlanceModifier.width(36.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    WText(dowShort(d.date), c.ink3, 11)
                    if (d.date == today) Dot(c.accent, 26) { WText("${d.date.takeLast(2).toInt()}", c.onAccent, 13, bold = true) }
                    else WText("${d.date.takeLast(2).toInt()}", c.ink1, 15, bold = true)
                }
                Spacer(GlanceModifier.width(8.dp))
                Column(modifier = GlanceModifier.defaultWeight()) {
                    when {
                        d.items.isEmpty() -> WText("Nada marcado", c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
                        discreet -> WText("${d.items.size} ${if (d.items.size == 1) "item" else "itens"}", c.ink3, 12, modifier = GlanceModifier.padding(top = 4.dp))
                        else -> planned.items.forEach { Pill(it) }
                    }
                }
            }
        }
        if (plan.hidden > 0) WText("+${plan.hidden} ${if (plan.hidden == 1) "item" else "itens"} depois", c.ink3, 11, modifier = GlanceModifier.padding(top = 2.dp))
    }
}

@Composable
private fun Pill(item: AgendaItem) {
    val k = WColors(agentOf(item.kind))
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(bottom = 2.dp).background(k.tint).cornerRadius(10.dp).padding(horizontal = 8.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        WText(glyph(item.kind), k.accentText, 12, bold = true)
        Spacer(GlanceModifier.width(6.dp))
        WText(item.title, k.accentText, 13, modifier = GlanceModifier.defaultWeight())
        if (item.time != null) WText(item.time, k.accentText, 12)
    }
}
