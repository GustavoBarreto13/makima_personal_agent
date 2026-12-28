package br.com.gustavo.makima.widgets

import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.util.Log
import android.widget.RemoteViews
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import br.com.gustavo.makima.R
import br.com.gustavo.makima.lock.LockStore
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Mantém os widgets em dia: a cada 30 min (WorkManager), quando o app abre ([WidgetBridgePlugin]) e depois de cada ação.
 * Só busca as fontes que algum widget da tela mostra agora — widget removido não gasta bateria nem dados.
 *
 * Desenhar nunca espera a internet (spec 098, FR-003): o widget mostra o que já tem, e a busca corre por fora.
 */
object WidgetUpdater {
    private const val PERIODIC = "makima_widgets_periodic"
    private const val UNDO_EXPIRY = "makima_widgets_undo_expiry"
    private const val REFRESH_NOW = "makima_widgets_refresh_now"
    private const val REFRESH_ONLINE = "makima_widgets_refresh_online"
    private const val FROM_PUSH = "makima_widgets_push"

    /**
     * Um tipo de widget: a classe registrada no Android, a fonte de dados e o desenho dele.
     * [model] é o nome na galeria do app (`src/widgets/catalog.ts`): um teste do site compara os dois lados.
     */
    private class Provider(val model: String, val receiver: Class<*>, val kind: String, val draw: (Context, Int, Grid) -> RemoteViews)

    private val providers = listOf(
        Provider("captura", CaptureReceiver::class.java, SourceKey.KIND_CAPTURE, ::drawCapture),
        Provider("tarefas", TasksReceiver::class.java, SourceKey.KIND_TASKS, ::drawTasks),
        Provider("agenda", AgendaReceiver::class.java, SourceKey.KIND_AGENDA, ::drawAgenda),
        Provider("maomao", CareReceiver::class.java, SourceKey.KIND_CARE, ::drawCare),
        Provider("agora", NowReceiver::class.java, SourceKey.KIND_NOW, ::drawNow),
        Provider("continuar", ContinueReceiver::class.java, SourceKey.KIND_CONTINUE, ::drawContinue),
        Provider("habitos", HabitsReceiver::class.java, SourceKey.KIND_HABITS, ::drawHabits),
        Provider("habito", HabitReceiver::class.java, SourceKey.KIND_HABITS, ::drawHabit),
        Provider("nami", NamiReceiver::class.java, SourceKey.KIND_NAMI, ::drawNami),
    )

    /** De quem é o conteúdo. Nulo: não mostra nada de um agente só (o Continuar filtra as obras por dentro). */
    private fun agentOf(p: Provider): String? = when (p.kind) {
        SourceKey.KIND_CARE -> "maomao"
        SourceKey.KIND_NAMI -> "nami"
        SourceKey.KIND_CAPTURE, SourceKey.KIND_CONTINUE -> null
        else -> "kaguya"
    }

    private fun idsOf(ctx: Context, p: Provider) = AppWidgetManager.getInstance(ctx).getAppWidgetIds(ComponentName(ctx, p.receiver))

    // ── Buscar ────────────────────────────────────────────────────────────────────────────────────────

