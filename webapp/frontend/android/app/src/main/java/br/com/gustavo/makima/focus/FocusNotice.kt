package br.com.gustavo.makima.focus

import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import br.com.gustavo.makima.R
import br.com.gustavo.makima.lock.LockStore
import br.com.gustavo.makima.widgets.ActionKind
import br.com.gustavo.makima.widgets.ApiResult
import br.com.gustavo.makima.widgets.WidgetApi
import br.com.gustavo.makima.widgets.WidgetStore
import br.com.gustavo.makima.widgets.WidgetTap
import br.com.gustavo.makima.widgets.clockLabel
import br.com.gustavo.makima.widgets.instantMs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONObject

/**
 * O foco em andamento, guardado no aparelho para o aviso fixo e o alarme do fim (spec 100, US2).
 *
 * @property endsAt Quando acaba, se continuar correndo.
 * @property pausedAt Quando parou. Pausado, o que falta é `endsAt - pausedAt`.
 */
data class FocusState(val id: Int, val taskId: Int, val title: String, val endsAt: Long, val pausedAt: Long? = null, val private: Boolean = false) {
    /** Quanto falta agora, sem ficar negativo. */
    fun left(now: Long): Long = maxOf(0, endsAt - (pausedAt ?: now))

    fun pause(now: Long) = if (pausedAt == null) copy(pausedAt = minOf(now, endsAt)) else this
    /** Retomar empurra o fim pelo tempo que ficou parado. */
    fun resume(now: Long) = pausedAt?.let { copy(endsAt = endsAt + (now - it), pausedAt = null) } ?: this
    /** Mais tempo, contado de agora. Nunca encurta: com 10 minutos pela frente, pedir 5 mantém os 10. */
    fun extend(now: Long, minutes: Int = MORE) = resume(now).let { it.copy(endsAt = maxOf(it.endsAt, now + minutes * 60_000L)) }

    fun toJson(): JSONObject = JSONObject().put("id", id).put("task_id", taskId).put("title", title).put("ends", endsAt).put("paused", pausedAt ?: JSONObject.NULL).put("private", private)

    companion object {
        const val MORE = 5

        fun from(o: JSONObject) = FocusState(o.getInt("id"), o.optInt("task_id"), o.optString("title", "Foco"), o.getLong("ends"), if (o.isNull("paused")) null else o.getLong("paused"), o.optBoolean("private"))

        /** O formato do servidor (`GET /api/widgets/focus`), ou nulo se não há foco. */
        fun fromServer(o: JSONObject?): FocusState? {
            val ends = instantMs(o?.optString("ends_at").orEmpty()) ?: return null
            return FocusState(o!!.optInt("id"), o.optInt("task_id"), o.optString("title").ifBlank { "Foco" }, ends, if (o.isNull("paused_at")) null else instantMs(o.optString("paused_at")), o.optBoolean("private"))
        }
    }
}

/**
 * O aviso fixo do foco. É silencioso e o próprio Android conta o tempo: não há serviço rodando nem pergunta ao servidor.
 * O fim toca pelo alarme do aparelho, então funciona com o app fechado e sem internet (FR-010 a FR-012).
 */
object FocusNotice {
    private const val FILE = "makima_focus"
    private const val RUNNING = "foco"
    private const val ENDED = "foco_fim"
    private const val ID = 1_900_000_001
    private const val ID_DONE = 1_900_000_002
    private const val SYNC = "makima_focus_sync"
    private const val UNDO_MS = 60_000L

    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun current(ctx: Context): FocusState? = prefs(ctx).getString("state", null)?.let { runCatching { FocusState.from(JSONObject(it)) }.getOrNull() }

    // ── Mostrar e tirar ───────────────────────────────────────────────────────────────────────────────

    /** Mostra ou corrige o aviso. Chamar duas vezes com o mesmo foco não muda nada na tela. */
    fun show(ctx: Context, f: FocusState) {
        prefs(ctx).edit().putString("state", f.toJson().toString()).commit()
        alarm(ctx, f)
        draw(ctx, f)
    }

    fun clear(ctx: Context) {
        if (current(ctx) == null) return
        prefs(ctx).edit().remove("state").commit()
        ctx.getSystemService(AlarmManager::class.java).cancel(broadcast(ctx, "end"))
        NotificationManagerCompat.from(ctx).cancel(ID)
    }

    /** Proteção mudou, o celular reiniciou ou o app foi atualizado: refaz o aviso e o alarme. */
    fun redraw(ctx: Context) { current(ctx)?.let { show(ctx, it) } }

