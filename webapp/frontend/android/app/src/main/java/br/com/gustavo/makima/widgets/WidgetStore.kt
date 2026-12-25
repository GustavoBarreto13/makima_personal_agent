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
 *  - o "Desfazer" pendente da última ação.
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
    fun clearAuth(ctx: Context) {
        // Sair da conta apaga também o que os widgets guardaram (tarefas, agenda, dinheiro). A configuração de cada um fica.
        val p = prefs(ctx)
        val e = p.edit().putBoolean("needs_login", true)
        logoutKeys(p.all.keys).forEach(e::remove)
        e.commit()
    }

    fun token(ctx: Context): String? = prefs(ctx).getString("token", null)
    fun apiBase(ctx: Context): String = (prefs(ctx).getString("api_base", null) ?: BuildConfig.API_BASE_URL).trimEnd('/')

    /** O servidor recusou o token (aparelho desconectado ou token vencido): o widget mostra "Abra o app". */
    fun needsLogin(ctx: Context): Boolean = token(ctx) == null || prefs(ctx).getBoolean("needs_login", false)
    fun markNeedsLogin(ctx: Context) = prefs(ctx).edit().putBoolean("needs_login", true).apply()

    // ── Configuração de cada widget ───────────────────────────────────────────────────────────────────

    fun config(ctx: Context, widgetId: Int): JSONObject =
        prefs(ctx).getString("cfg_$widgetId", null)?.let { runCatching { JSONObject(it) }.getOrNull() } ?: JSONObject()

    fun saveConfig(ctx: Context, widgetId: Int, cfg: JSONObject) = prefs(ctx).edit().putString("cfg_$widgetId", cfg.toString()).apply()
    fun deleteConfig(ctx: Context, widgetId: Int) = prefs(ctx).edit().remove("cfg_$widgetId").apply()

    // ── Cache do último dado ──────────────────────────────────────────────────────────────────────────

    /** Resposta do servidor + o instante em que chegou (`fetched`), por chave de fonte (ex.: `tasks|view:myday`). */
    fun cached(ctx: Context, key: String): CachedPayload? {
        val raw = prefs(ctx).getString("cache_$key", null) ?: return null
        return runCatching {
            val o = JSONObject(raw)
            CachedPayload(o.getJSONObject("data"), o.getLong("fetched"))
        }.getOrNull()
    }

    fun saveCache(ctx: Context, key: String, data: JSONObject, now: Long = System.currentTimeMillis()) {
        prefs(ctx).edit().putString("cache_$key", JSONObject().put("data", data).put("fetched", now).toString()).apply()
    }

    /** Todas as chaves de fonte que já têm cache. */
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

    // ── Desfazer ──────────────────────────────────────────────────────────────────────────────────────

    /** Última ação que pode ser desfeita: `{type: "task"|"habit", id, label, until}`. Vale por [UNDO_WINDOW_MS]. */
    fun undo(ctx: Context): JSONObject? {
        val o = prefs(ctx).getString("undo", null)?.let { runCatching { JSONObject(it) }.getOrNull() } ?: return null
        return if (o.optLong("until") > System.currentTimeMillis()) o else null
    }

    fun setUndo(ctx: Context, type: String, id: Int, label: String) {
        val o = JSONObject().put("type", type).put("id", id).put("label", label).put("until", System.currentTimeMillis() + UNDO_WINDOW_MS)
        prefs(ctx).edit().putString("undo", o.toString()).apply()
    }

    fun clearUndo(ctx: Context) = prefs(ctx).edit().remove("undo").apply()

    const val UNDO_WINDOW_MS = 8_000L
}

/** O que o logout apaga: a sessão, os dados guardados e o "Desfazer" pendente. */
fun logoutKeys(all: Set<String>): Set<String> = all.filterTo(mutableSetOf()) { it == "token" || it == "undo" || it.startsWith("cache_") }

/** Dados guardados de fontes que nenhum widget usa agora. */
fun staleCacheKeys(all: Set<String>, active: Set<String>): Set<String> =
    all.filterTo(mutableSetOf()) { it.startsWith("cache_") && it.removePrefix("cache_") !in active }

data class CachedPayload(val data: JSONObject, val fetchedAt: Long)

/** Como cada tipo de widget vira uma chave de cache + um caminho da API (uma fonte pode alimentar vários widgets). */
object SourceKey {
    fun of(kind: String, cfg: JSONObject): String? = when (kind) {
        KIND_TASKS -> "tasks|" + cfg.optString("source", "view:myday")
        KIND_AGENDA -> "agenda|" + cfg.optInt("days", DEFAULT_AGENDA_DAYS) + "|" + cfg.optString("sources", "") + "|" + if (cfg.optBoolean("overdue", true)) "1" else "0"
        KIND_HABITS -> "habits"
        // Discreto é outra fonte: o servidor nem manda o valor, então ele não fica guardado no aparelho.
        KIND_NAMI -> if (cfg.optBoolean("discreet")) "nami|discreet" else "nami"
        else -> null
    }

    /** Caminho (com query) da API de widgets para a chave. */
    fun path(key: String): String {
        val parts = key.split("|")
        return when (parts[0]) {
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
    /** Agenda sem `sources` = tudo que o Calendário da Kaguya mostra (as fontes que o usuário não ocultou lá). */
    const val DEFAULT_AGENDA_DAYS = 30
}
