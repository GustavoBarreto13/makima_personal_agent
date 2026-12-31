package br.com.gustavo.makima.widgets

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RectF
import android.os.SystemClock
import android.view.Gravity
import android.widget.RemoteViews
import br.com.gustavo.makima.R
import br.com.gustavo.makima.focus.FocusNotice
import org.json.JSONObject

// Widget Agora (spec 098, US4): uma sugestão por vez, com o primeiro passo, e o foco de 15 minutos. O tempo é contado
// pelo próprio Android (Chronometer), sem perguntar nada ao servidor.

class NowReceiver : ViewsReceiver()

private const val MINUTES = 15

fun drawNow(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val now = System.currentTimeMillis()
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_NOW, cfg), ActionKind.FOCUS + ActionKind.TASK, ::parseNow)
    val p = (load as? Load.Data)?.value
    val s = p?.suggestions?.takeIf { it.isNotEmpty() }?.let { it[cfg.ui.swap % it.size] }
    return Pen(ctx, id, cfg, "kaguya").run {
        val idle = p != null && p.focus == null && p.finished == null
        val tools = if (idle && p!!.suggestions.size > 1) listOf(Tool(R.drawable.wg_ic_swap, "Trocar de sugestão", Taps.look("swap", "${cfg.ui.swap + 1}"))) else emptyList()
        frame(if (idle || p == null) "Agora" else null, "makima://kaguya", foot, footed = g.rows > 2 || (g.rows == 2 && speaks(foot) && !(g.cols <= 2 && p?.focus != null)), tools = tools).apply {
            if (state(load)) return@apply
            val f = p!!.focus
            when {
                f != null -> {
                    body(focus(f, g, cfg.private, now))
                    // O disco anda de minuto em minuto, e em cada fim o cartão muda sozinho.
                    val next = listOfNotNull(f.endsAt, f.breakEndsAt).filter { it > now }.minOrNull()
                    if (f.pausedAt == null && next != null) WidgetUpdater.redrawLater(ctx, "focus", minOf(60_000L, next - now) + 300)
                }
                p.finished != null -> {
                    val (task, title) = p.finished
                    val hidden = cfg.private
                    body(
                        text(R.layout.widget_text_fill, if (hidden || title.isBlank()) "Foco encerrado" else title, 16f, 2) { it.ink1 },
                        line(R.layout.widget_line, button(R.layout.widget_button, "Concluir tarefa", Taps.act(ActionKind.TASK, task, if (hidden) "" else title), main = true, size = 13f), button(R.layout.widget_button, "Mais $MINUTES min", start(task, title, hidden), size = 13f)),
                    )
                }
                s == null -> message("Nada pedindo você agora.")
                else -> {
                    val hidden = cfg.private || s.private
                    val words = if (cfg.private) "Uma sugestão para você" else s.firstStep ?: s.title
                    val open = tap(Taps.open("makima://kaguya/tarefa/${s.taskId}"))
                    body(
                        text(R.layout.widget_text_fill, words, 16f, if (g.rows > 2) 4 else 2) { it.ink1 }.apply { if (!cfg.private) setOnClickPendingIntent(R.id.wg_text, open) },
                        *listOfNotNull(
                            // Com um primeiro passo escrito, a linha menor diz de que tarefa ele é.
                            if (cfg.private || g.rows <= 2) null else listOfNotNull(s.title.takeIf { s.firstStep != null }, s.list).joinToString(" · ").takeIf { it.isNotBlank() }?.let { d -> text(R.layout.widget_text, d, 12f) { it.ink3 } },
                            button(R.layout.widget_button_full, "Começar $MINUTES min", start(s.taskId, s.title, hidden), main = true),
                        ).toTypedArray(),
                    )
                }
            }
        }
    }
}

/** O título vai junto para o cronômetro já aparecer com ele, sem esperar o servidor. */
private fun start(task: Int, title: String, hidden: Boolean) =
    Taps.act(ActionKind.FOCUS_START, task, if (hidden) "" else title, JSONObject().put("minutes", MINUTES).put("title", if (hidden) "Foco" else title).put("private", hidden))

/** Uma cor a cada 10 minutos, a partir dos últimos. As mesmas de `focusDial.ts`. */
private val RAINBOW = listOf("#E24B4A", "#D85A30", "#EF9F27", "#639922", "#378ADD", "#7F77DD").map(Color::parseColor)
private const val DIAL_MIN = 60f

