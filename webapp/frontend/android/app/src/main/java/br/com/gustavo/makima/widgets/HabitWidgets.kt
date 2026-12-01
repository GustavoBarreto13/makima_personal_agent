package br.com.gustavo.makima.widgets

import android.content.Context
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.LocalSize
import androidx.glance.action.Action
import androidx.glance.action.actionParametersOf
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.provideContent
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.TextAlign
import org.json.JSONObject

private val LETTERS = listOf("D", "S", "T", "Q", "Q", "S", "S")

private fun toggle(h: HabitItem): Action = actionRunCallback<ToggleHabitAction>(actionParametersOf(KEY_ID to h.id, KEY_DONE to h.doneToday))

/** Uma célula da semana: feito (cheia, na cor do hábito), aberto de hoje (aro, toque marca), não feito, fora da agenda, futuro. */
@Composable
private fun WeekCell(c: WColors, h: HabitItem, i: Int, today: Int, size: Int) {
    val color = c.custom(h.color)
    val state = h.week.getOrElse(i) { "future" }
    // Só a célula de hoje responde ao toque (marcar/desmarcar): dias passados não se editam pelo widget.
    val click = if (i == today && (state == "pending" || state == "done")) toggle(h) else null
    when (state) {
        "done" -> Dot(color, size, click) { WText("✓", c.onAccent, 13, bold = true) }
        "pending" -> RingDot(color, c.card, size, click)
        "miss" -> Dot(c.card2, size)
        "off" -> Box(modifier = GlanceModifier.size(size.dp), contentAlignment = Alignment.Center) { Dot(c.line, 6) }
        else -> RingDot(c.line, c.card, size)
    }
}

// ── Grade da semana (4×2, 4×3): vários hábitos ────────────────────────────────────────────────────────

class HabitsWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val cfg = WidgetStore.config(context, GlanceAppWidgetManager(context).getAppWidgetId(id))
        val load = loadSource(context, SourceKey.of(SourceKey.KIND_HABITS, cfg), ::parseHabits)
        provideContent { HabitGridContent(context, cfg, load) }
    }
}

class HabitsReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = HabitsWidget()
    override fun onEnabled(context: Context) = WidgetUpdater.schedule(context)
    override fun onDeleted(context: Context, appWidgetIds: IntArray) = appWidgetIds.forEach { WidgetStore.deleteConfig(context, it) }
}

@Composable
private fun HabitGridContent(ctx: Context, cfg: JSONObject, load: Load<HabitsPayload>) {
    val c = WColors("kaguya")
    val g = gridOf(LocalSize.current)
    val discreet = cfg.optBoolean("discreet")
    WidgetCard(c) {
        Column(modifier = GlanceModifier.fillMaxSize()) {
            if (StateBody(c, ctx, load)) return@Column
            val p = (load as Load.Data<HabitsPayload>).value
            if (p.items.isEmpty()) return@Column Message(c, "Nenhum hábito para hoje")
            val list = p.items.take(if (g.rows >= 3) 5 else 3)
            Row(modifier = GlanceModifier.fillMaxWidth().height(24.dp), verticalAlignment = Alignment.CenterVertically) {
                WText("Hábitos", c.accentText, 15, bold = true, modifier = GlanceModifier.defaultWeight())
                LETTERS.forEachIndexed { i, l ->
                    Box(modifier = GlanceModifier.width(30.dp), contentAlignment = Alignment.Center) { WText(l, if (i == p.todayIndex) c.accent else c.ink3, 12, bold = i == p.todayIndex) }
                }
            }
            for (h in list) {
                Row(modifier = GlanceModifier.fillMaxWidth().height(40.dp), verticalAlignment = Alignment.CenterVertically) {
                    Dot(c.custom(h.color), 8)
                    Spacer(GlanceModifier.width(6.dp))
                    WText(if (discreet) "Hábito" else h.name, c.ink1, 13, modifier = GlanceModifier.defaultWeight())
                    for (i in 0..6) Box(modifier = GlanceModifier.width(30.dp), contentAlignment = Alignment.Center) { WeekCell(c, h, i, p.todayIndex, 22) }
                }
            }
            StaleLine(c, load)
            UndoLine(c, ctx, "habit")
        }
    }
}

