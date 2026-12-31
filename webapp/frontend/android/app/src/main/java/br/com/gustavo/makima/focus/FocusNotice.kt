package br.com.gustavo.makima.focus

import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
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
 * @property breakEndsAt Quando a pausa que vem depois acaba. Nulo = sem pausa.
 * @property pausedAt Quando parou. Pausado, o que falta é `endsAt - pausedAt`.
 * @property minutes Minutos planejados, para o tamanho da árvore na tela travada. 0 = ainda não se sabe.
 * @property countUp Cronômetro: conta para cima, sem som no fim. Aqui, `endsAt` é só o limite de 12 horas.
 */
data class FocusState(val id: Int, val taskId: Int, val title: String, val endsAt: Long, val pausedAt: Long? = null, val private: Boolean = false, val breakEndsAt: Long? = null, val minutes: Int = 0, val countUp: Boolean = false) {
    /** Quanto falta agora, sem ficar negativo. */
    fun left(now: Long): Long = maxOf(0, endsAt - (pausedAt ?: now))

    /** Quando o cronômetro começou, já sem contar o tempo pausado. */
    val since: Long get() = endsAt - minutes * 60_000L

    /** Muda a hora do fim. A pausa vem logo depois, então o fim dela anda junto. */
    fun until(ends: Long) = copy(endsAt = ends, breakEndsAt = breakEndsAt?.plus(ends - endsAt))

    fun pause(now: Long) = if (pausedAt == null) copy(pausedAt = minOf(now, endsAt)) else this
    /** Retomar empurra o fim pelo tempo que ficou parado. */
    fun resume(now: Long) = pausedAt?.let { until(endsAt + (now - it)).copy(pausedAt = null) } ?: this
    /** Mais tempo, contado de agora. Nunca encurta: com 10 minutos pela frente, pedir 5 mantém os 10. */
    fun extend(now: Long, minutes: Int = MORE) = resume(now).let { it.until(maxOf(it.endsAt, now + minutes * 60_000L)) }

    fun toJson(): JSONObject = JSONObject().put("id", id).put("task_id", taskId).put("title", title).put("ends", endsAt).put("paused", pausedAt ?: JSONObject.NULL).put("private", private).put("break_ends", breakEndsAt ?: JSONObject.NULL).put("minutes", minutes).put("count_up", countUp)

    companion object {
        const val MORE = 5

        fun from(o: JSONObject) = FocusState(o.getInt("id"), o.optInt("task_id"), o.optString("title", "Foco"), o.getLong("ends"), if (o.isNull("paused")) null else o.getLong("paused"), o.optBoolean("private"), if (o.isNull("break_ends")) null else o.getLong("break_ends"), o.optInt("minutes"), o.optBoolean("count_up"))

        /** O formato do servidor (`GET /api/widgets/focus`), ou nulo se não há foco. */
        fun fromServer(o: JSONObject?): FocusState? {
            val ends = instantMs(o?.optString("ends_at").orEmpty()) ?: return null
            return FocusState(o!!.optInt("id"), o.optInt("task_id"), o.optString("title").ifBlank { "Foco" }, ends, if (o.isNull("paused_at")) null else instantMs(o.optString("paused_at")), o.optBoolean("private"), instantMs(o.optString("break_ends_at")), o.optInt("minutes"), o.optBoolean("count_up"))
        }
    }
}

/**
 * O aviso fixo do foco. É silencioso e o próprio Android conta o tempo: não há serviço rodando nem pergunta ao servidor.
 * Os fins do foco e da pausa tocam pelo alarme do aparelho, então funcionam com o app fechado e sem internet (FR-010 a
 * FR-012). Cada um tem seu canal, para a pessoa trocar o som de um sem mexer no outro (spec 111).
 */