    /** O servidor avisou que o foco mudou em algum lugar. Sem título na mensagem: se for um foco novo, busca o nome. */
    @JvmStatic
    fun changed(ctx: Context, state: String?, session: String?, endsAt: String?) {
        val now = current(ctx)
        val same = now != null && (now.id == session?.toIntOrNull() || now.id == 0)
        when {
            state == "ended" -> if (same) clear(ctx)
            same && state == "running" -> instantMs(endsAt.orEmpty())?.let { show(ctx, now!!.copy(id = session!!.toInt(), endsAt = it, pausedAt = null)) } ?: sync(ctx)
            else -> sync(ctx) // pausado em outro lugar ou foco novo: a hora certa e o nome estão no servidor
        }
    }

    /** Começou pelo botão "Focar" de um aviso: o nome já está na tela, não precisa buscar. */
    @JvmStatic
    fun started(ctx: Context, id: Int, taskId: Int, title: String, endsAt: String?) {
        instantMs(endsAt.orEmpty())?.let { show(ctx, FocusState(id, taskId, title, it)) }
    }

    /** Pergunta ao servidor como está o foco. */
    @JvmStatic
    fun sync(ctx: Context) {
        WorkManager.getInstance(ctx).enqueueUniqueWork(SYNC, ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<FocusSyncWorker>().build())
    }

    // ── Desenho ───────────────────────────────────────────────────────────────────────────────────────

    /** Área protegida ou tarefa particular: o aviso conta o tempo sem dizer de quê. */
    private fun name(ctx: Context, f: FocusState) = if (f.private || LockStore.isProtected(ctx, "kaguya")) "Foco" else f.title

    @SuppressLint("MissingPermission") // sem a permissão de avisos (Android 13+), o Android só não mostra
    private fun draw(ctx: Context, f: FocusState) {
        val now = System.currentTimeMillis()
        val left = f.left(now)
        if (left == 0L) return finished(ctx, f)
        channel(ctx, RUNNING, "Foco em andamento", NotificationManager.IMPORTANCE_LOW)
        val paused = f.pausedAt != null
        val b = base(ctx, RUNNING).setContentTitle(name(ctx, f)).setOngoing(true).setSilent(true).setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_STOPWATCH)
            .addAction(0, if (paused) "Retomar" else "Pausar", broadcast(ctx, if (paused) "resume" else "pause"))
            .addAction(0, "Concluir", broadcast(ctx, "finish"))
        if (paused) b.setContentText("Pausado. Faltam ${minutes(left)}.").setShowWhen(false)
        // O cronômetro do Android conta para trás até `when`, e se corrige sozinho depois que o celular dorme.
        else b.setContentText("Termina às ${clockLabel(f.endsAt).removePrefix("0")}").setWhen(f.endsAt).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
            // Android 16 ou mais novo: pede o lugar de destaque no topo da tela. Os outros ignoram este campo.
            .addExtras(Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        b.setPublicVersion(base(ctx, RUNNING).setContentTitle("Foco").setContentText(if (paused) "Pausado" else "Em andamento").build())
        NotificationManagerCompat.from(ctx).notify(ID, b.build())
    }

    /** O tempo acabou. Sem cobrança: dá para continuar mais um pouco ou encerrar. */
    @SuppressLint("MissingPermission")
    fun finished(ctx: Context, f: FocusState) {
        channel(ctx, ENDED, "Fim do foco", NotificationManager.IMPORTANCE_HIGH)
        val b = base(ctx, ENDED).setContentTitle("Tempo do foco terminou").setContentText(name(ctx, f)).setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .addAction(0, "Mais ${FocusState.MORE} minutos", broadcast(ctx, "extend"))
            .addAction(0, "Concluir", broadcast(ctx, "finish"))
        b.setPublicVersion(base(ctx, ENDED).setContentTitle("Tempo do foco terminou").build())
        // Mesmo número do aviso fixo: um troca o outro, sem empilhar.
        NotificationManagerCompat.from(ctx).notify(ID, b.build())
    }

    /** "Foco concluído · Desfazer", por um minuto. */
    @SuppressLint("MissingPermission")
    private fun done(ctx: Context, action: String) {
        channel(ctx, RUNNING, "Foco em andamento", NotificationManager.IMPORTANCE_LOW)
        val b = base(ctx, RUNNING).setContentTitle("Foco concluído").setSilent(true).setTimeoutAfter(UNDO_MS).setAutoCancel(true)
            .addAction(0, "Desfazer", broadcast(ctx, "undo", action))
        NotificationManagerCompat.from(ctx).notify(ID_DONE, b.build())
    }

