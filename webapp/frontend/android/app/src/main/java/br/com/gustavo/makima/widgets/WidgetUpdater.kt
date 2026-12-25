package br.com.gustavo.makima.widgets

import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Context
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.updateAll
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Mantém os widgets em dia: a cada 30 min (WorkManager), quando o app abre ([WidgetBridgePlugin]) e depois de cada ação.
 * Só busca as fontes que algum widget da tela mostra agora — widget removido não gasta bateria nem dados.
 */
object WidgetUpdater {
    private const val PERIODIC = "makima_widgets_periodic"
    private const val UNDO_EXPIRY = "makima_widgets_undo_expiry"
    private const val REFRESH_NOW = "makima_widgets_refresh_now"

    private class Provider(val receiver: Class<*>, val kind: String, val widget: GlanceAppWidget)

    private val providers = listOf(
        Provider(TasksReceiver::class.java, SourceKey.KIND_TASKS, TasksWidget()),
        Provider(AgendaReceiver::class.java, SourceKey.KIND_AGENDA, AgendaWidget()),
        Provider(HabitsReceiver::class.java, SourceKey.KIND_HABITS, HabitsWidget()),
        Provider(HabitReceiver::class.java, SourceKey.KIND_HABITS, HabitWidget()),
        Provider(NamiReceiver::class.java, SourceKey.KIND_NAMI, NamiWidget()),
    )

    /** Liga a atualização periódica (idempotente: chamar de novo não reinicia o relógio). */
    fun schedule(ctx: Context) {
        val req = PeriodicWorkRequestBuilder<WidgetRefreshWorker>(30, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP, req)
    }

    /** Pede uma atualização agora (sem esperar os 30 min): o app acabou de abrir ou de mudar a sessão. */
    @JvmStatic
    fun refreshSoon(ctx: Context) {
        if (!hasWidgets(ctx)) return
        schedule(ctx)
        val req = OneTimeWorkRequestBuilder<WidgetRefreshWorker>().build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(REFRESH_NOW, ExistingWorkPolicy.REPLACE, req)
    }

    fun cachedKeys(ctx: Context): List<String> = WidgetStore.cacheKeys(ctx)

    /** Fontes realmente em uso pelos widgets que existem agora. */
    private fun activeKeys(ctx: Context): Set<String> {
        val mgr = AppWidgetManager.getInstance(ctx)
        val ids = providers.flatMap { p -> mgr.getAppWidgetIds(ComponentName(ctx, p.receiver)).map { it to p.kind } }.toMap()
        return WidgetStore.activeKeys(ctx, ids)
    }

    fun hasWidgets(ctx: Context): Boolean {
        val mgr = AppWidgetManager.getInstance(ctx)
        return providers.any { mgr.getAppWidgetIds(ComponentName(ctx, it.receiver)).isNotEmpty() }
    }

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

    suspend fun redrawAll(ctx: Context) = providers.forEach { it.widget.updateAll(ctx) }

    /** Depois de uma ação: redesenha já e agenda um redesenho para quando o "Desfazer" expirar. */
    suspend fun afterAction(ctx: Context) {
        redrawAll(ctx)
        val req = OneTimeWorkRequestBuilder<WidgetRefreshWorker>().setInitialDelay(WidgetStore.UNDO_WINDOW_MS + 1_000, TimeUnit.MILLISECONDS).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(UNDO_EXPIRY, ExistingWorkPolicy.REPLACE, req)
    }
}

class WidgetRefreshWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        if (!WidgetUpdater.hasWidgets(applicationContext)) return Result.success()
        return if (WidgetUpdater.refreshAllNow(applicationContext)) Result.success() else Result.retry()
    }
}
