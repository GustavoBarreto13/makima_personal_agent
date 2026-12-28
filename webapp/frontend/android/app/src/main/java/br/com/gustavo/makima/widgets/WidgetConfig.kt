package br.com.gustavo.makima.widgets

import org.json.JSONArray
import org.json.JSONObject

/**
 * As escolhas de UM widget da tela inicial (spec 098, FR-024). Cada widget guarda as suas, sem mexer nas dos outros.
 *
 * Quem já tinha um widget antes desta versão tem uma configuração com menos campos. Ela é lida com os padrões abaixo e
 * NUNCA é regravada sozinha (FR-025): só muda quando a pessoa abre o ajuste e salva.
 */
data class WidgetConfig(
    /** `auto` segue o celular; `light` e `dark` prendem o widget num tema. */
    val theme: String = "auto",
    /** Quanto do fundo some, em % (0 a 60). Texto e botões ficam sempre cheios. */
    val transparency: Int = 0,
    /** Esconde títulos, nomes e valores. Antes se chamava `discreet`. */
    val private: Boolean = false,
    /** `manual`, `priority` ou `time`. Nulo = a ordem que o servidor já mandava. */
    val sort: String? = null,
    /** O que a lista de Tarefas mostra: visão, lista, filtro salvo ou etiqueta. */
    val source: String = "view:myday",
    val groupByDay: Boolean = false,
    /** Tarefas: `day` (Meu dia) ou `list` ([source] ou [filters]). Agenda: `month` ou, nos outros casos, a lista. */
    val view: String = "day",
    /** Filtros de Tarefas, com os nomes do servidor: `when`, `list_id`, `tag`, `saved`, `priority`, `space`. */
    val filters: Map<String, String> = emptyMap(),
    /** O nome do que está filtrado, para o alto do widget ("Hoje · Casa"). */
    val title: String? = null,
    /** Os botões da Captura rápida, na ordem (até 4). */
    val buttons: List<String> = CAPTURE_BUTTONS,
    /** Obra fixada no widget Continuar. */
    val target: String? = null,
    /** Grupos abertos em Tarefas. Nulo = só o primeiro. */
    val open: Set<String>? = null,
    /** Agenda: quantos dias e quais calendários (vazio = os que o Calendário da Kaguya mostra). */
    val days: Int = SourceKey.DEFAULT_AGENDA_DAYS,
    val sources: String = "",
    /** Widget de um hábito só. */
    val habitId: Int = -1,
    /** Nami: `true` quando a pessoa escolheu ver o valor da Nami neste widget (ele nasce oculto). */
    val reveal: Boolean = false,
    /** O que a pessoa está olhando agora. Não é uma escolha: não vai para o ajuste nem dura até amanhã. */
    val ui: WidgetUi = WidgetUi(),
) {
    /**
     * O modo de uso do app por cima deste ajuste (spec 101), só se a pessoa ligou este widget ao modo. Nada é regravado:
     * quando o modo sai, ou o dia dele passa, o widget volta sozinho ao que era.
     */
    fun under(mode: JSONObject, widgetId: Int, today: String): WidgetConfig {
        val ids = mode.optJSONArray("widgets") ?: return this
        if ((0 until ids.length()).none { ids.optInt(it, -1) == widgetId }) return this
        if (mode.optStringOrNull("day").let { it != null && it != today }) return this
        val project = mode.optJSONObject("project")
        return copy(
            buttons = strings(mode.optJSONArray("buttons"))?.take(4)?.ifEmpty { null } ?: buttons,
            view = if (project != null) "list" else view,
            filters = if (project != null) mapOf("list_id" to project.optString("id")) else filters,
            title = if (project != null) project.optString("name") else title,
        )
    }

    companion object {
        val CAPTURE_BUTTONS = listOf("texto", "tarefa", "gasto", "nota")
        const val MAX_TRANSPARENCY = 60
        val FILTERS = listOf("when", "list_id", "tag", "saved", "priority", "space")

        /** Lê uma configuração de qualquer versão. Campo ausente ou estranho recebe o padrão, sem derrubar o widget. */
        fun from(o: JSONObject): WidgetConfig {
            val d = WidgetConfig()
            return WidgetConfig(
                theme = o.optString("theme").takeIf { it == "light" || it == "dark" } ?: d.theme,
                transparency = o.optInt("transparency", 0).coerceIn(0, MAX_TRANSPARENCY),
                private = if (o.has("private")) o.optBoolean("private") else o.optBoolean("discreet"),
                sort = o.optString("sort").takeIf { it in setOf("manual", "priority", "time") },
                source = o.optString("source").ifBlank { d.source },
                groupByDay = o.optBoolean("groupByDay"),
                // Quem já tinha escolhido uma lista antes desta versão continua vendo a lista (FR-025).
                view = o.optString("view").takeIf { it in setOf("day", "list", "month") } ?: if (o.has("source")) "list" else d.view,
                filters = o.optJSONObject("filters")?.let { f -> FILTERS.mapNotNull { k -> f.optStringOrNull(k)?.let { k to it } }.toMap() } ?: emptyMap(),
                title = o.optStringOrNull("title"),
                buttons = strings(o.optJSONArray("buttons"))?.take(4)?.ifEmpty { null } ?: d.buttons,
                target = o.optStringOrNull("target"),
                open = strings(o.optJSONArray("open"))?.toSet(),
                days = o.optInt("days", d.days),
                sources = o.optString("sources"),
                habitId = o.optInt("habitId", -1),
                reveal = o.optBoolean("reveal"),
            )
        }

        private fun strings(a: JSONArray?): List<String>? = a?.let { (0 until it.length()).map(it::optString).filter(String::isNotBlank) }
    }
}

/**
 * O que está aberto no widget neste momento: o mês folheado, a pergunta da refeição, a sugestão da vez.
 * Fica guardado à parte, porque o Android pode fechar o app entre um toque e outro.
 */
data class WidgetUi(
    /** Mês à mostra na Agenda, `AAAA-MM`. Vale só no dia em que foi folheado. */
    val month: String? = null,
    /** Refeição com a pergunta aberta. */
    val ask: String? = null,
    /** Quantas vezes "Trocar" foi tocado hoje. */
    val swap: Int = 0,
) {
    companion object {
        /** Sem resposta neste tempo, a pergunta da refeição se fecha e nada é gravado. */
        const val ASK_MS = 30_000L

        fun from(o: JSONObject, now: Long): WidgetUi {
            val today = o.optString("day") == dayKey(0, now)
            return WidgetUi(
                month = if (today) o.optStringOrNull("month") else null,
                ask = o.optStringOrNull("ask")?.takeIf { now - o.optLong("askedAt") < ASK_MS },
                swap = if (today) o.optInt("swap") else 0,
            )
        }
    }
}
