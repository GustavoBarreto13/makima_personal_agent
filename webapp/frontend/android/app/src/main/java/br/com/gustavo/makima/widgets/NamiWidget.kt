package br.com.gustavo.makima.widgets

import android.content.Context
import android.util.TypedValue
import android.widget.RemoteViews
import br.com.gustavo.makima.R
import org.json.JSONObject

// Widget da Nami: o "livre" da semana e o botão de lançar. O número e o rótulo chegam prontos do servidor, os mesmos do
// Início dela: aqui nada é calculado.

/** O nome da classe não muda nunca: é por ele que o Android acha os widgets que já estão na tela de quem atualizou. */
class NamiReceiver : ViewsReceiver() {
    /** Tirou o último widget da Nami: o valor guardado para ele sai do aparelho. */
    override fun onDisabled(ctx: Context) = WidgetStore.pruneCache(ctx, WidgetStore.cacheKeys(ctx).filterNot { it.startsWith("nami") }.toSet())
}

/**
 * Widget novo nasce com o valor escondido. Quem já mostrava o valor antes desta versão continua mostrando (FR-025): esse
 * é o caso de um widget sem ajuste nenhum, mas com o valor já guardado no aparelho.
 */
private fun firstTime(ctx: Context, id: Int) {
    if (WidgetStore.rawConfig(ctx, id).length() > 0) return
    WidgetStore.saveConfig(ctx, id, JSONObject().put("private", WidgetStore.cached(ctx, SourceKey.KIND_NAMI) == null))
}

fun drawNami(ctx: Context, id: Int, g: Grid): RemoteViews {
    firstTime(ctx, id)
    val cfg = WidgetStore.config(ctx, id)
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_NAMI, cfg), emptySet(), ::parseNami)
    return Pen(ctx, id, cfg, "nami").run {
        val hidden = cfg.private && !cfg.reveal
        // A janela de escrever funciona sem internet: guarda aqui e envia depois.
        fun add(layout: Int, short: Boolean) = button(layout, if (short) "+" else "Registrar gasto", Taps.write("gasto"), main = true, say = "Registrar gasto")
        frame(null, "makima://nami", foot, footed = g.rows > 1 && (foot as? Foot.Updated)?.old == true).apply {
            if (load !is Load.Data) {
                // Carregando, as faixas cinza ocupariam o lugar do botão, que já funciona: uma palavra basta.
                if (load is Load.Loading) { show(R.id.wg_foot, false); body(text(R.layout.widget_text_fill, "Carregando") { it.ink2 }) } else state(load)
                if (canAddExpense(load)) { show(R.id.wg_body, true); addView(R.id.wg_body, add(R.layout.widget_button_full, false)) }
                return@apply
            }
            val p = discreetNami(load.value, hidden)
            val home = tap(Taps.open("makima://nami"))
            // Só existe olho quando o valor é escondido por escolha. Mostrar vale apenas neste widget.
            val eye = if (cfg.private) tool(if (hidden) R.drawable.wg_ic_eye else R.drawable.wg_ic_eye_off, if (hidden) "Mostrar o valor" else "Esconder o valor", Taps.option("reveal", "$hidden")) { it.ink2 } else null
            val words = piece(R.layout.widget_two_lines).apply {
                setTextViewText(R.id.wg_row_title, p.value ?: if (hidden) HIDDEN_VALUE else "…"); setTextViewTextSize(R.id.wg_row_title, TypedValue.COMPLEX_UNIT_SP, if (g.rows > 1 && g.cols > 2) 24f else 18f); ink(R.id.wg_row_title) { it.ink1 }
                line(R.id.wg_row_detail, p.label ?: inboxLabel(p.inbox) ?: "Livre") { it.ink3 }
                setContentDescription(R.id.wg_row, if (hidden) "Valor escondido" else "${p.value}, ${p.label.orEmpty()}")
                setOnClickPendingIntent(R.id.wg_row, home)
            }
            val top = listOfNotNull(words, eye)
            if (g.rows <= 1) body(line(R.layout.widget_line_fill, *(if (g.cols < 3) listOf(words) else top).toTypedArray(), add(R.layout.widget_button_wrap, g.cols < 4)))
            else body(line(R.layout.widget_line_fill, *top.toTypedArray()), add(R.layout.widget_button_full, false))
        }
    }
}