    /** Liga a atualização periódica (idempotente: chamar de novo não reinicia o relógio). */
    fun schedule(ctx: Context) {
        val req = PeriodicWorkRequestBuilder<WidgetRefreshWorker>(30, TimeUnit.MINUTES).setConstraints(online()).addTag(ONLINE).build()
        WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.UPDATE, req)
    }

    /** Pede uma atualização agora (sem esperar os 30 min): o app acabou de abrir ou de mudar a sessão. */
    @JvmStatic
    fun refreshSoon(ctx: Context) {
        if (!hasWidgets(ctx)) return
        schedule(ctx)
        WorkManager.getInstance(ctx).enqueueUniqueWork(REFRESH_NOW, ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<WidgetRefreshWorker>().build())
    }

    /** O mesmo, pedido por um widget que se desenhou com dado velho. Vários pedindo juntos viram uma busca só. */
    fun refreshIfIdle(ctx: Context) {
        WorkManager.getInstance(ctx).enqueueUniqueWork(REFRESH_NOW, ExistingWorkPolicy.KEEP, OneTimeWorkRequestBuilder<WidgetRefreshWorker>().build())
    }

    /** A busca falhou: tenta de novo quando houver internet. */
    fun refreshWhenOnline(ctx: Context) {
        val req = OneTimeWorkRequestBuilder<WidgetRefreshWorker>().setConstraints(online()).addTag(ONLINE).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(REFRESH_ONLINE, ExistingWorkPolicy.KEEP, req)
    }

    /**
     * Quando o prazo do Desfazer acaba, a linha concluída sai e o que mudou no servidor entra (a próxima da repetição).
     * Cada toque novo empurra este momento: é uma busca por conjunto de toques, não uma por toque.
     */
    fun refreshAfterUndo(ctx: Context) {
        val req = OneTimeWorkRequestBuilder<WidgetRefreshWorker>().setInitialDelay(WidgetAction.UNDO_WINDOW_MS + 1_000, TimeUnit.MILLISECONDS).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(UNDO_EXPIRY, ExistingWorkPolicy.REPLACE, req)
    }

    private fun online() = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    /** Fontes realmente em uso. As de agente protegido ficam de fora, e com isso o que estava guardado delas é apagado. */
    private fun activeKeys(ctx: Context): Set<String> = WidgetStore.activeKeys(ctx, providers.filter { !LockStore.isProtected(ctx, agentOf(it)) }.flatMap { p -> idsOf(ctx, p).map { it to p.kind } }.toMap())

    fun hasWidgets(ctx: Context): Boolean = providers.any { idsOf(ctx, it).isNotEmpty() }

    /** Busca todas as fontes em uso e redesenha tudo. Devolve false se alguma busca falhou por rede. */
    suspend fun refreshAllNow(ctx: Context): Boolean {
        var ok = true
        val active = activeKeys(ctx)
        WidgetStore.pruneCache(ctx, active) // antes da rede: vale também sem internet
        for (key in active) {
            when (WidgetApi.refresh(ctx, key)) {
                is ApiResult.Ok -> Unit
                ApiResult.LoginNeeded -> { redrawAll(ctx); return true } // sem sessão não adianta tentar as outras
                else -> ok = false
            }
        }
        redrawAll(ctx)
        return ok
    }

    /** Busca só alguns assuntos ("tasks", "care"…) e redesenha quem os mostra. É o que o aviso silencioso pede. */
    suspend fun refreshSources(ctx: Context, kinds: Set<String>) {
        val keys = activeKeys(ctx).filter { SourceKey.kindOf(it) in kinds }
        for (key in keys) if (WidgetApi.refresh(ctx, key) == ApiResult.LoginNeeded) break
        for (p in providers) if (p.kind in kinds) idsOf(ctx, p).forEach { draw(ctx, p, it) }
    }

    /** O mesmo, pedido por quem não pode esperar (o serviço de push, em Java). [json] é `["tasks","care"]`. */
    @JvmStatic
    fun refreshFromPush(ctx: Context, json: String?) {
        if (!hasWidgets(ctx)) return
        val req = OneTimeWorkRequestBuilder<WidgetSourcesWorker>().setConstraints(online())
            .setInputData(androidx.work.workDataOf("sources" to (json ?: "[]"))).build()
        // APPEND: dois avisos seguidos falam de assuntos diferentes, e nenhum dos dois pode se perder.
        WorkManager.getInstance(ctx).enqueueUniqueWork(FROM_PUSH, ExistingWorkPolicy.APPEND_OR_REPLACE, req)
    }

    /** Redesenha um widget só, com o que já está no aparelho (mês folheado, pergunta aberta, tamanho novo). */
    fun redrawOne(ctx: Context, widgetId: Int) {
        for (p in providers) if (widgetId in idsOf(ctx, p)) draw(ctx, p, widgetId)
    }

    /** Daqui a [delayMs], redesenha: a pergunta da refeição se fecha, ou o dia vira à meia-noite. */
    fun redrawLater(ctx: Context, name: String, delayMs: Long) {
        val req = OneTimeWorkRequestBuilder<WidgetRedrawWorker>().setInitialDelay(delayMs, TimeUnit.MILLISECONDS).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork("makima_widgets_redraw_$name", ExistingWorkPolicy.REPLACE, req)
    }

    // ── Galeria e ajuste ──────────────────────────────────────────────────────────────────────────────

    /** Os widgets que existem agora, para a galeria: `{appWidgetId, model, detail}`. O detalhe diferencia dois do mesmo tipo. */
    @JvmStatic
    fun installed(ctx: Context): JSONArray {
        val out = JSONArray()
        for (p in providers) for (id in idsOf(ctx, p)) {
            val cfg = WidgetStore.config(ctx, id)
            val detail = when (p.model) {
                "tarefas" -> if (cfg.view == "day") "Meu dia" else cfg.title ?: "Uma lista"
                "agenda" -> if (cfg.view == "month") "Mês" else "Lista"
                "habito" -> WidgetStore.cached(ctx, "habits")?.let { c -> parseHabits(c.data).items.firstOrNull { it.id == cfg.habitId }?.name }.takeIf { !cfg.private }
                else -> null
            }
            out.put(JSONObject().put("appWidgetId", id).put("model", p.model).put("detail", detail ?: ""))
        }
        return out
    }

    /** A classe de um modelo, ou nulo se este app ainda não o conhece. */
    @JvmStatic
    fun receiverOf(ctx: Context, model: String): ComponentName? = providers.firstOrNull { it.model == model }?.let { ComponentName(ctx, it.receiver) }

    private fun providerOf(ctx: Context, widgetId: Int): Provider? {
        val name = AppWidgetManager.getInstance(ctx).getAppWidgetInfo(widgetId)?.provider?.className
        return providers.firstOrNull { it.receiver.name == name }
    }

    fun modelOf(ctx: Context, widgetId: Int): String? = providerOf(ctx, widgetId)?.model

    /** O nome que o Android mostra ("Tarefas", "Agenda"). */
    fun nameOf(ctx: Context, model: String): String =
        receiverOf(ctx, model)?.let { ctx.packageManager.getReceiverInfo(it, 0).loadLabel(ctx.packageManager).toString() }.orEmpty()

    /** De onde este widget lê os dados. */
    fun keyOf(ctx: Context, widgetId: Int): String? = providerOf(ctx, widgetId)?.let { SourceKey.of(it.kind, WidgetStore.config(ctx, widgetId)) }

    /** O desenho do widget, para a prévia da tela de ajuste. */
    fun preview(ctx: Context, widgetId: Int): RemoteViews? = providerOf(ctx, widgetId)?.draw?.invoke(ctx, widgetId, gridOf(ctx, widgetId))

    // ── Redesenhar ────────────────────────────────────────────────────────────────────────────────────

    fun redrawAll(ctx: Context) {
        providers.forEach { p -> idsOf(ctx, p).forEach { draw(ctx, p, it) } }
        // À meia-noite o "hoje" muda, com ou sem internet. Cada redesenho remarca a próxima virada.
        redrawLater(ctx, "midnight", msToMidnight())
    }

    /** Redesenha só os widgets que mostram o item desta ação (FR-005), com o que já está no aparelho. */
    fun redrawFor(ctx: Context, action: WidgetAction) {
        val shows = mutableMapOf<String, Boolean>() // vários widgets podem usar a mesma fonte: lê uma vez
        for (p in providers) for (id in idsOf(ctx, p)) {
            // A confirmação da Captura aparece no próprio widget dela.
            if (p.kind == SourceKey.KIND_CAPTURE) { if (action.kind == ActionKind.CAPTURE) draw(ctx, p, id); continue }
            val cfg = WidgetStore.config(ctx, id)
            // O widget de um hábito só não muda quando o tocado foi outro.
            if (p.receiver == HabitReceiver::class.java && cfg.habitId >= 0 && cfg.habitId != action.ref) continue
            val key = SourceKey.of(p.kind, cfg) ?: continue
            if (shows.getOrPut(key) { WidgetStore.cached(ctx, key)?.let { showsItem(it.data, action) } ?: false }) draw(ctx, p, id)
        }
    }

    /** Um widget com problema (removido no meio do caminho, por exemplo) não impede os outros de mudar. */
    private fun draw(ctx: Context, p: Provider, id: Int) {
        try {
            val manager = AppWidgetManager.getInstance(ctx)
            val agent = agentOf(p)
            manager.updateAppWidget(id, if (agent != null && LockStore.isProtected(ctx, agent)) drawLocked(ctx, id, agent) else p.draw(ctx, id, gridOf(ctx, id)))
            // Antes do Android 12 a lista fica num serviço à parte, que só relê os dados quando é avisado.
            @Suppress("DEPRECATION")
            if (Build.VERSION.SDK_INT < 31) manager.notifyAppWidgetViewDataChanged(id, R.id.wg_list)
        } catch (e: Exception) {
            Log.w("MakimaWidget", "widget $id não redesenhou: ${e.javaClass.simpleName}")
        }
    }

    const val ONLINE = "online"
}

