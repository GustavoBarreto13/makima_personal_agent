package br.com.gustavo.makima.bank

import android.app.Notification
import android.content.ComponentName
import android.content.Context
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.app.NotificationManagerCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import br.com.gustavo.makima.widgets.ApiResult
import br.com.gustavo.makima.widgets.WidgetApi
import kotlinx.coroutines.delay
import java.util.concurrent.TimeUnit

/** Estado do leitor no aparelho: ligado ou não, e a fila do que falta enviar. Arquivo privado do app. */
object BankStore {
    private const val FILE = "makima_bank_reader"
    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun isOn(ctx: Context): Boolean = prefs(ctx).getBoolean("on", false)

    /** Desligar apaga também o que esperava envio. */
    @Synchronized
    fun setOn(ctx: Context, on: Boolean) {
        val e = prefs(ctx).edit().putBoolean("on", on)
        if (!on) e.remove("queue")
        e.commit()
    }

    fun lastSentAt(ctx: Context): Long = prefs(ctx).getLong("last_sent_at", 0)
    fun markSent(ctx: Context) = prefs(ctx).edit().putLong("last_sent_at", System.currentTimeMillis()).apply()

    fun pending(ctx: Context): Int = read(ctx).size
    fun next(ctx: Context) = read(ctx).peek()
    fun refused(ctx: Context): List<Pair<String, String>> = read(ctx).refusedItems()
    fun dismissRefused(ctx: Context, id: String) = change(ctx) { it.dismissRefused(id) }
    fun restoreRefused(ctx: Context, id: String) = change(ctx) { it.restoreRefused(id) }

    @Synchronized
    private fun read(ctx: Context) = BankQueue(prefs(ctx).getString("queue", null))

    /** Muda a fila e grava na hora (`commit`): se o Android matar o app em seguida, a compra já está salva. */
    @Synchronized
    fun <T> change(ctx: Context, block: (BankQueue) -> T): T {
        val q = BankQueue(prefs(ctx).getString("queue", null))
        return block(q).also { prefs(ctx).edit().putString("queue", q.toJson()).commit() }
    }

    /** A permissão REAL no Android, não o que o app acha: ela pode ser tirada nas configurações a qualquer hora. */
    fun hasPermission(ctx: Context): Boolean = ctx.packageName in NotificationManagerCompat.getEnabledListenerPackages(ctx)
}

/**
 * Recebe do Android as notificações do aparelho e fica só com as dos bancos da lista [BANK_APPS].
 *
 * Substitui o MacroDroid. O pacote é conferido ANTES de abrir o conteúdo; o que não é da lista não é lido, guardado nem
 * registrado em log.
 */
class BankNotificationListener : NotificationListenerService() {

    /** Ligou, ou o Android religou o serviço: pega as do banco que ainda estão na tela e chegaram nesse intervalo. */
    override fun onListenerConnected() {
        if (!BankStore.isOn(this)) return
        runCatching { activeNotifications }.getOrNull()?.sortedBy { it.postTime }?.forEach(::keep)
        BankSender.kick(this)
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn != null && BankStore.isOn(this) && keep(sbn)) BankSender.kick(this)
    }

    private fun keep(sbn: StatusBarNotification): Boolean {
        if (sbn.packageName !in BANK_APPS) return false
        val n = sbn.notification ?: return false
        // O "resumo do grupo" repete o texto das notificações que ele junta.
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return false
        val x = n.extras ?: return false
        val (title, text) = pickText(
            sbn.packageName,
            x.getCharSequence(Notification.EXTRA_TITLE)?.toString(),
            x.getCharSequence(Notification.EXTRA_TEXT)?.toString(),
            x.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString(),
        ) ?: return false
        return BankStore.change(this) { it.add(sbn.key, sbn.packageName, title, text, sbn.postTime) }
    }

    companion object {
        fun component(ctx: Context) = ComponentName(ctx, BankNotificationListener::class.java)
    }
}

/** Envia a fila em ordem, um por vez. Sem internet, o WorkManager espera a rede voltar, mesmo com o app fechado. */
object BankSender {
    private const val WORK = "makima_bank_queue"

    @JvmStatic
    fun kick(ctx: Context) {
        if (!BankStore.isOn(ctx) || BankStore.pending(ctx) == 0) return
        val req = OneTimeWorkRequestBuilder<BankSendWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            // Linear: a espera cresce devagar, para a compra não ficar horas parada depois de uma falha curta.
            .setBackoffCriteria(BackoffPolicy.LINEAR, 30, TimeUnit.SECONDS)
            .build()
        // APPEND: uma compra nova espera a vez em vez de cortar o envio que está em curso.
        WorkManager.getInstance(ctx).enqueueUniqueWork(WORK, ExistingWorkPolicy.APPEND_OR_REPLACE, req)
    }
}

class BankSendWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val ctx = applicationContext
        while (!isStopped && BankStore.isOn(ctx)) {
            val item = BankStore.next(ctx) ?: return Result.success()
            val code = when (val r = WidgetApi.post(ctx, "/api/widgets/bank-notifications", item)) {
                is ApiResult.Ok -> 202
                is ApiResult.Rejected -> r.code
                ApiResult.LoginNeeded -> 401
                ApiResult.Offline -> null
            }
            when (afterSend(code)) {
                SendResult.REMOVE -> { BankStore.change(ctx) { it.done(item.getString("id")) }; BankStore.markSent(ctx) }
                // Sai da fila para não travar as próximas, mas fica guardado e aparece na tela Avisos.
                SendResult.REFUSE -> BankStore.change(ctx) { it.refuse(item.getString("id")) }
                // Muitas de uma vez (voltou a internet): espera o minuto virar e continua de onde parou.
                SendResult.SLOW_DOWN -> delay(61_000)
                SendResult.RETRY_LATER -> return Result.retry()
                // Sem sessão, insistir gasta bateria à toa: a fila fica guardada e segue quando o app for aberto.
                SendResult.WAIT_LOGIN -> return Result.success()
            }
        }
        // Interrompido pelo Android com compras ainda na fila: volta depois.
        return if (isStopped) Result.retry() else Result.success()
    }
}