object FocusNotice {
    private const val FILE = "makima_focus"
    private const val RUNNING = "foco"
    /** O Android não deixa trocar o som de um canal que já existe: por isso estes são novos, e o antigo é apagado. */
    private const val ENDED = "foco_sinal"
    private const val BREAK_ENDED = "pausa_sinal"
    private const val OLD_ENDED = "foco_fim"
    private const val ID = 1_900_000_001
    private const val ID_DONE = 1_900_000_002
    /** Números próprios: trocar o aviso fixo por um que toca, com o mesmo número, sairia sem som. */
    private const val ID_ENDED = 1_900_000_003
    private const val ID_BREAK = 1_900_000_004
    /** "Volte para salvar sua árvore", da trava do foco (spec 112). */
    const val ID_BACK = 1_900_000_005
    private const val BACK = "foco_volta"
    /** Celular desligado na hora do fim: passado este tempo, o aviso aparece sem tocar. */
    private const val LATE_MS = 10 * 60_000L
    private const val SYNC = "makima_focus_sync"
    private const val UNDO_MS = 60_000L
    /** O servidor aceita voltar a um foco parado há até 10 minutos. */
    private const val UNDO_LEFT_MS = 9 * 60_000L

    internal fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun current(ctx: Context): FocusState? = prefs(ctx).getString("state", null)?.let { runCatching { FocusState.from(JSONObject(it)) }.getOrNull() }

    // ── Mostrar e tirar ───────────────────────────────────────────────────────────────────────────────

    /** Mostra ou corrige o aviso. Chamar duas vezes com o mesmo foco não muda nada na tela. */
    fun show(ctx: Context, f: FocusState) {
        prefs(ctx).edit().putString("state", f.toJson().toString()).commit()
        alarm(ctx, f)
        draw(ctx, f)
        FocusLock.follow(ctx)
    }

    fun clear(ctx: Context) {
        if (current(ctx) == null) return
        prefs(ctx).edit().remove("state").commit()
        val alarms = ctx.getSystemService(AlarmManager::class.java)
        for (what in listOf("end", "break", "check")) alarms.cancel(broadcast(ctx, what))
        // O "A pausa acabou" fica: quando ela acaba, o servidor encerra a sessão e chega aqui.
        for (id in listOf(ID, ID_ENDED)) NotificationManagerCompat.from(ctx).cancel(id)
        FocusLock.follow(ctx)
    }

    /** Arco-íris ou uma cor só, no disco do widget. */
    fun rainbow(ctx: Context): Boolean = prefs(ctx).getBoolean("rainbow", true)
    fun setRainbow(ctx: Context, on: Boolean) = prefs(ctx).edit().putBoolean("rainbow", on).commit()

