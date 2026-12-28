package br.com.gustavo.makima.widgets

import android.app.Activity
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

// Os toques dos widgets, sempre "tela primeiro" (spec 098, FR-001): anota a ação, redesenha quem mostra o item e só
// então pede o envio. Quem toca nunca espera a internet. Recusa do servidor devolve o item, com o motivo na linha de baixo.


/** O caminho único de todo toque. */
object WidgetTap {
    /** Faz (concluir, marcar…). Dois toques seguidos no mesmo item valem um (FR-006). */
    suspend fun act(ctx: Context, kind: String, ref: Int, label: String, data: JSONObject = JSONObject()): WidgetAction? = withContext(Dispatchers.IO) {
        WidgetStore.changeActions(ctx) { it.add(UUID.randomUUID().toString(), kind, ref, label, System.currentTimeMillis(), data) }?.also { show(ctx, it) }
    }

    /** O botão "Desfazer" da linha de baixo. */
    suspend fun undo(ctx: Context, actionId: String) = withContext(Dispatchers.IO) {
        val a = WidgetStore.changeActions(ctx) { log -> log.find(actionId)?.takeIf { log.undo(actionId, System.currentTimeMillis()) } } ?: return@withContext
        WidgetStore.keepText(ctx, a)
        show(ctx, a)
    }

    /** O mesmo, pedido pela galeria do app (em Java, que não espera). [then] roda quando a tela já mudou. */
    @JvmStatic
    fun undoFromApp(ctx: Context, actionId: String, then: Runnable) {
        CoroutineScope(Dispatchers.IO).launch { undo(ctx.applicationContext, actionId); then.run() }
    }

    /** Tocar de novo na própria linha concluída também desfaz. Devolve `false` se não havia o que desfazer aqui. */
    suspend fun undoRow(ctx: Context, kind: String, ref: Int): Boolean = withContext(Dispatchers.IO) {
        val now = System.currentTimeMillis()
        val a = WidgetStore.actions(ctx).undoable(kind, ref, now) ?: return@withContext false
        if (WidgetStore.changeActions(ctx) { it.undo(a.id, now, byRow = true) }) show(ctx, a)
        true
    }

    private suspend fun show(ctx: Context, a: WidgetAction) {
        WidgetUpdater.redrawFor(ctx, a)
        WidgetQueue.kick(ctx)
        WidgetUpdater.refreshAfterUndo(ctx)
    }
}

// ── De um toque na tela inicial até a ação (D23) ───────────────────────────────────────────────────────────

/**
 * Cada toque é um recado (`Intent`) com o que fazer. Fora de lista, ele vai para o [WidgetActionReceiver], que não abre
 * nada. Dentro de uma lista o Android só aceita UM aviso para todas as linhas, e uma linha pode concluir ou abrir o app:
 * por isso o aviso da lista é a [WidgetTapActivity], uma tela invisível que faz as duas coisas.
 */
object Taps {
    private const val DO = "do"
    private const val WIDGET = "widget"
    private const val KIND = "kind"
    private const val REF = "ref"
    private const val LABEL = "label"
    private const val DATA = "data"
    private const val ACTION = "action"
    private const val KEY = "key"
    private const val VALUE = "value"
    private const val URI = "uri"

    /** Fazer uma ação que grava. [data] é o que só aquele tipo precisa (ver [ActionKind]). */
    fun act(kind: String, ref: Int, label: String = "", data: JSONObject = JSONObject()): Intent = what("act").putExtra(KIND, kind).putExtra(REF, ref).putExtra(LABEL, label).putExtra(DATA, data.toString())
    fun undoRow(kind: String, ref: Int): Intent = what("undo_row").putExtra(KIND, kind).putExtra(REF, ref)
    fun undo(actionId: String): Intent = what("undo").putExtra(ACTION, actionId)
    fun refresh(): Intent = what("refresh")
    /** Abrir o app num endereço `makima://…`. */
    fun open(uri: String): Intent = what("open").putExtra(URI, uri)
    /** Abrir a janela de escrever. [list] ("12:Casa") e [day] são o contexto em que o widget está (FR-014). */
    fun write(kind: String, list: String? = null, day: String? = null): Intent = what("write").putExtra(KIND, kind).putExtra(VALUE, list).putExtra(KEY, day)
    /** Abrir o ajuste deste widget. */
    fun adjust(): Intent = what("adjust")
    /** Guardar uma escolha do widget (visão, grupos abertos, olho da Nami). */
    fun option(key: String, value: String): Intent = what("option").putExtra(KEY, key).putExtra(VALUE, value)
    /** Mudar só o que está à mostra agora (mês, pergunta, sugestão). Vazio fecha. */
    fun look(key: String, value: String): Intent = what("look").putExtra(KEY, key).putExtra(VALUE, value)
    fun clearFilters(): Intent = what("clear_filters")

    private fun what(name: String) = Intent().putExtra(DO, name)

