package br.com.gustavo.makima.focus

import android.app.Activity
import android.app.ActivityManager
import android.app.KeyguardManager
import android.content.Context
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.view.MotionEvent
import android.view.WindowManager
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.lang.ref.WeakReference

/** As contas da trava, sem nada de Android: dá para testar no computador. `armed` é o número do foco travado (0 = nenhum). */
object LockRule {
    const val GRACE_MS = 15_000L

    /** Sair agora custa a árvore? Só com este foco travado, correndo e antes do fim. */
    fun holds(f: FocusState?, armed: Int, now: Long): Boolean = f != null && armed != 0 && f.id == armed && f.pausedAt == null && now < f.endsAt

    /** A tela fica acesa no foco e na pausa que vem depois dele. */
    fun lights(f: FocusState?, armed: Int, now: Long): Boolean = f != null && armed != 0 && f.id == armed && f.pausedAt == null && now < (f.breakEndsAt ?: f.endsAt)

    /** Até quando dá para voltar. Nulo = o foco acaba antes disso, então a árvore já é da pessoa. */
    fun backBy(f: FocusState, leftAt: Long): Long? = (leftAt + GRACE_MS).takeIf { it < f.endsAt }
}

/**
 * A trava do foco (spec 112): fixa a Makima na tela, deixa a tela acesa e cuida de quem sai.
 *
 * Guarda só o número do foco travado e segue o [FocusNotice]: pausar, retomar ou encerrar em qualquer aparelho já passa
 * por lá. O número não se repete, então não é preciso apagá-lo quando o foco acaba.
 *
 * Saiu → aviso de 15 segundos → voltou (nada acontece) ou não voltou (o foco para, com Desfazer). O Android congela o app
 * em segundo plano, por isso o prazo é um alarme do sistema, conferido de novo pela hora quando a pessoa volta.
 */
object FocusLock {
    private const val ARMED = "lock"
    private const val PINNED = "lock_pinned"
    private const val BACK_BY = "lock_back_by"
    private const val LOST = "lock_lost"
    /** Apagar a tela também tira o app da frente, e o Android pode demorar um instante para dizer que ela apagou. */
    private const val SETTLE_MS = 1_000L
    /** Em ligação, confere de novo daqui a pouco. */
    private const val CALL_MS = 30_000L
    private const val DIM_AFTER_MS = 60_000L
    /** Quase apagada. Zero desligaria a tela em alguns aparelhos. */
    private const val DIM = 0.02f

    private val main = Handler(Looper.getMainLooper())
    private var activity = WeakReference<Activity>(null)
    @Volatile private var visible = false
    private var resumed = false
    /** O pedido de fixar já apareceu. Quem recusou não é perguntado de novo enquanto não sair e voltar. */
    private var asked = false
    private var lit = false
    private var dimmed = false
    /** O dedo que acordou a tela ainda está nela: ele não aperta nada. */
    private var waking = false

    /** Avisa a tela travada, em JavaScript, que algo mudou. `true` = acabou de conferir com o servidor. */
    @Volatile var onChange: ((Boolean) -> Unit)? = null

    private fun prefs(ctx: Context) = FocusNotice.prefs(ctx)
    fun armed(ctx: Context): Int = prefs(ctx).getInt(ARMED, 0)
    /** O toque de saída que ainda não foi mostrado no app, para oferecer Desfazer lá também. */
    fun lost(ctx: Context): String? = prefs(ctx).getString(LOST, null)
    fun seen(ctx: Context) = prefs(ctx).edit().remove(LOST).commit()

    /** Liga a trava neste foco; com 0, desliga. */
    fun arm(ctx: Context, id: Int) {
        prefs(ctx).edit().putInt(ARMED, id).commit()
        main.post { asked = false }
        follow(ctx)
    }

    /** O foco mudou (aqui ou em outro aparelho): prende ou solta conforme ele está agora. */
    fun follow(ctx: Context) {
        if (!LockRule.holds(FocusNotice.current(ctx), armed(ctx), System.currentTimeMillis())) takeWarning(ctx)
        main.post { apply() }
        onChange?.invoke(false)
    }

    // ── Vida da tela (chamado pela MainActivity) ───────────────────────────────────────────────────────

    @JvmStatic
    fun started(a: Activity) {
        if (activity.get() !== a) { lit = false; dimmed = false } // tela criada de novo: ela nasce apagando sozinha
        activity = WeakReference(a)
        visible = true
        val by = takeWarning(a) ?: return
        asked = false // saiu e voltou: pode fixar de novo
        // O alarme pode ter atrasado: quem manda é a hora.
        if (System.currentTimeMillis() >= by) lose(a.applicationContext)
    }

    @JvmStatic
    fun resumed(a: Activity) { activity = WeakReference(a); resumed = true; apply() }

    @JvmStatic
    fun paused() { resumed = false }

    @JvmStatic
    fun stopped(a: Activity) {
        visible = false
        if (a.isChangingConfigurations) return
        val ctx = a.applicationContext
        main.postDelayed({ check(ctx) }, SETTLE_MS)
    }

