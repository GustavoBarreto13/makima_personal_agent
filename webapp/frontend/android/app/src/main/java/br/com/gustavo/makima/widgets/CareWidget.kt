package br.com.gustavo.makima.widgets

import android.content.Context
import android.widget.RemoteViews
import br.com.gustavo.makima.R
import org.json.JSONObject

// Widget da Maomao (spec 098, US3): refeições e água. Sem comida, sintoma, meta nem cobrança à mostra (FR-034, FR-035).

class CareReceiver : ViewsReceiver()

private val ICONS = mapOf("cafe_manha" to R.drawable.wg_ic_breakfast, "almoco" to R.drawable.wg_ic_dining, "cafe_tarde" to R.drawable.wg_ic_snack, "janta" to R.drawable.wg_ic_dinner)
/** O nome guardado no servidor e o que a pessoa lê. */
private val HOW_MUCH = listOf("tudo" to "Tudo", "metade" to "Boa parte", "poucas_garfadas" to "Umas garfadas")
private const val HOME = "makima://maomao"

fun drawCare(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val small = g.cols <= 2
    return Pen(ctx, id, cfg, "maomao").run {
        // Privado não lê nem busca nada: só um botão neutro, que abre o app (e o desbloqueio, se houver).
        if (cfg.private) return@run frame(null, HOME, null, footed = false).apply {
            body(text(R.layout.widget_text_fill, "") { it.ink1 }, line(R.layout.widget_line, tool(R.drawable.wg_ic_lock, "Protegido", Taps.open("makima://maomao/registrar")) { it.ink2 }, button(R.layout.widget_button, "Registrar", Taps.open("makima://maomao/registrar"))), text(R.layout.widget_text_fill, "") { it.ink1 })
        }
        val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_CARE, cfg), ActionKind.CARE, ::parseCare)
        val tools = if (small || g.rows < 3 || load !is Load.Data) emptyList() else listOf(Tool(R.drawable.wg_ic_camera, "Registrar com foto", Taps.open("makima://maomao/registrar")), Tool(R.drawable.wg_ic_more, "Opções", Taps.adjust()))
        val title = when { load == Load.NeedsLogin -> "Maomao"; load !is Load.Data || (g.rows >= 3 && !small) -> "Refeições"; else -> null }
        frame(title, HOME, null, footed = false, tools = tools).apply {
            if (state(load)) return@apply
            val p = (load as Load.Data).value
            if (small) return@apply smallCare(this, p, cfg.ui.ask, foot)
            val parts = mutableListOf(line(R.layout.widget_line, *MEAL_NAMES.keys.map { meal(it, p, cfg.ui.ask) }.toTypedArray()))
            if (g.rows >= 2) { parts += piece(R.layout.widget_space); parts += second(p, cfg.ui.ask, foot) }
            if (g.rows >= 3) {
                parts += piece(R.layout.widget_space)
                parts += line(R.layout.widget_line, button(R.layout.widget_button, "Pequena dose", eat(WidgetAction.DOSE, p)), button(R.layout.widget_button, "Como estou", Taps.open(HOME)))
            }
            body(*parts.toTypedArray())
        }
    }
}

/** Anotar uma refeição. `was` é como ela estava, para o Desfazer mostrar a volta na hora. */
private fun eat(block: String, p: CarePayload, portion: String? = null) =
    Taps.act(ActionKind.MEAL, 0, data = JSONObject().put("block", block).put("was", p.blocks[block] ?: "open").apply { if (portion != null) put("portion", portion) })

private fun mealTap(block: String, p: CarePayload, ask: String?) = when (p.blocks[block]) {
    "planned" -> eat(block, p) // já se sabe o que é: um toque confirma
    "noted" -> Taps.open(HOME)
    else -> Taps.look("ask", if (ask == block) "" else block) // tocar de novo na mesma cancela
}

