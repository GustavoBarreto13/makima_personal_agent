package br.com.gustavo.makima.widgets

import android.content.Context
import android.content.SharedPreferences
import br.com.gustavo.makima.BuildConfig
import org.json.JSONObject

/**
 * Tudo que os widgets guardam no aparelho (SharedPreferences privado do app):
 *  - o token dos widgets e o endereço do servidor (entregues pelo app via [WidgetBridgePlugin]);
 *  - a configuração de CADA widget (por `appWidgetId`): fonte, período, hábito, modo discreto…;
 *  - o último dado recebido de cada fonte, para desenhar na hora e mostrar "atualizado às" quando offline;
 *  - as ações feitas nos widgets: as que esperam envio e as que ainda dá para desfazer (ver [ActionLog]).
 *
 * O token só vale em `/api/widgets/…` (ver `webapp/backend/widget_auth.py`): vazar um arquivo de preferências
 * não abre o resto da API. Não vai para o backup do Android (`allowBackup` e `data_extraction_rules`).
 */
object WidgetStore {
    private const val FILE = "makima_widgets"

    private fun prefs(ctx: Context): SharedPreferences = ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    // ── Autenticação ──────────────────────────────────────────────────────────────────────────────────

    @JvmStatic
    fun setAuth(ctx: Context, token: String, apiBase: String?) {
        prefs(ctx).edit()
            .putString("token", token)
            .apply { if (!apiBase.isNullOrBlank()) putString("api_base", apiBase.trimEnd('/')) }
            .putBoolean("needs_login", false)
            .apply()
    }

    @JvmStatic
    @Synchronized // junto com [changeActions]: um envio que termina agora não pode trazer de volta o que o logout apagou
    fun clearAuth(ctx: Context) {
        // Sair da conta apaga também o que os widgets guardaram (tarefas, agenda, dinheiro). A configuração de cada um fica.
        val p = prefs(ctx)
        val e = p.edit().putBoolean("needs_login", true)
        logoutKeys(p.all.keys).forEach(e::remove)
        e.commit()
        Covers.clear(ctx)
    }

    fun token(ctx: Context): String? = prefs(ctx).getString("token", null)
    fun apiBase(ctx: Context): String = (prefs(ctx).getString("api_base", null) ?: BuildConfig.API_BASE_URL).trimEnd('/')

    /** O servidor recusou o token (aparelho desconectado ou token vencido): o widget mostra "Abra o app". */
    fun needsLogin(ctx: Context): Boolean = token(ctx) == null || prefs(ctx).getBoolean("needs_login", false)
    fun markNeedsLogin(ctx: Context) = prefs(ctx).edit().putBoolean("needs_login", true).apply()
    /** O servidor voltou a aceitar o token: os widgets saem do "Entre na Makima". */
    fun markLoggedIn(ctx: Context) { if (prefs(ctx).getBoolean("needs_login", false)) prefs(ctx).edit().putBoolean("needs_login", false).apply() }

    // ── Configuração de cada widget ───────────────────────────────────────────────────────────────────

    /** As escolhas do widget, com os padrões no que faltar. Ler nunca regrava: ver [WidgetConfig]. */
    fun config(ctx: Context, widgetId: Int, now: Long = System.currentTimeMillis()): WidgetConfig =
        WidgetConfig.from(rawConfig(ctx, widgetId)).under(json(ctx, "mode"), widgetId, dayKey(0, now)).copy(ui = WidgetUi.from(json(ctx, "ui_$widgetId"), now))

    /** Guarda o modo do app. Devolve se mudou: redesenhar à toa gasta bateria. */
    @JvmStatic
    fun setMode(ctx: Context, mode: String?): Boolean {
        if (prefs(ctx).getString("mode", null) == mode) return false
        return prefs(ctx).edit().putString("mode", mode).commit()
    }

    /** A configuração como está guardada, para a tela de ajuste mudar só o que a pessoa mudou. */
    fun rawConfig(ctx: Context, widgetId: Int): JSONObject = json(ctx, "cfg_$widgetId")

    private fun json(ctx: Context, key: String): JSONObject =
        prefs(ctx).getString(key, null)?.let { runCatching { JSONObject(it) }.getOrNull() } ?: JSONObject()

    /** Muda o que está aberto no widget (ver [WidgetUi]). O dia vai junto: o mês folheado ontem não vale hoje. */
    fun changeUi(ctx: Context, widgetId: Int, now: Long = System.currentTimeMillis(), block: (JSONObject) -> Unit) {
        val o = json(ctx, "ui_$widgetId")
        val today = dayKey(0, now)
        if (o.optString("day") != today) { o.remove("month"); o.remove("swap") }
        prefs(ctx).edit().putString("ui_$widgetId", o.put("day", today).also(block).toString()).commit()
    }

    // ── Rascunho da Captura ───────────────────────────────────────────────────────────────────────────

