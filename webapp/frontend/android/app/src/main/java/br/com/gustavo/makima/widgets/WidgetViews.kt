package br.com.gustavo.makima.widgets

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Paint
import android.os.Build
import android.os.Bundle
import android.util.TypedValue
import android.view.View
import android.widget.RemoteViews
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.core.widget.RemoteViewsCompat
import br.com.gustavo.makima.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

// Peças dos widgets desenhados direto com `RemoteViews` (D23): Tarefas, Agenda, Maomao, Agora e Continuar, em que cada
// toque precisa aparecer em menos de meio segundo. `RemoteViews` é o desenho que o app monta e entrega pronto para a
// tela inicial, que o mostra sem acordar o app. Medidas e textos: specs/098-widgets-agentes/contracts/ui.md.

/** O tamanho atual do widget, em colunas e linhas. O Android informa o espaço em dp nas opções de cada widget. */
fun gridOf(ctx: Context, widgetId: Int): Grid {
    val o = AppWidgetManager.getInstance(ctx).getAppWidgetOptions(widgetId)
    val upright = ctx.resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE
    // Com o celular em pé vale a menor largura e a maior altura; deitado, o contrário.
    val w = o.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH else AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH)
    val h = o.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT else AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT)
    // Alguns launchers só informam o tamanho no primeiro ajuste: até lá, o desenho médio serve.
    return if (w <= 0 || h <= 0) Grid(4, 3) else gridOf(DpSize(w.dp, h.dp))
}

/** O que todo widget de `RemoteViews` responde ao Android: desenhar, mudar de tamanho, entrar e sair da tela. */
abstract class ViewsReceiver : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, manager: AppWidgetManager, ids: IntArray) = later(ctx) { ids.forEach { WidgetUpdater.redrawOne(ctx, it) } }
    override fun onAppWidgetOptionsChanged(ctx: Context, manager: AppWidgetManager, id: Int, options: Bundle?) = later(ctx) { WidgetUpdater.redrawOne(ctx, id) }
    override fun onEnabled(ctx: Context) = WidgetUpdater.schedule(ctx)
    override fun onDeleted(ctx: Context, ids: IntArray) = ids.forEach { WidgetStore.deleteConfig(ctx, it) }

    /** `goAsync` avisa o Android que o trabalho continua depois deste método. É curto: só tela e disco, sem rede. */
    private fun later(ctx: Context, block: suspend () -> Unit) {
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch { try { block() } finally { pending?.finish() } }
    }
}

/**
 * Pinta uma peça com a cor de dia e a de noite.
 *
 * Do Android 12 em diante o próprio sistema troca de uma para a outra quando o tema muda. Antes disso vale a cor do
 * tema deste momento, e o próximo desenho acerta.
 *
 * @param method `setTextColor` para texto, `setColorFilter` para imagem.
 */