private fun Pen.meal(block: String, p: CarePayload, ask: String?): RemoteViews = piece(R.layout.widget_meal).apply {
    val state = p.blocks[block]
    val noted = state == "noted"
    val name = MEAL_NAMES.getValue(block)
    tint(R.id.wg_button_bg) { if (noted) mix(it.accent, it.card, 0.24f) else soft(it) }
    setImageViewResource(R.id.wg_tool, if (noted) R.drawable.wg_ic_check else ICONS.getValue(block))
    tint(R.id.wg_tool) { if (noted) it.accentText else it.ink1 }
    setTextViewText(R.id.wg_text, name)
    ink(R.id.wg_text) { if (noted) it.accentText else it.ink1 }
    show(R.id.wg_day_dot, state == "planned"); tint(R.id.wg_day_dot) { it.ink3 }
    show(R.id.wg_outline, ask == block); tint(R.id.wg_outline) { it.accent }
    setContentDescription(R.id.wg_row, "$name, " + when (state) { "noted" -> "anotado"; "planned" -> "planejado. Toque para confirmar"; else -> "sem anotação. Toque para anotar" })
    setOnClickPendingIntent(R.id.wg_row, tap(mealTap(block, p, ask)))
}

private fun Pen.question(block: String, p: CarePayload, layout: Int) =
    HOW_MUCH.map { (portion, label) -> button(layout, label, eat(block, p, portion), main = true, say = "${MEAL_NAMES[block]}: $label", size = 13f) }

/** A segunda linha: a pergunta, o Desfazer ou a água. Dividem o mesmo lugar, com a mesma altura. */
private fun Pen.second(p: CarePayload, ask: String?, foot: Foot?): RemoteViews = when {
    ask != null -> line(R.layout.widget_water, *question(ask, p, R.layout.widget_button).toTypedArray())
    foot is Foot.Undo -> line(R.layout.widget_water, text(R.layout.widget_text_side, foot.text) { it.ink1 }, button(R.layout.widget_button_wrap, "Desfazer", Taps.undo(foot.actionId)))
    else -> {
        val total = if (p.waterMl > 0) "${litersLabel(p.waterMl)} hoje" else "Nada anotado hoje"
        val said = when { foot is Foot.Note -> foot.text; foot is Foot.Updated && foot.old -> "$total · ${foot.text.lowercase()}"; else -> total }
        val words = piece(R.layout.widget_two_lines).apply {
            setTextViewText(R.id.wg_row_title, "Água"); ink(R.id.wg_row_title) { it.ink1 }
            line(R.id.wg_row_detail, said) { it.ink3 }
            setOnClickPendingIntent(R.id.wg_row, tap(if (foot is Foot.Updated && foot.old) Taps.refresh() else Taps.open(HOME)))
        }
        line(R.layout.widget_water, words, *listOfNotNull(p.bottle?.let { button(R.layout.widget_button_wrap, "½", drink(it, 0.5), say = "Anotar meia garrafa") }, bottle(p, R.layout.widget_button_wrap)).toTypedArray())
    }
}

private fun drink(bottle: Pair<Int, Int>, quantity: Double) =
    Taps.act(ActionKind.WATER, bottle.first, data = JSONObject().put("quantity", quantity).put("ml", (bottle.second * quantity).toInt()))

/** Sem garrafa cadastrada não dá para saber o volume: o botão abre o app. */
private fun Pen.bottle(p: CarePayload, layout: Int) = button(layout, "+ garrafa", p.bottle?.let { drink(it, 1.0) } ?: Taps.open(HOME), say = "Anotar uma garrafa")

/** O menor tamanho: a refeição do horário; já anotada, a água. A pergunta vira três botões, um embaixo do outro. */
private fun Pen.smallCare(v: RemoteViews, p: CarePayload, ask: String?, foot: Foot?) = v.run {
    if (ask != null) return@run body(*question(ask, p, R.layout.widget_button_full).toTypedArray())
    val block = mealOfTheHour(clockLabel(System.currentTimeMillis()))
    val noted = p.blocks[block] == "noted"
    val name = MEAL_NAMES.getValue(block)
    val act = when {
        foot is Foot.Undo -> button(R.layout.widget_button_full, "Desfazer", Taps.undo(foot.actionId))
        noted -> bottle(p, R.layout.widget_button_full)
        else -> button(R.layout.widget_button_full, "Anotar", mealTap(block, p, null), main = true, say = "Anotar $name")
    }
    body(
        tool(if (noted) R.drawable.wg_ic_check else ICONS.getValue(block), name, Taps.open(HOME)) { if (noted) it.accentText else it.ink1 }.flush(),
        text(R.layout.widget_text_fill, (foot as? Foot.Undo)?.text ?: (foot as? Foot.Note)?.text ?: name, 16f, 2) { it.ink1 },
        act,
    )
}