    /** Todo toque na tela passa por aqui antes. `true` = o toque só acordou a tela e não vai para os botões. */
    @JvmStatic
    fun touched(e: MotionEvent): Boolean {
        val end = e.actionMasked == MotionEvent.ACTION_UP || e.actionMasked == MotionEvent.ACTION_CANCEL
        if (waking) { if (end) waking = false; return true }
        if (!lit) return false
        val slept = dimmed
        wake()
        if (slept) waking = !end
        return slept
    }

    // ── Prender e acender ─────────────────────────────────────────────────────────────────────────────

    private val tick = Runnable { wake(); apply(); onChange?.invoke(false) }
    private val dim = Runnable { brightness(DIM); dimmed = true }

    /** Deixa a tela do jeito certo para agora. Só mexe quando a Makima está na frente: o Android não deixa de outro jeito. */
    private fun apply() {
        val a = activity.get()?.takeIf { resumed } ?: return
        val now = System.currentTimeMillis()
        val f = FocusNotice.current(a)
        val id = armed(a)
        pin(a, LockRule.holds(f, id, now))
        light(a, LockRule.lights(f, id, now))
        // Volta aqui no próximo fim (do foco ou da pausa) para soltar e apagar sozinho.
        main.removeCallbacks(tick)
        if (lit) listOfNotNull(f!!.endsAt, f.breakEndsAt).filter { it > now }.minOrNull()?.let { main.postDelayed(tick, it - now + 100) }
    }

    private fun pin(a: Activity, on: Boolean) {
        val pinned = a.getSystemService(ActivityManager::class.java).lockTaskModeState != ActivityManager.LOCK_TASK_MODE_NONE
        if (on && !pinned && !asked) {
            asked = true
            // Aparelho que não aceita fixar: continua valendo a contagem de 15 segundos.
            runCatching { a.startLockTask() }.onSuccess { prefs(a).edit().putBoolean(PINNED, true).commit() }
        }
        if (on) return
        asked = false
        // Só solta o que a trava prendeu: a pessoa pode ter fixado a Makima por conta própria.
        if (prefs(a).getBoolean(PINNED, false)) {
            prefs(a).edit().remove(PINNED).commit()
            if (pinned) runCatching { a.stopLockTask() }
        }
    }

    private fun light(a: Activity, on: Boolean) {
        if (on == lit) return
        lit = on
        if (on) a.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) else a.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        wake()
    }

    /** Brilho normal, e a contagem para escurecer recomeça. */
    private fun wake() {
        main.removeCallbacks(dim)
        if (dimmed) brightness(WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE)
        dimmed = false
        if (lit) main.postDelayed(dim, DIM_AFTER_MS)
    }

    private fun brightness(value: Float) {
        val w = activity.get()?.window ?: return
        w.attributes = w.attributes.apply { screenBrightness = value }
    }

    // ── Saiu ──────────────────────────────────────────────────────────────────────────────────────────

    /** A pessoa está fora do app com o foco travado correndo? Então chama de volta. Tela apagada e ligação não contam. */
    fun check(ctx: Context) {
        val now = System.currentTimeMillis()
        val f = FocusNotice.current(ctx)
        if (visible || !LockRule.holds(f, armed(ctx), now) || prefs(ctx).contains(BACK_BY)) return
        val screen = ctx.getSystemService(PowerManager::class.java).isInteractive && !ctx.getSystemService(KeyguardManager::class.java).isKeyguardLocked
        if (!screen) return
        // Tocando, em ligação ou em chamada de vídeo. Ler isto não pede permissão.
        if (ctx.getSystemService(AudioManager::class.java).mode != AudioManager.MODE_NORMAL) return FocusNotice.wakeAt(ctx, "check", now + CALL_MS)
        val by = LockRule.backBy(f!!, now) ?: return
        prefs(ctx).edit().putLong(BACK_BY, by).commit()
        FocusNotice.wakeAt(ctx, "away", by)
        FocusNotice.comeBack(ctx, by)
    }

    /** O prazo acabou e ninguém voltou. */
    fun expired(ctx: Context) { if (!visible && takeWarning(ctx) != null) lose(ctx) }

    /** Tira o aviso de volta. Quem recebe a hora é quem decide: a volta e o alarme podem chegar juntos. */
    @Synchronized
    private fun takeWarning(ctx: Context): Long? {
        val by = prefs(ctx).getLong(BACK_BY, 0).takeIf { it > 0 } ?: return null
        prefs(ctx).edit().remove(BACK_BY).commit()
        FocusNotice.cancelWake(ctx, "away")
        NotificationManagerCompat.from(ctx).cancel(FocusNotice.ID_BACK)
        return by
    }

    private fun lose(ctx: Context) {
        // O alarme pode atrasar: se nesse meio-tempo o foco chegou ao fim ou foi pausado, não há o que perder.
        if (!LockRule.holds(FocusNotice.current(ctx), armed(ctx), System.currentTimeMillis())) return
        CoroutineScope(Dispatchers.IO).launch {
            val action = FocusNotice.leave(ctx) ?: return@launch
            prefs(ctx).edit().putString(LOST, action).commit()
            onChange?.invoke(false)
        }
    }
}
