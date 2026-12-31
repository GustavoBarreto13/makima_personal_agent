package br.com.gustavo.makima

import androidx.core.app.NotificationManagerCompat
import br.com.gustavo.makima.focus.FocusLock
import br.com.gustavo.makima.focus.FocusNotice
import br.com.gustavo.makima.focus.FocusState
import br.com.gustavo.makima.widgets.WidgetUpdater
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** A tela de Foco conta ao aviso fixo o que acabou de mudar, sem esperar o servidor (spec 100, US2). */
@CapacitorPlugin(name = "FocusNotice")
class FocusNoticePlugin : Plugin() {
    /** A tela travada se corrige sozinha quando o foco muda por fora dela. */
    override fun load() { FocusLock.onChange = { synced -> notifyListeners("lock", JSObject().put("synced", synced)) } }

    /** `session` = `{id, task_id, title, ends_at, break_ends_at, paused_at, private, minutes}`, com horas em ISO. */
    @PluginMethod
    fun show(call: PluginCall) {
        val f = FocusState.fromServer(call.getObject("session")) ?: return call.reject("Foco sem hora para acabar.")
        FocusNotice.show(context, f)
        call.resolve()
    }

    @PluginMethod
    fun clear(call: PluginCall) { FocusNotice.clear(context); call.resolve() }

    /** Confere com o servidor: usado ao abrir o app. */
    @PluginMethod
    fun sync(call: PluginCall) { FocusNotice.sync(context); call.resolve(JSObject()) }

    /** `rainbow` = o disco do widget em arco-íris; senão, em uma cor (spec 111). */
    @PluginMethod
    fun style(call: PluginCall) {
        FocusNotice.setRainbow(context, call.getBoolean("rainbow", true) ?: true)
        WidgetUpdater.redrawLater(context, "focus", 0)
        call.resolve()
    }

    /** Tela acesa com o relógio do foco aberto. Vale só para a página, sem mexer no que a trava pediu para a janela. */
    @PluginMethod
    fun screenOn(call: PluginCall) {
        val on = call.getBoolean("on", false) ?: false
        activity.runOnUiThread { bridge.webView.keepScreenOn = on; call.resolve() }
    }

    /** Abre a tela do Android que troca o som do fim do foco (`end` = `foco`) ou da pausa (`pausa`). */
    @PluginMethod
    fun sounds(call: PluginCall) {
        activity.startActivity(FocusNotice.soundSettings(context, call.getString("end") == "pausa"))
        call.resolve()
    }

    // ── Trava do foco (spec 112) ──────────────────────────────────────────────────────────────────────

    /** Trava o celular neste foco. Mesmo formato de [show]. */
    @PluginMethod
    fun lock(call: PluginCall) {
        val f = FocusState.fromServer(call.getObject("session")) ?: return call.reject("Foco sem hora para acabar.")
        FocusNotice.show(context, f)
        FocusLock.arm(context, f.id)
        call.resolve(JSObject().put("notices", NotificationManagerCompat.from(context).areNotificationsEnabled()))
    }

    /** Desliga a trava sem mexer no foco. */
    @PluginMethod
    fun unlock(call: PluginCall) { FocusLock.arm(context, 0); call.resolve() }

    /**
     * O que a tela travada mostra: `focus` só vem se o foco em andamento é o travado, com as horas em milissegundos.
     * `lost` = o foco parou porque a pessoa saiu, e ela ainda não viu isso no app.
     */
    @PluginMethod
    fun lockState(call: PluginCall) {
        val answer = JSObject().put("lost", FocusLock.lost(context) ?: org.json.JSONObject.NULL)
        val f = FocusNotice.current(context)?.takeIf { it.id == FocusLock.armed(context) } ?: return call.resolve(answer)
        val focus = JSObject().put("id", f.id).put("title", FocusNotice.name(context, f)).put("minutes", f.minutes).put("ends", f.endsAt)
        f.breakEndsAt?.let { focus.put("breakEnds", it) }
        f.pausedAt?.let { focus.put("paused", it) }
        call.resolve(answer.put("focus", focus))
    }

    /** A tela já ofereceu o Desfazer da saída: não oferece de novo. */
    @PluginMethod
    fun lockSeen(call: PluginCall) { FocusLock.seen(context); call.resolve() }

    /** Traz de volta o foco que parou na saída. `action` é o `lost` de [lockState]. */
    @PluginMethod
    fun undoLeave(call: PluginCall) {
        val action = call.getString("action") ?: return call.reject("Falta dizer qual saída.")
        CoroutineScope(Dispatchers.IO).launch { FocusNotice.tap(context, "undo", action); call.resolve() }
    }
}