    /** A tela do Android em que se troca o som de um dos fins. */
    fun soundSettings(ctx: Context, pause: Boolean): Intent {
        channels(ctx)
        if (Build.VERSION.SDK_INT < 26) return Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}"))
        return Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName)
            .putExtra(Settings.EXTRA_CHANNEL_ID, if (pause) BREAK_ENDED else ENDED)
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
            same && state == "running" -> instantMs(endsAt.orEmpty())?.let { show(ctx, now!!.until(it).copy(id = session!!.toInt(), pausedAt = null)) } ?: sync(ctx)
            else -> sync(ctx) // pausado em outro lugar ou foco novo: a hora certa e o nome estão no servidor
        }
    }

    /** Começou pelo botão "Focar" de um aviso: o nome já está na tela, não precisa buscar. */
    @JvmStatic
    fun started(ctx: Context, id: Int, taskId: Int, title: String, endsAt: String?) {
        instantMs(endsAt.orEmpty())?.let { show(ctx, FocusState(id, taskId, title, it)) }
        sync(ctx) // a hora em que a pausa acaba só o servidor sabe
    }

    /** Pergunta ao servidor como está o foco. */
    @JvmStatic
    fun sync(ctx: Context) {
        WorkManager.getInstance(ctx).enqueueUniqueWork(SYNC, ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<FocusSyncWorker>().build())
    }

    // ── Desenho ───────────────────────────────────────────────────────────────────────────────────────

    /** Área protegida ou tarefa particular: o aviso conta o tempo sem dizer de quê. */
    fun name(ctx: Context, f: FocusState) = if (f.private || LockStore.isProtected(ctx, "kaguya")) "Foco" else f.title

    @SuppressLint("MissingPermission") // sem a permissão de avisos (Android 13+), o Android só não mostra
    private fun draw(ctx: Context, f: FocusState) {
        val now = System.currentTimeMillis()
        val left = f.left(now)
        if (left == 0L) {
            // Cronômetro esquecido por 12 horas: some sem tocar. O servidor o descarta.
            if (f.countUp) NotificationManagerCompat.from(ctx).cancel(ID) else finished(ctx, f)
            return
        }
        for (id in listOf(ID_ENDED, ID_BREAK)) NotificationManagerCompat.from(ctx).cancel(id) // voltou a correr
        channel(ctx, RUNNING, "Foco em andamento", NotificationManager.IMPORTANCE_LOW)
        val paused = f.pausedAt != null
        val b = base(ctx, RUNNING).setContentTitle(name(ctx, f)).setOngoing(true).setSilent(true).setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_STOPWATCH)
            .addAction(0, if (paused) "Retomar" else "Pausar", broadcast(ctx, if (paused) "resume" else "pause"))
            .addAction(0, "Concluir", broadcast(ctx, "finish"))
        if (paused) b.setContentText(if (f.countUp) "Pausado com ${passed(f.pausedAt!! - f.since)}." else "Pausado. Faltam ${minutes(left)}.").setShowWhen(false)
        // O cronômetro conta para cima, a partir da hora em que começou.
        else if (f.countUp) b.setContentText("Contando desde as ${clockLabel(f.since).removePrefix("0")}").setWhen(f.since).setShowWhen(true).setUsesChronometer(true)
        // O cronômetro do Android conta para trás até `when`, e se corrige sozinho depois que o celular dorme.
        else b.setContentText("Termina às ${clockLabel(f.endsAt).removePrefix("0")}").setWhen(f.endsAt).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
            // Android 16 ou mais novo: pede o lugar de destaque no topo da tela. Os outros ignoram este campo.
            .addExtras(Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        b.setPublicVersion(base(ctx, RUNNING).setContentTitle("Foco").setContentText(if (paused) "Pausado" else "Em andamento").build())
        NotificationManagerCompat.from(ctx).notify(ID, b.build())
    }

    /** O tempo acabou. Sem cobrança: dá para continuar mais um pouco ou encerrar. */
    fun finished(ctx: Context, f: FocusState) {
        NotificationManagerCompat.from(ctx).cancel(ID)
        val pause = f.breakEndsAt?.takeIf { it > System.currentTimeMillis() }?.let { "Pausa até ${clockLabel(it).removePrefix("0")}" }
        ring(ctx, ENDED, ID_ENDED, f.endsAt, "O foco acabou", listOfNotNull(name(ctx, f).takeIf { it != "Foco" }, pause).joinToString(" · ")) {
            addAction(0, "Mais ${FocusState.MORE} minutos", broadcast(ctx, "extend")).addAction(0, "Concluir", broadcast(ctx, "finish"))
        }
    }

    /** Aviso que toca. O mesmo fim toca uma vez só: depois disso, só corrige o texto do aviso que ainda estiver na tela. */
    @SuppressLint("MissingPermission")
    private fun ring(ctx: Context, channel: String, id: Int, at: Long, title: String, text: String, more: NotificationCompat.Builder.() -> Unit = {}) {
        channels(ctx)
        // A hora do servidor pode diferir em alguns segundos da que estava aqui: é o mesmo fim.
        val rang = kotlin.math.abs(prefs(ctx).getLong("rang_$channel", 0) - at) < 60_000
        if (rang && ctx.getSystemService(NotificationManager::class.java).activeNotifications.none { it.id == id }) return
        prefs(ctx).edit().putLong("rang_$channel", at).commit()
        val b = base(ctx, channel).setContentTitle(title).setContentText(text).setOnlyAlertOnce(true).setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH).setSound(sound(ctx, channel)) // estes dois só valem até o Android 7
            .setCategory(NotificationCompat.CATEGORY_ALARM).setSilent(System.currentTimeMillis() - at > LATE_MS).apply(more)
        b.setPublicVersion(base(ctx, channel).setContentTitle(title).build())
        NotificationManagerCompat.from(ctx).notify(id, b.build())
    }

    /** "Foco concluído · Desfazer", por um minuto. Quem saiu do app com a trava ligada tem mais tempo para decidir. */
    @SuppressLint("MissingPermission")
    private fun done(ctx: Context, action: String, left: Boolean = false, took: String? = null) {
        channel(ctx, RUNNING, "Foco em andamento", NotificationManager.IMPORTANCE_LOW)
        val b = base(ctx, RUNNING).setContentTitle(if (left) "O foco parou aqui" else took?.let { "Levou $it" } ?: "Foco concluído").setSilent(true).setTimeoutAfter(if (left) UNDO_LEFT_MS else UNDO_MS).setAutoCancel(true)
            .setContentText(if (left) "Desfazer traz a árvore de volta de onde parou." else null)
            .addAction(0, "Desfazer", broadcast(ctx, "undo", action))
        NotificationManagerCompat.from(ctx).notify(ID_DONE, b.build())
    }

    /** Saiu do app com a trava ligada: conta os segundos para voltar. Aparece por cima, treme e não toca. */
    @SuppressLint("MissingPermission")
    fun comeBack(ctx: Context, by: Long) {
        channel(ctx, BACK, "Voltar ao foco travado", NotificationManager.IMPORTANCE_HIGH)
        val b = base(ctx, BACK).setContentTitle("Volte para salvar sua árvore").setContentText("Você tem 15 segundos. Toque aqui para voltar.")
            .setPriority(NotificationCompat.PRIORITY_HIGH).setCategory(NotificationCompat.CATEGORY_ALARM).setOngoing(true).setVibrate(longArrayOf(0, 200, 120, 200))
            .setWhen(by).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true).setTimeoutAfter(maxOf(1, by - System.currentTimeMillis()))
        NotificationManagerCompat.from(ctx).notify(ID_BACK, b.build())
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
        ctx.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(id, name, importance).apply {
            if (id == RUNNING) setShowBadge(false)
            if (id == BACK) { setSound(null, null); enableVibration(true); vibrationPattern = longArrayOf(0, 200, 120, 200) }
        })
    }

    /** O sinal de escola, dentro do app. Pelo nome, porque o número do recurso muda a cada versão. */
    private fun sound(ctx: Context, channel: String): Uri =
        Uri.parse("android.resource://${ctx.packageName}/raw/${if (channel == BREAK_ENDED) "sinal_pausa" else "sinal_foco"}")

    /** Os dois canais que tocam. Criar de novo não muda o som que a pessoa escolheu. No silencioso, eles não tocam. */
    private fun channels(ctx: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val m = ctx.getSystemService(NotificationManager::class.java)
        m.deleteNotificationChannel(OLD_ENDED)
        val use = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
        for ((id, name) in listOf(ENDED to "Fim do foco", BREAK_ENDED to "Fim da pausa"))
            m.createNotificationChannel(NotificationChannel(id, name, NotificationManager.IMPORTANCE_HIGH).apply { setSound(sound(ctx, id), use) })
    }

    private fun minutes(ms: Long) = ((ms + 59_999) / 60_000).let { if (it == 1L) "1 minuto" else "$it minutos" }

    /** O que já passou, em minutos cheios, como no site: 12 min e 40 s ainda são 12. */
    private fun passed(ms: Long) = if (ms < 60_000) "menos de 1 minuto" else minutes(ms - 59_999)

    // ── Alarmes dos fins ─────────────────────────────────────────────────────────────────────────────────

    private fun alarm(ctx: Context, f: FocusState) {
        for ((what, at) in listOf("end" to f.endsAt, "break" to f.breakEndsAt)) {
            cancelWake(ctx, what)
            if (at != null && !f.countUp && f.pausedAt == null && at > System.currentTimeMillis()) wakeAt(ctx, what, at)
        }
    }

    /** Chama [tap] com `what` nesta hora, mesmo com o app fechado. */
    fun wakeAt(ctx: Context, what: String, at: Long) {
        val m = ctx.getSystemService(AlarmManager::class.java)
        val call = broadcast(ctx, what)
        // Sem a permissão de alarme exato, o Android pode atrasar alguns minutos: ainda avisa.
        if (Build.VERSION.SDK_INT < 31 || m.canScheduleExactAlarms()) m.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, call)
        else m.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, call)
    }

    fun cancelWake(ctx: Context, what: String) = ctx.getSystemService(AlarmManager::class.java).cancel(broadcast(ctx, what))

    // ── Toques ────────────────────────────────────────────────────────────────────────────────────────

    /** Um botão do aviso: a tela muda na hora e o servidor fica sabendo pela mesma fila dos widgets, com ou sem internet. */
    suspend fun tap(ctx: Context, what: String, action: String) {
        val now = System.currentTimeMillis()
        if (what == "undo") {
            NotificationManagerCompat.from(ctx).cancel(ID_DONE)
            WidgetTap.undo(ctx, action)
            // Volta de onde parou: o tempo em que ficou encerrado não conta, como numa pausa.
            val at = prefs(ctx).getLong("last_at", now)
            prefs(ctx).getString("last", null)?.let { s -> show(ctx, FocusState.from(JSONObject(s)).resume(at).let { it.until(it.endsAt + now - at) }) }
            FocusLock.seen(ctx)
            FocusLock.check(ctx) // desfez de fora do app: mais 15 segundos para voltar a ele
            sync(ctx)
            return
        }
        if (what == "away") return FocusLock.expired(ctx)
        if (what == "check") return FocusLock.check(ctx)
        val f = current(ctx) ?: return
        when (what) {
            "end" -> { finished(ctx, f); FocusLock.follow(ctx) }
            "break" -> ring(ctx, BREAK_ENDED, ID_BREAK, f.breakEndsAt ?: now, "A pausa acabou", "Quando quiser, é só voltar.")
            "pause" -> { show(ctx, f.pause(now)); WidgetTap.act(ctx, ActionKind.FOCUS_PAUSE, f.id, "") }
            "resume" -> { show(ctx, f.resume(now)); WidgetTap.act(ctx, ActionKind.FOCUS_RESUME, f.id, ""); FocusLock.check(ctx) }
            "extend" -> { show(ctx, f.extend(now)); WidgetTap.act(ctx, ActionKind.FOCUS_EXTEND, f.id, ""); FocusLock.check(ctx) }
            "finish" -> stop(ctx, f, ActionKind.FOCUS_FINISH)
        }
    }

    /** Encerra o foco e oferece Desfazer. Devolve o número do toque, ou nulo se era o mesmo toque de novo. */
    private suspend fun stop(ctx: Context, f: FocusState, kind: String): String? {
        prefs(ctx).edit().putString("last", f.toJson().toString()).putLong("last_at", System.currentTimeMillis()).commit()
        clear(ctx)
        val a = WidgetTap.act(ctx, kind, f.id, "", JSONObject().put("task_id", f.taskId).put("title", if (f.private) "" else f.title)) ?: return null
        // O cronômetro existe para dizer isto: quanto tempo levou.
        val took = if (f.countUp) passed((f.pausedAt ?: System.currentTimeMillis()) - f.since) else null
        done(ctx, a.id, left = kind == ActionKind.FOCUS_LEAVE, took = took)
        return a.id
    }

    /** Saiu do app com a trava ligada e não voltou (spec 112). */
    suspend fun leave(ctx: Context): String? = current(ctx)?.takeIf { it.pausedAt == null }?.let { stop(ctx, it, ActionKind.FOCUS_LEAVE) }
}

/** Recebe os botões do aviso, os alarmes dos fins e o reinício do celular (que apaga os alarmes). */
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
            is ApiResult.Ok -> {
                FocusState.fromServer(r.json.optJSONObject("focus"))?.let { FocusNotice.show(applicationContext, it) } ?: FocusNotice.clear(applicationContext)
                FocusLock.onChange?.invoke(true)
            }
            ApiResult.Offline -> return if (runAttemptCount < 5) Result.retry() else Result.failure()
            else -> Unit
        }
        return Result.success()
    }
}
