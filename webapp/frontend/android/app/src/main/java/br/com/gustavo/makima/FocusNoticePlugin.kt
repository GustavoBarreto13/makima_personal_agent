package br.com.gustavo.makima

import br.com.gustavo.makima.focus.FocusNotice
import br.com.gustavo.makima.focus.FocusState
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

/** A tela de Foco conta ao aviso fixo o que acabou de mudar, sem esperar o servidor (spec 100, US2). */
@CapacitorPlugin(name = "FocusNotice")
class FocusNoticePlugin : Plugin() {
    /** `session` = `{id, task_id, title, ends_at, paused_at, private}`, com horas em ISO. */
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
}
