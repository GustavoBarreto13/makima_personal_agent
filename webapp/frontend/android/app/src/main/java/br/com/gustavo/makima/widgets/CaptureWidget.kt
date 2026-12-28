package br.com.gustavo.makima.widgets

import android.content.Context
import android.widget.RemoteViews
import br.com.gustavo.makima.R

// Widget Captura rápida (spec 098, US1): até quatro botões. Os quatro primeiros tipos abrem a janela de escrever por cima
// da tela inicial (CaptureActivity.kt); os outros abrem o registro que já existe no app.

class CaptureReceiver : ViewsReceiver()

/**
 * Um tipo de registro.
 *
 * @param kind O nome no servidor; nulo = a Makima descobre o que é pelo texto.
 * @param link Endereço do app, nos que não são escritos aqui mesmo.
 */
class CaptureKind(val id: String, val label: String, val icon: Int, val kind: String? = null, val title: String = "", val hint: String = "", val done: String = "Guardado", val link: String? = null)

val CAPTURE_KINDS = listOf(
    CaptureKind("texto", "Texto", R.drawable.wg_ic_text, null, "Registrar", "Escreva o que veio à cabeça"),
    CaptureKind("tarefa", "Tarefa", R.drawable.wg_ic_task, "task", "Nova tarefa", "Comprar café amanhã 10h", "Tarefa criada"),
    CaptureKind("gasto", "Gasto", R.drawable.wg_ic_expense, "expense", "Novo gasto", "Mercado 45", "Gasto salvo"),
    CaptureKind("nota", "Nota", R.drawable.wg_ic_note, "note", "Nova nota", "Uma ideia para guardar", "Nota criada"),
    CaptureKind("receita", "Receita", R.drawable.wg_ic_income, "income", "Nova receita", "Freela 300", "Receita salva"),
    CaptureKind("foco", "Foco", R.drawable.wg_ic_focus, link = "makima://kaguya/foco/iniciar"),
    CaptureKind("diario", "Diário", R.drawable.wg_ic_text, link = "makima://violet/registrar"),
    CaptureKind("refeicao", "Refeição", R.drawable.wg_ic_dining, link = "makima://maomao/registrar"),
    CaptureKind("leitura", "Leitura", R.drawable.wg_ic_book, link = "makima://frieren/registrar"),
    CaptureKind("filme", "Filme", R.drawable.wg_ic_movie, link = "makima://akane/registrar"),
    CaptureKind("serie", "Série", R.drawable.wg_ic_series, link = "makima://mai/registrar"),
    CaptureKind("anime", "Anime", R.drawable.wg_ic_anime, link = "makima://marin/registrar"),
    CaptureKind("jogo", "Jogo", R.drawable.wg_ic_game, link = "makima://futaba/sessao"),
    CaptureKind("pessoa", "Pessoa", R.drawable.wg_ic_person, link = "makima://komi/registrar"),
    CaptureKind("viagem", "Viagem", R.drawable.wg_ic_trip, link = "makima://yato/registrar"),
)

fun captureKind(id: String): CaptureKind = CAPTURE_KINDS.firstOrNull { it.id == id } ?: CAPTURE_KINDS[0]

fun drawCapture(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val narrow = g.cols <= 2
    val foot = footOf(WidgetStore.actions(ctx).all, setOf(ActionKind.CAPTURE), 0, false, System.currentTimeMillis())
    return Pen(ctx, id, cfg, "makima").run {
        frame(null, "makima://makima", null, footed = false).apply {
            // Dentro da janela de escrever dá para guardar sem conta? Não: sem sessão o registro não teria dono.
            if (WidgetStore.needsLogin(ctx)) {
                body(line(R.layout.widget_line_fill, text(R.layout.widget_text_side, "Entre na Makima para ver", 13f, 2) { it.ink2 }, button(R.layout.widget_button_wrap, "Abrir", Taps.open("makima://makima"), main = true)))
                return@apply
            }
            val kinds = cfg.buttons.map(::captureKind).take(if (narrow) 2 else 4)
            val buttons = kinds.map { k -> capture(k.icon, k.label.takeIf { !narrow }, "Registrar ${k.label.lowercase()}", k.link?.let(Taps::open) ?: Taps.write(k.id)) { it.accentText } }
            // No menor tamanho não cabe um terceiro alvo de 48 dp: o Desfazer toma o lugar do segundo botão por 60 segundos.
            val undo = (foot as? Foot.Undo)?.let { capture(R.drawable.wg_ic_undo, if (narrow) null else "Desfazer", "${it.text}. Desfazer", Taps.undo(it.actionId)) { p -> p.accentText } }
            body(line(R.layout.widget_line_fill, *((if (narrow && undo != null) buttons.take(1) else buttons) + listOfNotNull(undo)).toTypedArray()))
        }
    }
}

/** Ícone com o nome embaixo; sem nome quando falta largura. */
private fun Pen.capture(icon: Int, label: String?, say: String, what: android.content.Intent, pick: (WidgetColors) -> androidx.compose.ui.graphics.Color): RemoteViews = piece(R.layout.widget_capture_button).apply {
    setImageViewResource(R.id.wg_tool, icon)
    tint(R.id.wg_tool, pick)
    line(R.id.wg_text, label) { it.ink1 }
    setContentDescription(R.id.wg_row, say)
    setOnClickPendingIntent(R.id.wg_row, tap(what))
}