    /** O texto que a pessoa escreveu e não salvou. Nunca aparece na tela inicial. */
    fun draft(ctx: Context): String = prefs(ctx).getString("draft", null).orEmpty()
    fun saveDraft(ctx: Context, text: String) = prefs(ctx).edit().apply { if (text.isBlank()) remove("draft") else putString("draft", text) }.apply()

    /** Captura desfeita ou recusada: o que foi escrito volta para o rascunho, se não houver outro no lugar. */
    fun keepText(ctx: Context, a: WidgetAction) {
        if (a.kind == ActionKind.CAPTURE && draft(ctx).isBlank()) saveDraft(ctx, a.extra.optString("typed"))
    }

    /** "Mais opções": o texto sai da janela e vai para o painel Registrar do app, que o busca uma vez só. O rascunho fica até lá. */
    fun handOver(ctx: Context, text: String, kind: String?) = prefs(ctx).edit().putString("draft_out", JSONObject().put("text", text).put("kind", kind ?: JSONObject.NULL).toString()).commit()
    @JvmStatic
    fun takeOver(ctx: Context): String? = prefs(ctx).getString("draft_out", null)?.also { prefs(ctx).edit().remove("draft_out").remove("draft").commit() }

    fun saveConfig(ctx: Context, widgetId: Int, cfg: JSONObject) = prefs(ctx).edit().putString("cfg_$widgetId", cfg.toString()).apply()
    fun deleteConfig(ctx: Context, widgetId: Int) = prefs(ctx).edit().remove("cfg_$widgetId").remove("ui_$widgetId").apply()

    // ── Cache do último dado ──────────────────────────────────────────────────────────────────────────

    /** Resposta do servidor + o instante em que chegou (`fetched`), por chave de fonte (ex.: `tasks|view:myday`). */
    fun cached(ctx: Context, key: String): CachedPayload? {
        val raw = prefs(ctx).getString("cache_$key", null) ?: return null
        return runCatching {
            val o = JSONObject(raw)
            CachedPayload(o.getJSONObject("data"), o.getLong("fetched"))
        }.getOrNull()
    }

    /**
     * Guarda uma resposta nova.
     *
     * @param askedAt Quando o pedido SAIU. Uma ação confirmada depois disso ainda não está nesta resposta.
     */
    fun saveCache(ctx: Context, key: String, data: JSONObject, askedAt: Long) {
        val held = holdRows(cached(ctx, key)?.data, data, actions(ctx).all, System.currentTimeMillis())
        prefs(ctx).edit().putString("cache_$key", JSONObject().put("data", held).put("fetched", askedAt).toString()).apply()
        markTry(ctx, key, ok = true)
    }

    /** O dado guardado com as ações por cima: é isto que o widget desenha. */
    fun shown(ctx: Context, key: String, now: Long = System.currentTimeMillis()): CachedPayload? =
        cached(ctx, key)?.let { CachedPayload(applyActions(it.data, it.fetchedAt, actions(ctx).all, now), it.fetchedAt) }

    /** Última tentativa de busca de uma fonte: quando foi e se deu certo. */
    fun markTry(ctx: Context, key: String, ok: Boolean) = prefs(ctx).edit().putLong("try_$key", System.currentTimeMillis() * if (ok) 1 else -1).apply()
    fun lastTry(ctx: Context, key: String): Pair<Long, Boolean> = prefs(ctx).getLong("try_$key", 0).let { kotlin.math.abs(it) to (it >= 0) }

    /** Apaga o que nenhum widget da tela usa mais: ligar o modo discreto, por exemplo, tira do aparelho o valor antigo. */
    fun pruneCache(ctx: Context, active: Set<String>) {
        val e = prefs(ctx).edit()
        staleCacheKeys(prefs(ctx).all.keys, active).forEach(e::remove)
        e.commit()
    }

    fun cacheKeys(ctx: Context): List<String> = prefs(ctx).all.keys.filter { it.startsWith("cache_") }.map { it.removePrefix("cache_") }

    /** Chaves de fonte em uso pelos widgets que existem agora (o worker só busca o que alguém mostra). */
    fun activeKeys(ctx: Context, widgetIds: Map<Int, String>): Set<String> =
        widgetIds.mapNotNull { (id, kind) -> SourceKey.of(kind, config(ctx, id)) }.toSet()

    // ── Ações dos widgets ─────────────────────────────────────────────────────────────────────────────

    @Synchronized
    fun actions(ctx: Context): ActionLog = ActionLog(prefs(ctx).getString("actions", null))

    /** "Feito pelos widgets": as ações dos últimos 7 dias, da mais nova para a mais velha (FR-016). */
    @JvmStatic
    fun history(ctx: Context): org.json.JSONArray = org.json.JSONArray(
        actions(ctx).all.sortedByDescending { it.at }.map {
            JSONObject().put("id", it.id).put("text", doneText(it)).put("label", it.label).put("at", it.at).put("state", it.state.name.lowercase())
                .put("waiting", it.waiting).put("message", it.message ?: "").put("canUndo", it.canUndo)
        },
    )

