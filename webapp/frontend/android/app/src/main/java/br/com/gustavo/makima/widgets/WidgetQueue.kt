package br.com.gustavo.makima.widgets

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import br.com.gustavo.makima.focus.FocusNotice
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/**
 * Envia as ações dos widgets, na ordem dos toques e uma por vez (spec 098, FR-002).
 *
 * Sem internet, o WorkManager espera a rede voltar, mesmo com o app fechado. Cada pedido leva uma chave própria: se a
 * resposta se perder e ele for repetido, o servidor não grava de novo.
 */
object WidgetQueue {
    private const val WORK = "makima_widgets_queue"
    /** Duas falhas seguidas = o problema é a rede ou o servidor, não um item. */
    private const val MAX_FAILURES = 2
    private val one = Mutex()

    @JvmStatic
    fun kick(ctx: Context) {
        if (WidgetStore.actions(ctx).waiting() == 0) return
        val req = OneTimeWorkRequestBuilder<WidgetQueueWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.LINEAR, 30, TimeUnit.SECONDS)
            .build()
        // REPLACE: um toque novo não espera o intervalo de uma falha antiga. O envio em curso termina antes (ver `drain`).
        WorkManager.getInstance(ctx).enqueueUniqueWork(WORK, ExistingWorkPolicy.REPLACE, req)
    }

    /**
     * Esvazia a fila.
     *
     * @return `false` se sobrou algo que vale tentar de novo daqui a pouco.
     */
    suspend fun drain(ctx: Context, stopped: () -> Boolean): Boolean = one.withLock {
        val skip = mutableSetOf<String>() // itens que falharam agora: os outros não ficam presos atrás deles
        var failures = 0
        var late = false
        val stale = mutableSetOf<String>()
        while (!stopped() && failures < MAX_FAILURES) {
            // Marca "já saiu" ANTES de enviar: se o app morrer no meio, o Desfazer sabe que precisa mandar a volta.
            val step = WidgetStore.changeActions(ctx) { log -> log.next(skip)?.also { log.sending(it.action.id) } } ?: break
            // O pedido e a anotação do resultado vão juntos: cancelar entre os dois perderia a resposta.
            val result = withContext(NonCancellable) { WidgetApi.send(ctx, requestFor(step)).also { settle(ctx, step, it) } }
            when {
                result == ApiResult.LoginNeeded -> { WidgetUpdater.redrawAll(ctx); return true } // segue quando o app for aberto
                result == ApiResult.Offline || result.isBusy() -> { skip += step.action.item; failures++ }
                else -> {
                    failures = 0
                    val old = System.currentTimeMillis() - step.action.at > WidgetAction.UNDO_WINDOW_MS
                    late = late || old
                    // Quem responde é que sabe a continuação: o número do foco, o episódio seguinte, a próxima sugestão.
                    if (result is ApiResult.Ok) sourcesAfter(step.action.kind).let { stale += it }
                    if (step.action.kind in ActionKind.FOCUS) FocusNotice.sync(ctx) // o aviso fixo e o alarme seguem a hora do servidor
                    // No caminho feliz a tela já está certa. Só redesenha o que mudou: uma recusa ou o fim da espera.
                    if (result is ApiResult.Rejected || old) WidgetUpdater.redrawFor(ctx, step.action)
                }
            }
        }
        // O que ficou esperando internet já passou do prazo do Desfazer: busca o estado novo (a próxima da repetição, por exemplo).
        if (late) WidgetUpdater.refreshSoon(ctx) else if (stale.isNotEmpty()) WidgetUpdater.refreshSources(ctx, stale)
        WidgetStore.actions(ctx).waiting() == 0
    }

    private fun settle(ctx: Context, step: SendStep, r: ApiResult) {
        val now = System.currentTimeMillis()
        when {
            r is ApiResult.Ok -> WidgetStore.changeActions(ctx) { it.accepted(step, now, r.json.optJSONObject("undo")?.toString()) }
            r is ApiResult.Rejected && !r.isBusy() -> {
                WidgetStore.changeActions(ctx) { it.refused(step, r.code, r.message, now) }
                if (!step.undo) WidgetStore.keepText(ctx, step.action)
            }
        }
    }

    /** Fontes que mudam no servidor de um jeito que a tela não consegue adivinhar. */
    private fun sourcesAfter(kind: String): Set<String> = when (kind) {
        ActionKind.TASK, in ActionKind.FOCUS -> setOf(SourceKey.KIND_NOW)
        ActionKind.EPISODE -> setOf(SourceKey.KIND_CONTINUE)
        ActionKind.CAPTURE -> setOf(SourceKey.KIND_TASKS, SourceKey.KIND_AGENDA, SourceKey.KIND_NAMI, SourceKey.KIND_NOW)
        else -> emptySet()
    }

    /** "Agora não" do servidor (demorou ou muitos pedidos): não é recusa, é para tentar depois. */
    private fun ApiResult.isBusy() = this is ApiResult.Rejected && (code == 408 || code == 429)
}

class WidgetQueueWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result = if (WidgetQueue.drain(applicationContext) { isStopped }) Result.success() else Result.retry()
}
