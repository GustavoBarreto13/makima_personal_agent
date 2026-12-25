package br.com.gustavo.makima

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Manda para o servidor uma resposta que não precisa de resultado na tela ("Ainda não").
 *
 * O aviso fecha na hora, com ou sem internet. O WorkManager guarda a resposta e envia quando houver rede, mesmo que o
 * celular reinicie. Repetir é seguro: o servidor anota uma vez só.
 */
class PushReplyWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val token = inputData.getString("token") ?: return Result.failure()
        val action = inputData.getString("action") ?: return Result.failure()
        val code = withContext(Dispatchers.IO) { runCatching { PushActionReceiver.enviar(token, action).status }.getOrNull() }
        return if (replyShouldRetry(code)) Result.retry() else Result.success()
    }

    companion object {
        @JvmStatic
        fun enqueue(ctx: Context, token: String, action: String) {
            val req = OneTimeWorkRequestBuilder<PushReplyWorker>()
                .setInputData(workDataOf("token" to token, "action" to action))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.LINEAR, 30, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(ctx).enqueue(req)
        }
    }
}

/** Vale tentar de novo? Sem rede (`null`), servidor ocupado ou fora do ar, sim. Recusa de verdade não muda insistindo. */
fun replyShouldRetry(code: Int?): Boolean = code == null || code == 408 || code == 429 || code >= 500