fun RemoteViews.paint(ctx: Context, viewId: Int, method: String, c: WColors, pick: (WidgetColors) -> Color) {
    val day = pick(c.light).toArgb()
    val night = pick(c.dark).toArgb()
    if (Build.VERSION.SDK_INT >= 31) setColorInt(viewId, method, day, night)
    else setInt(viewId, method, if ((ctx.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES) night else day)
}

/** Mistura [a] de [fg] sobre [bg]. O widget não tem transparência entre as peças: a cor já sai misturada. */
fun mix(fg: Color, bg: Color, a: Float) = Color(fg.red * a + bg.red * (1 - a), fg.green * a + bg.green * (1 - a), fg.blue * a + bg.blue * (1 - a))

/** O cinza bem claro de botões e faixas. */
fun soft(p: WidgetColors) = mix(p.ink1, p.card, 0.09f)

/** Um botão do cabeçalho. [say] é o que o leitor de tela diz. */
class Tool(val icon: Int, val say: String, val tap: Intent)

/** Quem desenha UM widget: guarda as escolhas e as cores dele, para as funções abaixo não repetirem tudo a cada peça. */
class Pen(val ctx: Context, val id: Int, val cfg: WidgetConfig, agent: String) {
    val c = WColors(agent, cfg)

    fun piece(layout: Int) = RemoteViews(ctx.packageName, layout)
    /** O toque de uma peça fora de lista. */
    fun tap(what: Intent): PendingIntent = Taps.pending(ctx, id, what)

    fun RemoteViews.ink(view: Int, pick: (WidgetColors) -> Color) = paint(ctx, view, "setTextColor", c, pick)
    fun RemoteViews.tint(view: Int, pick: (WidgetColors) -> Color) = paint(ctx, view, "setColorFilter", c, pick)
    fun RemoteViews.show(view: Int, on: Boolean) = setViewVisibility(view, if (on) View.VISIBLE else View.GONE)

    /** De dp, a medida do desenho, para os pontos da tela. */
    fun px(dp: Int) = (dp * ctx.resources.displayMetrics.density).toInt()

    /** Encosta o desenho de um ícone de 48 dp na margem esquerda, alinhado com o texto. O alvo do toque não muda. */
    fun RemoteViews.flush() = apply { setViewPadding(R.id.wg_tool, 0, 0, px(26), 0) }

    /** Texto que some quando está vazio. */
    fun RemoteViews.line(view: Int, text: String?, pick: (WidgetColors) -> Color) {
        show(view, !text.isNullOrBlank())
        setTextViewText(view, text.orEmpty())
        ink(view, pick)
    }

    /**
     * A moldura: cartão com a transparência escolhida, cabeçalho, miolo vazio e linha de baixo.
     *
     * @param title Nulo tira o cabeçalho, nos tamanhos em que ele roubaria o espaço do conteúdo.
     * @param home Endereço que o título abre.
     * @param first Um botão com texto antes dos ícones.
     * @param footed `false` tira a linha de baixo inteira.
     */
    fun frame(title: String?, home: String, foot: Foot?, footed: Boolean = true, big: Boolean = false, tools: List<Tool> = emptyList(), first: RemoteViews? = null): RemoteViews = piece(R.layout.widget_frame).apply {
        // A transparência vai na imagem do fundo, separada da cor: `setColorFilter` pinta por cima e ignoraria o alfa.
        tint(R.id.wg_card) { it.card }
        setInt(R.id.wg_card, "setImageAlpha", 255 * (100 - cfg.transparency) / 100)
        show(R.id.wg_head, title != null)
        setTextViewText(R.id.wg_title, title.orEmpty())
        setTextViewTextSize(R.id.wg_title, TypedValue.COMPLEX_UNIT_SP, if (big) 19f else 16f)
        ink(R.id.wg_title) { it.ink1 }
        setOnClickPendingIntent(R.id.wg_title, tap(Taps.open(home)))
        // O Android reaproveita o desenho anterior: sem limpar, cada atualização somaria botões iguais.
        removeAllViews(R.id.wg_buttons)
        if (first != null) addView(R.id.wg_buttons, first)
        for (t in tools) addView(R.id.wg_buttons, tool(t.icon, t.say, t.tap) { it.ink2 })
        removeAllViews(R.id.wg_body)
        // Sem cabeçalho ou sem linha de baixo, é o miolo que guarda a margem do cartão.
        setViewPadding(R.id.wg_body, px(14), if (title == null) px(6) else 0, px(14), if (footed) 0 else px(8))
        for (part in listOf(R.id.wg_list, R.id.wg_body, R.id.wg_shape)) show(part, false)
        show(R.id.wg_foot, footed)
        if (footed) footLine(foot)
    }

    /** A linha de baixo. O espaço dela existe sempre; só o texto e o botão mudam (FR-039). */
    private fun RemoteViews.footLine(foot: Foot?) {
        val (text, button, tap) = when (foot) {
            is Foot.Undo -> Triple(foot.text, "Desfazer", Taps.undo(foot.actionId))
            is Foot.Note -> Triple(foot.text, null, null)
            is Foot.Updated -> if (foot.old) Triple(foot.text, "Atualizar", Taps.refresh()) else Triple(foot.text, null, null)
            null -> Triple("", null, null)
        }
        setTextViewText(R.id.wg_foot_text, text)
        ink(R.id.wg_foot_text) { if (foot is Foot.Updated) it.ink3 else it.ink2 }
        line(R.id.wg_foot_button, button) { it.accentText }
        if (tap != null) setOnClickPendingIntent(R.id.wg_foot_button, tap(tap))
    }

    fun tool(icon: Int, say: String, what: Intent, pick: (WidgetColors) -> Color): RemoteViews = piece(R.layout.widget_tool).apply {
        setImageViewResource(R.id.wg_tool, icon)
        tint(R.id.wg_tool, pick)
        setContentDescription(R.id.wg_tool, say)
        setOnClickPendingIntent(R.id.wg_tool, tap(what))
    }

    /** @param main O botão principal, na cor do agente. Os outros são cinza claro. */
    fun button(layout: Int, text: String, what: Intent, main: Boolean = false, say: String? = null, size: Float = 14f): RemoteViews = piece(layout).apply {
        setTextViewText(R.id.wg_button_text, text)
        setTextViewTextSize(R.id.wg_button_text, TypedValue.COMPLEX_UNIT_SP, size)
        tint(R.id.wg_button_bg) { if (main) it.accent else soft(it) }
        ink(R.id.wg_button_text) { if (main) it.onAccent else it.ink1 }
        if (say != null) setContentDescription(R.id.wg_button_text, say)
        setOnClickPendingIntent(R.id.wg_button, tap(what))
    }

    fun text(layout: Int, text: String, size: Float = 14f, lines: Int = 1, pick: (WidgetColors) -> Color): RemoteViews = piece(layout).apply {
        setTextViewText(R.id.wg_text, text)
        setTextViewTextSize(R.id.wg_text, TypedValue.COMPLEX_UNIT_SP, size)
        setInt(R.id.wg_text, "setMaxLines", lines)
        ink(R.id.wg_text, pick)
    }

    /** Peças lado a lado. */
    fun line(layout: Int, vararg parts: RemoteViews): RemoteViews = piece(layout).apply { parts.forEach { addView(R.id.wg_line, it) } }

    /** Peças uma embaixo da outra, no lugar da lista. */
    fun RemoteViews.body(vararg parts: RemoteViews) {
        show(R.id.wg_body, true)
        parts.forEach { addView(R.id.wg_body, it) }
    }

    /** Uma frase no lugar do conteúdo, com um botão se houver o que fazer. */
    fun RemoteViews.message(text: String, button: String? = null, what: Intent? = null) =
        body(*listOfNotNull(text(R.layout.widget_text_fill, text, lines = 4) { it.ink2 }, if (button != null && what != null) button(R.layout.widget_button_full, button, what, main = true) else null).toTypedArray())

    /** Os estados sem dado: entrar, sem internet na primeira vez, carregando. Devolve `true` quando já desenhou tudo. */
    fun RemoteViews.state(load: Load<*>): Boolean {
        if (load !is Load.Data) show(R.id.wg_foot, false)
        when (load) {
            Load.NeedsLogin -> message("Entre na Makima para ver", "Abrir", Taps.open("makima://makima"))
            Load.Unavailable -> message("Os dados aparecem quando a internet voltar.")
            Load.Loading -> { show(R.id.wg_shape, true); for (bar in listOf(R.id.wg_bar1, R.id.wg_bar2, R.id.wg_bar3)) tint(bar) { soft(it) } }
            is Load.Data<*> -> return false
        }
        return true
    }

    /**
     * Põe as linhas na lista. Cada linha tem um número fixo, para ela não pular nem perder a posição ao atualizar (FR-004).
     *
     * O Android REAPROVEITA as linhas: a mesma recebe outro conteúdo ao rolar e ao atualizar. Por isso uma linha só troca
     * textos, cores e margens. `addView` numa linha somaria a peça nova às antigas.
     *
     * @param types Quantos desenhos diferentes a lista usa.
     */
    fun RemoteViews.list(rows: List<Pair<Long, RemoteViews>>, types: Int) {
        show(R.id.wg_list, true)
        val items = RemoteViewsCompat.RemoteCollectionItems.Builder().setHasStableIds(true).setViewTypeCount(types)
        rows.forEach { (rowId, v) -> items.addItem(rowId, v) }
        RemoteViewsCompat.setRemoteAdapter(ctx, this, this@Pen.id, R.id.wg_list, items.build())
        setPendingIntentTemplate(R.id.wg_list, Taps.template(ctx, this@Pen.id))
    }

    /** Riscado e apagado: concluída, mas ainda no lugar enquanto dá para desfazer (FR-038). */
    fun RemoteViews.strike(view: Int, on: Boolean) = setInt(view, "setPaintFlags", Paint.ANTI_ALIAS_FLAG or if (on) Paint.STRIKE_THRU_TEXT_FLAG else 0)

    /**
     * A caixinha de uma tarefa e o que ela faz. Pagar também lança a despesa, então a caixinha de um pagamento abre a
     * tarefa no app, onde o valor é conferido.
     */
    fun checkTap(id: Int, title: String, done: Boolean, payment: Boolean = false): Intent = when {
        done -> Taps.undoRow(ActionKind.TASK, id)
        payment -> Taps.open("makima://kaguya/tarefa/$id")
        else -> Taps.act(ActionKind.TASK, id, title)
    }
}

/** Número fixo de uma linha que não é tarefa (um dia, um grupo). Negativo, para nunca bater com o de uma tarefa. */
fun rowId(key: String): Long = -1L - (key.hashCode().toLong() and 0xFFFFFFFFL)

/** Os dados e a linha de baixo de um widget, lidos agora do aparelho. */
fun <T> read(ctx: Context, key: String?, kinds: Set<String>, parse: (org.json.JSONObject) -> T): Pair<Load<T>, Foot?> {
    val load = loadSource(ctx, key, parse)
    return load to (load as? Load.Data)?.let { footOf(WidgetStore.actions(ctx).all, kinds, it.fetchedAt, it.stale, System.currentTimeMillis()) }
}