/** Agente protegido (spec 100): o widget continua no lugar, sem dizer nada do que há dentro. */
private fun drawLocked(ctx: Context, id: Int, agent: String): RemoteViews =
    Pen(ctx, id, WidgetStore.config(ctx, id), agent).run { frame(null, "makima://$agent", null, footed = false).apply { message("Protegido.", "Abrir", Taps.open("makima://$agent")) } }

class WidgetRefreshWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val ctx = applicationContext
        if (!WidgetUpdater.hasWidgets(ctx)) return Result.success()
        if (WidgetUpdater.refreshAllNow(ctx)) return Result.success()
        if (WidgetUpdater.ONLINE in tags) return Result.retry()
        WidgetUpdater.refreshWhenOnline(ctx)
        return Result.success()
    }
}

/** O aviso silencioso do servidor: algo mudou pelo site. */
class WidgetSourcesWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val a = runCatching { org.json.JSONArray(inputData.getString("sources")) }.getOrDefault(org.json.JSONArray())
        WidgetUpdater.refreshSources(applicationContext, (0 until a.length()).map(a::optString).toSet())
        return Result.success()
    }
}

/** Só redesenha: nada de rede. */
class WidgetRedrawWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result { WidgetUpdater.redrawAll(applicationContext); return Result.success() }
}