    /** Muda as ações e grava na hora (`commit`): se o Android matar o app em seguida, o toque já está salvo. */
    @Synchronized
    fun <T> changeActions(ctx: Context, block: (ActionLog) -> T): T {
        val log = actions(ctx)
        return block(log).also { prefs(ctx).edit().putString("actions", log.toJson()).commit() }
    }
}

/**
 * O que o logout apaga: a sessão, os dados guardados, o rascunho e as ações, inclusive as que esperavam envio (FR-020).
 * `undo` é o nome antigo do Desfazer, de versões anteriores.
 */
fun logoutKeys(all: Set<String>): Set<String> =
    all.filterTo(mutableSetOf()) { it == "token" || it == "undo" || it == "actions" || it == "draft" || it == "draft_out" || it == "mode" || it.startsWith("cache_") || it.startsWith("try_") }

/** Dados guardados de fontes que nenhum widget usa agora. */
fun staleCacheKeys(all: Set<String>, active: Set<String>): Set<String> =
    all.filterTo(mutableSetOf()) { (it.startsWith("cache_") || it.startsWith("try_")) && it.substringAfter("_") !in active }

data class CachedPayload(val data: JSONObject, val fetchedAt: Long)

/** Como cada tipo de widget vira uma chave de cache + um caminho da API (uma fonte pode alimentar vários widgets). */
object SourceKey {
    fun of(kind: String, cfg: WidgetConfig): String? = when (kind) {
        KIND_TASKS -> when {
            cfg.view == "day" -> "day"
            cfg.filters.isNotEmpty() -> "find|" + cfg.filters.toSortedMap().entries.joinToString("&") { (k, v) -> k + "=" + java.net.URLEncoder.encode(v, "UTF-8") }
            else -> "tasks|" + cfg.source
        }
        // O "0" do fim é "sem atrasadas": a opção antiga de mostrá-las deixou de ter efeito (FR-023, FR-025).
        KIND_AGENDA -> if (cfg.view == "month") "month|" + (cfg.ui.month ?: dayKey().take(7)) + "|" + cfg.sources
        else "agenda|" + cfg.days + "|" + cfg.sources + "|0"
        KIND_HABITS -> "habits"
        // Discreto é outra fonte: o servidor nem manda o valor, então ele não fica guardado no aparelho.
        KIND_NAMI -> if (cfg.private && !cfg.reveal) "nami|discreet" else "nami"
        // Privado não busca nada: o que não está no aparelho não aparece por engano.
        KIND_CARE -> if (cfg.private) null else "care"
        KIND_NOW -> "now"
        KIND_CONTINUE -> "continue|" + cfg.target.orEmpty()
        else -> null
    }

    /** Caminho (com query) da API de widgets para a chave. */
    fun path(key: String): String {
        val parts = key.split("|")
        return when (parts[0]) {
            "day" -> "/api/widgets/day"
            "find" -> "/api/widgets/tasks?" + parts[1]
            "month" -> "/api/widgets/agenda?month=${parts[1]}" + if (parts[2].isBlank()) "" else "&sources=${parts[2]}"
            "care" -> "/api/widgets/care"
            "now" -> "/api/widgets/now"
            "continue" -> "/api/widgets/continue" + if (parts[1].isBlank()) "" else "?pinned=" + java.net.URLEncoder.encode(parts[1], "UTF-8")
            "tasks" -> "/api/widgets/tasks?source=" + java.net.URLEncoder.encode(parts[1], "UTF-8")
            "agenda" -> "/api/widgets/agenda?days=${parts[1]}" + (if (parts[2].isBlank()) "" else "&sources=${parts[2]}") + (if (parts.getOrNull(3) == "0") "&overdue=false" else "")
            "nami" -> "/api/widgets/nami" + if (parts.getOrNull(1) == "discreet") "?discreet=true" else ""
            else -> "/api/widgets/habits"
        }
    }

    const val KIND_TASKS = "tasks"
    const val KIND_AGENDA = "agenda"
    const val KIND_HABITS = "habits"
    const val KIND_NAMI = "nami"
    const val KIND_CARE = "care"
    const val KIND_NOW = "now"
    const val KIND_CONTINUE = "continue"
    /** Só botões: não busca nada. */
    const val KIND_CAPTURE = "capture"

    /** De qual assunto é a chave ("day", "find" e "tasks" são tarefas), com os nomes do aviso silencioso do servidor. */
    fun kindOf(key: String): String = when (val head = key.substringBefore("|")) { "day", "find" -> KIND_TASKS; "month" -> KIND_AGENDA; else -> head }
    /** Agenda sem `sources` = tudo que o Calendário da Kaguya mostra (as fontes que o usuário não ocultou lá). */
    const val DEFAULT_AGENDA_DAYS = 30
}