    private fun base(ctx: Context, channel: String): NotificationCompat.Builder = NotificationCompat.Builder(ctx, channel)
        .setSmallIcon(R.drawable.ic_stat_makima).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setContentIntent(open(ctx))

    private fun open(ctx: Context) = PendingIntent.getActivity(
        ctx, ID, Intent(Intent.ACTION_VIEW, Uri.parse("makima://foco")).setPackage(ctx.packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun broadcast(ctx: Context, what: String, action: String? = null): PendingIntent = PendingIntent.getBroadcast(
        ctx, ID, Intent(ctx, FocusReceiver::class.java).setData(Uri.parse("makima-focus://$what/${action.orEmpty()}")),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun channel(ctx: Context, id: String, name: String, importance: Int) {
        if (Build.VERSION.SDK_INT < 26) return
        ctx.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(id, name, importance).apply { if (id == RUNNING) setShowBadge(false) })
    }

    private fun minutes(ms: Long) = ((ms + 59_999) / 60_000).let { if (it == 1L) "1 minuto" else "$it minutos" }

    // ── Alarme do fim ─────────────────────────────────────────────────────────────────────────────────

    private fun alarm(ctx: Context, f: FocusState) {
        val m = ctx.getSystemService(AlarmManager::class.java)
        val end = broadcast(ctx, "end")
        m.cancel(end)
        if (f.pausedAt != null || f.endsAt <= System.currentTimeMillis()) return
        // Sem a permissão de alarme exato, o Android pode atrasar alguns minutos: ainda avisa.
        if (Build.VERSION.SDK_INT < 31 || m.canScheduleExactAlarms()) m.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, f.endsAt, end)
        else m.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, f.endsAt, end)
    }

    // ── Toques ────────────────────────────────────────────────────────────────────────────────────────

    /** Um botão do aviso: a tela muda na hora e o servidor fica sabendo pela mesma fila dos widgets, com ou sem internet. */
    suspend fun tap(ctx: Context, what: String, action: String) {
        val now = System.currentTimeMillis()
        if (what == "undo") {
            NotificationManagerCompat.from(ctx).cancel(ID_DONE)
            WidgetTap.undo(ctx, action)
            prefs(ctx).getString("last", null)?.let { show(ctx, FocusState.from(JSONObject(it))) }
            return
        }
        val f = current(ctx) ?: return
        when (what) {
            "end" -> finished(ctx, f)
            "pause" -> { show(ctx, f.pause(now)); WidgetTap.act(ctx, ActionKind.FOCUS_PAUSE, f.id, "") }
            "resume" -> { show(ctx, f.resume(now)); WidgetTap.act(ctx, ActionKind.FOCUS_RESUME, f.id, "") }
            "extend" -> { show(ctx, f.extend(now)); WidgetTap.act(ctx, ActionKind.FOCUS_EXTEND, f.id, "") }
            "finish" -> {
                prefs(ctx).edit().putString("last", f.toJson().toString()).commit()
                clear(ctx)
                val a = WidgetTap.act(ctx, ActionKind.FOCUS_FINISH, f.id, "", JSONObject().put("task_id", f.taskId).put("title", if (f.private) "" else f.title))
                if (a != null) done(ctx, a.id)
            }
        }
    }
}

/** Recebe os botões do aviso, o alarme do fim e o reinício do celular (que apaga os alarmes). */
class FocusReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val app = ctx.applicationContext
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val link = intent.data
                if (link?.scheme == "makima-focus") FocusNotice.tap(app, link.host.orEmpty(), link.path.orEmpty().trim('/'))
                else { FocusNotice.redraw(app); br.com.gustavo.makima.Shortcuts.publish(app) }
            } finally { pending.finish() }
        }
    }
}

class FocusSyncWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        // Um toque daqui ainda não chegou ao servidor: o que ele responderia já está velho. A fila chama de novo depois de enviar.
        if (WidgetStore.actions(applicationContext).all.any { it.waiting && it.kind in ActionKind.FOCUS }) return Result.success()
        when (val r = WidgetApi.get(applicationContext, "/api/widgets/focus")) {
            is ApiResult.Ok -> FocusState.fromServer(r.json.optJSONObject("focus"))?.let { FocusNotice.show(applicationContext, it) } ?: FocusNotice.clear(applicationContext)
            ApiResult.Offline -> return if (runAttemptCount < 5) Result.retry() else Result.failure()
            else -> Unit
        }
        return Result.success()
    }
}