private fun Pen.focus(f: FocusNow, g: Grid, private: Boolean, now: Long): RemoteViews {
    val paused = f.pausedAt != null
    val at = f.pausedAt ?: now
    // Acabado o foco, conta a pausa; acabada a pausa, para.
    val pause = at >= f.endsAt && f.breakEndsAt != null && at < f.breakEndsAt
    val ends = if (pause) f.breakEndsAt!! else f.endsAt
    val left = maxOf(0, ends - at)
    val ended = left == 0L
    // Cronômetro: o fim é só o limite de 12 horas, e o que interessa é quanto já passou desde o começo.
    val since = f.endsAt - f.minutes * 60_000L
    val shown = if (f.countUp) maxOf(0, at - since) else left
    val end = clockLabel(ends).removePrefix("0")
    val phase = when { ended -> "Acabou"; paused -> "Pausado"; pause -> "Pausa"; f.countUp -> "Contando"; else -> "Foco" }

    /** O tempo em números, contado pelo próprio Android. */
    fun RemoteViews.count(label: String) = apply {
        val running = !paused && !ended
        show(R.id.wg_clock, running); show(R.id.wg_text, !running)
        // O relógio do Android conta a partir do tempo ligado do aparelho, não da hora do dia.
        setChronometer(R.id.wg_clock, SystemClock.elapsedRealtime() + if (f.countUp) -shown else left, null, running)
        setChronometerCountDown(R.id.wg_clock, !f.countUp)
        ink(R.id.wg_clock) { it.ink1 }
        setTextViewText(R.id.wg_text, if (shown < 3_600_000) "%d:%02d".format(shown / 60_000, shown / 1000 % 60) else "%d:%02d:%02d".format(shown / 3_600_000, shown / 60_000 % 60, shown / 1000 % 60)); ink(R.id.wg_text) { it.ink1 }
        setTextViewText(R.id.wg_label, label); ink(R.id.wg_label) { it.ink2 }
    }

    val narrow = g.cols <= 2
    val dial = piece(R.layout.widget_clock).apply {
        // No cronômetro o disco enche uma volta por hora.
        val minutes = shown / 60_000f % if (f.countUp) DIAL_MIN else Float.MAX_VALUE
        // Estreito, o disco tem um miolo para o tempo caber nele: número por cima da cor não dá para ler.
        if (narrow) count(phase) else for (part in listOf(R.id.wg_clock, R.id.wg_text, R.id.wg_label)) show(part, false)
        setImageViewBitmap(R.id.wg_ring_track, dial(DIAL_MIN, false, narrow)); tint(R.id.wg_ring_track) { soft(it) }
        val rainbow = !pause && FocusNotice.rainbow(ctx)
        setImageViewBitmap(R.id.wg_ring, dial(minutes, rainbow, narrow))
        // O Android reaproveita a imagem: sem limpar a tinta, o arco-íris sairia da cor de antes.
        if (rainbow) setInt(R.id.wg_ring, "setColorFilter", Color.TRANSPARENT) else tint(R.id.wg_ring) { if (pause) it.success else it.accent }
        setContentDescription(R.id.wg_row, when { ended -> "O foco acabou"; paused -> if (f.countUp) "Cronômetro pausado" else "Foco pausado"; f.countUp -> "Cronômetro contando"; else -> "$phase, termina às ${end.replace(":", " e ")}" })
        setOnClickPendingIntent(R.id.wg_row, tap(Taps.open("makima://foco")))
    }
    val finish = Taps.act(ActionKind.FOCUS_FINISH, f.id, data = JSONObject().put("task_id", f.taskId).put("title", if (private || f.private) "" else f.title))
    val stop = button(R.layout.widget_button, if (paused) "Retomar" else "Pausar", Taps.act(if (paused) ActionKind.FOCUS_RESUME else ActionKind.FOCUS_PAUSE, f.id))
    val conclude = button(R.layout.widget_button, "Concluir", finish, main = true, say = if (f.countUp) "Concluir a contagem" else "Encerrar o foco")
    // Na pausa já não há foco para parar.
    val onlyConclude = ended || (pause && !paused)
    // Estreito: só o relógio e um botão.
    if (narrow) {
        // No meio e com uma folga embaixo, para o disco não encostar no botão. Os 12 dp equilibram a margem direita do relógio.
        val middle = line(R.layout.widget_line, dial).apply { setInt(R.id.wg_line, "setGravity", Gravity.CENTER); setViewPadding(R.id.wg_line, px(12), 0, 0, px(6)) }
        return line(R.layout.widget_focus, line(R.layout.widget_column, middle, line(R.layout.widget_line, if (onlyConclude) conclude else stop)))
    }
    val words = text(R.layout.widget_text, if (private) "Foco" else f.title, 14f, if (g.rows > 2) 2 else 1) { it.ink1 }
    val time = piece(R.layout.widget_count).count(when { ended -> "Acabou às $end"; paused -> "Pausado"; pause -> "Pausa até $end"; f.countUp -> "desde ${clockLabel(since).removePrefix("0")}"; else -> "até $end" })
    return line(R.layout.widget_focus, dial, line(R.layout.widget_column, words, time, line(R.layout.widget_line, *listOfNotNull(if (onlyConclude) null else stop, conclude).toTypedArray())))
}

/**
 * O disco do tempo que falta: 60 minutos na volta inteira, zero no alto e os minutos no sentido horário (spec 111, a
 * mesma conta de `focusDial.ts`). `RemoteViews` não desenha arcos, então vai como imagem.
 *
 * @param rainbow `false` = em branco, e a cor do tema entra na hora de mostrar.
 * @param hole Abre um miolo para o tempo escrito.
 */
private fun dial(minutes: Float, rainbow: Boolean, hole: Boolean, px: Int = 240): Bitmap {
    val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(bmp)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    val box = RectF(0f, 0f, px.toFloat(), px.toFloat())
    val shown = minutes.coerceIn(0f, DIAL_MIN)
    fun slice(from: Float, to: Float) = canvas.drawArc(box, -90f + from * 6, (to - from) * 6, true, paint)
    if (rainbow) RAINBOW.forEachIndexed { i, tone ->
        val from = i * 10f
        if (shown > from) { paint.color = tone; slice(from, minOf(shown, from + 10)) }
    } else if (shown > 0) slice(0f, shown)
    if (hole) { paint.xfermode = PorterDuffXfermode(PorterDuff.Mode.CLEAR); canvas.drawCircle(px / 2f, px / 2f, px * 0.36f, paint) }
    return bmp
}