    /** O aviso de uma peça fora de lista. */
    fun pending(ctx: Context, widgetId: Int, what: Intent): PendingIntent {
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        screen(ctx, widgetId, what)?.let { return PendingIntent.getActivity(ctx, widgetId, it, flags) }
        val i = Intent(ctx, WidgetActionReceiver::class.java).putExtras(what).putExtra(WIDGET, widgetId)
        return PendingIntent.getBroadcast(ctx, widgetId, i.setData(address(widgetId, what)), flags)
    }

    /** O aviso único de uma lista, que cada linha completa. Por isso ele precisa ser alterável (`MUTABLE`). */
    fun template(ctx: Context, widgetId: Int): PendingIntent = PendingIntent.getActivity(
        ctx, widgetId, Intent(ctx, WidgetTapActivity::class.java).putExtra(WIDGET, widgetId).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION),
        PendingIntent.FLAG_UPDATE_CURRENT or if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0,
    )

    /** A tela que este toque abre, ou nulo se ele não abre nenhuma. */
    fun screen(ctx: Context, widgetId: Int, what: Intent): Intent? = when (what.getStringExtra(DO)) {
        "open" -> Intent(Intent.ACTION_VIEW, Uri.parse(what.getStringExtra(URI))).setPackage(ctx.packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        "write" -> CaptureActivity.intent(ctx, what.getStringExtra(KIND).orEmpty(), what.getStringExtra(VALUE), what.getStringExtra(KEY))
        "adjust" -> Intent(ctx, WidgetConfigActivity::class.java).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId).setData(address(widgetId, what)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        else -> null
    }

    /** O Android ignora os extras ao comparar dois avisos: este endereço é o que separa um botão do outro. */
    private fun address(widgetId: Int, what: Intent): Uri =
        Uri.fromParts("makima-widget", "$widgetId/" + listOf(DO, KIND, KEY, VALUE, DATA).joinToString("/") { what.getStringExtra(it).orEmpty() } + "/" + what.getIntExtra(REF, 0), null)

    /** Executa um toque que não abre tela. */
    suspend fun perform(ctx: Context, what: Intent) {
        val id = what.getIntExtra(WIDGET, -1)
        val kind = what.getStringExtra(KIND).orEmpty()
        val ref = what.getIntExtra(REF, -1)
        val key = what.getStringExtra(KEY).orEmpty()
        val value = what.getStringExtra(VALUE).orEmpty()
        when (what.getStringExtra(DO)) {
            "act" -> {
                if (kind == ActionKind.MEAL) WidgetStore.changeUi(ctx, id) { it.remove("ask") } // respondeu: a pergunta se fecha
                WidgetTap.act(ctx, kind, ref, what.getStringExtra(LABEL).orEmpty(), JSONObject(what.getStringExtra(DATA) ?: "{}"))
            }
            "undo_row" -> WidgetTap.undoRow(ctx, kind, ref)
            "undo" -> WidgetTap.undo(ctx, what.getStringExtra(ACTION).orEmpty())
            "refresh" -> WidgetUpdater.refreshSoon(ctx)
            "option" -> {
                val cfg = WidgetStore.rawConfig(ctx, id)
                when (key) { "open" -> cfg.put(key, JSONArray(value.split(",").filter { it.isNotBlank() })); "reveal" -> cfg.put(key, value == "true"); else -> cfg.put(key, value) }
                WidgetStore.saveConfig(ctx, id, cfg)
                WidgetUpdater.redrawOne(ctx, id)
            }
            "clear_filters" -> {
                val cfg = WidgetStore.rawConfig(ctx, id)
                cfg.remove("filters"); cfg.remove("title")
                if (!cfg.has("source")) cfg.put("view", "day")
                WidgetStore.saveConfig(ctx, id, cfg)
                WidgetUpdater.redrawOne(ctx, id)
            }
            "look" -> {
                val now = System.currentTimeMillis()
                WidgetStore.changeUi(ctx, id, now) { ui ->
                    if (value.isBlank()) ui.remove(key) else if (key == "swap") ui.put(key, value.toInt()) else ui.put(key, value)
                    if (key == "ask") ui.put("askedAt", now)
                }
                WidgetUpdater.redrawOne(ctx, id)
                // Sem resposta, a pergunta se fecha sozinha e nada é gravado.
                if (key == "ask" && value.isNotBlank()) WidgetUpdater.redrawLater(ctx, "ask", WidgetUi.ASK_MS + 200)
            }
        }
    }
}

/** Recebe os toques fora de lista. Fechado para outros apps: `exported="false"` no manifesto. */
class WidgetActionReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        // `goAsync` avisa o Android que o trabalho continua depois deste método. É curto: só tela e disco, sem rede.
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch { try { Taps.perform(ctx.applicationContext, intent) } finally { pending.finish() } }
    }
}

/**
 * Recebe os toques nas linhas de uma lista. Não tem desenho nenhum: abre o que a linha pede ou faz a ação, e se fecha
 * antes de aparecer.
 */
class WidgetTapActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = applicationContext
        val screen = Taps.screen(app, intent.getIntExtra("widget", -1), intent)
        if (screen != null) startActivity(screen)
        // O escopo é do app, não desta tela, que já terá acabado quando a gravação terminar.
        else scope.launch { Taps.perform(app, intent) }
        finish()
    }

    companion object {
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    }
}
