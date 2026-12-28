package br.com.gustavo.makima.widgets

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.os.SystemClock
import android.view.Gravity
import android.widget.RemoteViews
import br.com.gustavo.makima.R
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
                    // O anel avança aos poucos, e no fim o cartão muda sozinho.
                    if (f.pausedAt == null && f.endsAt > now) WidgetUpdater.redrawLater(ctx, "focus", minOf(60_000L, f.endsAt - now) + 300)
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

private fun Pen.focus(f: FocusNow, g: Grid, private: Boolean, now: Long): RemoteViews {
    val paused = f.pausedAt != null
    val left = maxOf(0, f.endsAt - (f.pausedAt ?: now))
    val ended = left == 0L
    val end = clockLabel(f.endsAt).removePrefix("0")
    val clock = piece(R.layout.widget_clock).apply {
        val running = !paused && !ended
        show(R.id.wg_clock, running); show(R.id.wg_text, !running)
        // O relógio do Android conta a partir do tempo ligado do aparelho, não da hora do dia.
        setChronometer(R.id.wg_clock, SystemClock.elapsedRealtime() + left, null, running)
        setChronometerCountDown(R.id.wg_clock, true)
        ink(R.id.wg_clock) { it.ink1 }
        setTextViewText(R.id.wg_text, "%d:%02d".format(left / 60_000, left / 1000 % 60)); ink(R.id.wg_text) { it.ink1 }
        setImageViewBitmap(R.id.wg_ring_track, ring(1f)); tint(R.id.wg_ring_track) { soft(it) }
        val whole = maxOf(1L, f.minutes * 60_000L)
        setImageViewBitmap(R.id.wg_ring, ring(1f - left.toFloat() / whole)); tint(R.id.wg_ring) { it.accent }
        setContentDescription(R.id.wg_row, when { ended -> "Foco terminou"; paused -> "Foco pausado"; else -> "Foco, termina às ${end.replace(":", " e ")}" })
        setOnClickPendingIntent(R.id.wg_row, tap(Taps.open("makima://kaguya/foco")))
    }
    val finish = Taps.act(ActionKind.FOCUS_FINISH, f.id, data = JSONObject().put("task_id", f.taskId).put("title", if (private || f.private) "" else f.title))
    val pause = button(R.layout.widget_button, if (paused) "Retomar" else "Pausar", Taps.act(if (paused) ActionKind.FOCUS_RESUME else ActionKind.FOCUS_PAUSE, f.id))
    val conclude = button(R.layout.widget_button, "Concluir", finish, main = true, say = "Encerrar o foco")
    // Estreito: só o relógio e um botão.
    if (g.cols <= 2) {
        // No meio e com uma folga embaixo, para o anel não encostar no botão. Os 12 dp equilibram a margem direita do relógio.
        val middle = line(R.layout.widget_line, clock).apply { setInt(R.id.wg_line, "setGravity", Gravity.CENTER); setViewPadding(R.id.wg_line, px(12), 0, 0, px(6)) }
        return line(R.layout.widget_focus, line(R.layout.widget_column, middle, line(R.layout.widget_line, if (ended) conclude else pause)))
    }
    val words = text(R.layout.widget_text, if (private) "Foco" else f.title, 14f, if (g.rows > 2) 2 else 1) { it.ink1 }
    val when_ = text(R.layout.widget_text, when { ended -> "Terminou às $end"; paused -> "Pausado"; else -> "Termina às $end" }, 12f) { it.ink3 }.apply { setViewPadding(R.id.wg_text, 0, 0, 0, 12) }
    return line(R.layout.widget_focus, clock, line(R.layout.widget_column, words, when_, line(R.layout.widget_line, *listOfNotNull(if (ended) null else pause, conclude).toTypedArray())))
}

/** O anel do tempo, em branco: a cor do tema entra na hora de mostrar. `RemoteViews` não desenha arcos. */
private fun ring(fraction: Float, px: Int = 184): Bitmap {
    val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
    val stroke = px * 0.07f
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = stroke; strokeCap = Paint.Cap.ROUND; color = Color.WHITE }
    val box = RectF(stroke / 2, stroke / 2, px - stroke / 2, px - stroke / 2)
    if (fraction > 0f) Canvas(bmp).drawArc(box, -90f, 360f * fraction.coerceAtMost(1f), false, paint)
    return bmp
}