// ── Um hábito: anel (2×2) ou semana em bolinhas (4×1) ─────────────────────────────────────────────────

class HabitWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val cfg = WidgetStore.config(context, GlanceAppWidgetManager(context).getAppWidgetId(id))
        val load = loadSource(context, SourceKey.of(SourceKey.KIND_HABITS, cfg), ::parseHabits)
        provideContent { OneHabitContent(context, cfg, load) }
    }
}

class HabitReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = HabitWidget()
    override fun onEnabled(context: Context) = WidgetUpdater.schedule(context)
    override fun onDeleted(context: Context, appWidgetIds: IntArray) = appWidgetIds.forEach { WidgetStore.deleteConfig(context, it) }
}

@Composable
private fun OneHabitContent(ctx: Context, cfg: JSONObject, load: Load<HabitsPayload>) {
    val c = WColors("kaguya")
    val g = gridOf(LocalSize.current)
    val discreet = cfg.optBoolean("discreet")
    // A forma segue o tamanho que o usuário deu: baixo e largo (4×1) = semana; maior = anel. A config só escolhe o hábito.
    val week = g.rows <= 1
    WidgetCard(c) {
        Column(modifier = GlanceModifier.fillMaxSize()) {
            if (StateBody(c, ctx, load)) return@Column
            val p = (load as Load.Data<HabitsPayload>).value
            val h = p.items.firstOrNull { it.id == cfg.optInt("habitId", -1) } ?: p.items.firstOrNull() ?: return@Column Message(c, "Sem hábito")
            val name = if (discreet) "Hábito" else h.name
            val sub = "${h.consistency}% · ${h.recentDone}/${h.recentTotal} dias"
            if (week) {
                Row(modifier = GlanceModifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically) {
                    Column(modifier = GlanceModifier.defaultWeight()) {
                        WText(name, c.ink1, 14, bold = true)
                        WText(sub, c.ink3, 11)
                    }
                    for (i in 0..6) Box(modifier = GlanceModifier.width(30.dp), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            WText(LETTERS[i], if (i == p.todayIndex) c.accent else c.ink3, 10)
                            WeekCell(c, h, i, p.todayIndex, 22)
                        }
                    }
                }
            } else {
                val dark = (ctx.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
                val colors = WidgetPalette.of("kaguya", dark)
                val ring = ringBitmap(h.consistency / 100f, parseArgb(h.color) ?: colors.accent.toArgb(), colors.card2.toArgb(), 168)
                Column(
                    modifier = GlanceModifier.fillMaxSize().clickable(toggle(h)),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Box(modifier = GlanceModifier.defaultWeight().fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Image(ImageProvider(ring), contentDescription = "Consistência ${h.consistency}%", modifier = GlanceModifier.size(72.dp))
                        WText(if (h.doneToday) "✓" else "${h.consistency}", if (h.doneToday) c.success else c.ink1, if (h.doneToday) 24 else 18, bold = true)
                    }
                    WText(name, c.ink1, 14, bold = true, align = TextAlign.Center, modifier = GlanceModifier.fillMaxWidth())
                    WText(sub, c.ink3, 11, align = TextAlign.Center, modifier = GlanceModifier.fillMaxWidth())
                }
            }
            if (!week) { StaleLine(c, load); UndoLine(c, ctx, "habit") }
        }
    }
}

private fun parseArgb(hex: String?): Int? {
    val h = hex?.trim()?.removePrefix("#") ?: return null
    return if (h.length == 6 && h.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) (0xFF000000L or h.toLong(16)).toInt() else null
}

/** O anel de consistência: o Glance não desenha arcos, então vira um bitmap pequeno (cache do sistema). */
private fun ringBitmap(fraction: Float, color: Int, track: Int, px: Int): Bitmap {
    val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(bmp)
    val stroke = px * 0.11f
    val rect = RectF(stroke / 2, stroke / 2, px - stroke / 2, px - stroke / 2)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = stroke; strokeCap = Paint.Cap.ROUND }
    paint.color = track
    canvas.drawArc(rect, 0f, 360f, false, paint)
    paint.color = color
    canvas.drawArc(rect, -90f, 360f * fraction.coerceIn(0f, 1f), false, paint)
    return bmp
}
