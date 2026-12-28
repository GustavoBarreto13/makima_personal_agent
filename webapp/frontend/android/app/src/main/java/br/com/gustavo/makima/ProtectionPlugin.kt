package br.com.gustavo.makima

import android.os.Handler
import android.os.Looper
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import br.com.gustavo.makima.focus.FocusNotice
import br.com.gustavo.makima.lock.CodeHash
import br.com.gustavo.makima.lock.CodeRules
import br.com.gustavo.makima.lock.FingerKey
import br.com.gustavo.makima.lock.LockStore
import br.com.gustavo.makima.widgets.WidgetUpdater
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import org.json.JSONObject

/**
 * A trava da Makima (spec 100, US3 e US6): agentes protegidos e o código próprio, diferente do código do celular.
 *
 * Quem confere é sempre este lado. A tela recebe só "certo", "errado" ou "espere". O código nunca é gravado, escrito em
 * registro nem devolvido.
 */
@CapacitorPlugin(name = "Protection")
class ProtectionPlugin : Plugin() {
    /** Provou que é a pessoa por outro aparelho ou pela recuperação: pode criar outro código, uma vez, nos próximos 10 minutos. */
    private var releasedUntil = 0L
    /** Como estava antes da última troca ou remoção, só na memória, para o Desfazer. */
    private var before: Before? = null

    private class Before(val code: JSONObject)

    // ── Estado ────────────────────────────────────────────────────────────────────────────────────────

    @PluginMethod
    fun get(call: PluginCall) = background(call) {
        val has = LockStore.hasCode(context)
        val code = if (has) runCatching { LockStore.code(context) }.getOrNull() else null
        val finger = code?.optBoolean("biometry") == true
        JSObject().put("agents", JSArray(LockStore.agents(context).sorted()))
            // Código que existe mas não pôde ser lido: a tela mostra a senha e só a recuperação resolve. Nunca abre sozinha.
            .put("kind", if (has) code?.optString("kind") ?: CodeRules.PASSWORD else JSONObject.NULL)
            .put("biometry", finger)
            .put("biometryAvailable", fingerReady())
            .put("codeNeeded", (if (finger) LockStore.codeNeeded(context, FingerKey.cipher() == null) else null) ?: JSONObject.NULL)
            .put("waitMs", if (has) LockStore.waitLeft(context) else 0)
    }

    /** Liga ou desliga a proteção de agentes. A tela já pediu a trava antes de chamar. */
    @PluginMethod
    fun set(call: PluginCall) = background(call) {
        val list = call.getArray("agents", JSArray())!!
        LockStore.setAgents(context, (0 until list.length()).map { list.optString(it) }.filter { it.isNotBlank() }.toSet())
        // O que estava à mostra fora do app muda na hora, e o que estava guardado dos agentes protegidos é apagado.
        WidgetUpdater.redrawAll(context)
        WidgetUpdater.refreshSoon(context)
        FocusNotice.redraw(context)
        JSObject().put("agents", JSArray(LockStore.agents(context).sorted()))
    }

    // ── Entrar ────────────────────────────────────────────────────────────────────────────────────────

    /** Confere o código: `ok`, `wrong` ou `wait`, com `waitMs`. */
    @PluginMethod
    fun check(call: PluginCall) = background(call) { answer(verify(call.getString("code", "")!!)) }

    private fun verify(typed: String): String {
        if (LockStore.waitLeft(context) > 0) return "wait"
        LockStore.countTry(context)
        val saved = runCatching { LockStore.code(context) }.getOrNull() ?: return "wrong"
        if (!CodeHash.matches(saved.getJSONObject("check"), typed)) return if (LockStore.waitLeft(context) > 0) "wait" else "wrong"
        LockStore.codeUsed(context)
        // As digitais de agora passam a valer: quem as cadastrou sabe o código.
        if (saved.optBoolean("biometry") && FingerKey.cipher() == null) FingerKey.renew()
        return "ok"
    }

    private fun answer(result: String) = JSObject().put("result", result).put("waitMs", LockStore.waitLeft(context))

    /**
     * A digital ou o rosto como atalho: `ok`, `cancel`, `code` (precisa do código agora) ou `unavailable`.
     * O PIN do celular nunca é oferecido (FR-025).
     */
    @PluginMethod
    fun biometric(call: PluginCall) {
        val code = runCatching { LockStore.code(context) }.getOrNull()
        val cipher = FingerKey.cipher()
        when {
            code?.optBoolean("biometry") != true || !fingerReady() -> return call.resolve(JSObject().put("result", "unavailable"))
            LockStore.codeNeeded(context, cipher == null) != null -> return call.resolve(JSObject().put("result", "code"))
        }
        prompt(call, cipher!!) { call.resolve(JSObject().put("result", it)) }
    }

    private fun prompt(call: PluginCall, cipher: javax.crypto.Cipher, then: (String) -> Unit) = Handler(Looper.getMainLooper()).post {
        val p = BiometricPrompt(activity, ContextCompat.getMainExecutor(context), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(r: BiometricPrompt.AuthenticationResult) =
                // Usar a chave é a prova de que a digital foi mesmo lida pelo Android.
                then(if (runCatching { r.cryptoObject!!.cipher!!.doFinal(byteArrayOf(1)) }.isSuccess) "ok" else "cancel")
            override fun onAuthenticationError(error: Int, text: CharSequence) = then("cancel")
        })
        val info = BiometricPrompt.PromptInfo.Builder().setTitle(call.getString("title", "Entrar na Makima")!!)
            .setNegativeButtonText("Usar o código").setAllowedAuthenticators(BIOMETRIC_STRONG).setConfirmationRequired(false).build()
        runCatching { p.authenticate(info, BiometricPrompt.CryptoObject(cipher)) }.onFailure { then("unavailable") }
    }

    private fun fingerReady() = BiometricManager.from(context).canAuthenticate(BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS

    // ── Criar, trocar e remover ───────────────────────────────────────────────────────────────────────

    /** O código serve? Devolve `problem` em português, ou vazio. */
    @PluginMethod
    fun evaluate(call: PluginCall) = call.resolve(JSObject().put("problem", CodeRules.problem(call.getString("kind", "")!!, call.getString("code", "")!!) ?: ""))

    /** Cria ou troca o código. Devolve `recovery`, mostrado uma única vez. Trocar exige `current` ou a liberação. */
    @PluginMethod
    fun createCode(call: PluginCall) = background(call) {
        val kind = call.getString("kind", "")!!
        val code = call.getString("code", "")!!
        CodeRules.problem(kind, code)?.let { throw Refused(it) }
        if (LockStore.hasCode(context)) allowed(call)?.let { return@background it }
        val old = runCatching { LockStore.code(context) }.getOrNull()
        val finger = call.getBoolean("biometry", true)!! && fingerReady()
        val recovery = CodeHash.recovery()
        LockStore.saveCode(context, JSONObject().put("kind", kind).put("check", CodeHash.make(code)).put("recovery", CodeHash.make(CodeHash.cleanRecovery(recovery))).put("biometry", finger))
        LockStore.codeUsed(context)
        if (finger) FingerKey.renew() else FingerKey.remove()
        before = old?.let(::Before)
        releasedUntil = 0
        JSObject().put("result", "ok").put("waitMs", 0).put("recovery", recovery)
    }

    @PluginMethod
    fun removeCode(call: PluginCall) = background(call) {
        allowed(call)?.let { return@background it }
        before = runCatching { LockStore.code(context) }.getOrNull()?.let(::Before)
        LockStore.saveCode(context, null)
        FingerKey.remove()
        releasedUntil = 0
        JSObject().put("result", "ok").put("waitMs", 0)
    }

    /** Desfaz a última troca ou remoção. */
    @PluginMethod
    fun undoCode(call: PluginCall) = background(call) {
        val old = before ?: throw Refused("Não há mais o que desfazer.")
        before = null
        LockStore.saveCode(context, old.code)
        LockStore.codeUsed(context)
        if (old.code.optBoolean("biometry")) FingerKey.renew() else FingerKey.remove()
        JSObject()
    }

    /** Liga ou desliga a digital como atalho. Exige o código. */
    @PluginMethod
    fun setBiometry(call: PluginCall) = background(call) {
        val r = verify(call.getString("code", "")!!)
        if (r != "ok") return@background answer(r)
        val on = call.getBoolean("on", false)!!
        LockStore.saveCode(context, LockStore.code(context)!!.put("biometry", on))
        if (on) FingerKey.renew() else FingerKey.remove()
        answer("ok")
    }

    /**
     * Esqueceu: `code` é o de recuperação. Sem ele, a tela já gastou no servidor a permissão dada por outro aparelho.
     * Em nenhum dos casos o app abre: só libera criar outro código.
     */
    @PluginMethod
    fun recover(call: PluginCall) = background(call) {
        val typed = call.getString("code")
        if (typed != null) {
            if (LockStore.waitLeft(context) > 0) return@background answer("wait")
            LockStore.countTry(context)
            val saved = runCatching { LockStore.code(context) }.getOrNull()?.optJSONObject("recovery")
            if (saved == null || !CodeHash.matches(saved, CodeHash.cleanRecovery(typed))) return@background answer(if (LockStore.waitLeft(context) > 0) "wait" else "wrong")
        }
        releasedUntil = android.os.SystemClock.elapsedRealtime() + 10 * 60_000L
        JSObject().put("result", "ok").put("waitMs", 0)
    }

    /** Saiu da conta: a proteção era dela. */
    @PluginMethod
    fun clear(call: PluginCall) = background(call) {
        LockStore.clear(context)
        FingerKey.remove()
        before = null
        FocusNotice.clear(context)
        JSObject()
    }

    /** Nulo se pode seguir; senão, a resposta para a tela. */
    private fun allowed(call: PluginCall): JSObject? {
        if (android.os.SystemClock.elapsedRealtime() < releasedUntil) return null
        val r = verify(call.getString("current", "")!!)
        return if (r == "ok") null else answer(r)
    }

    private class Refused(message: String) : Exception(message)

    /** A conferência leva uma fração de segundo de propósito: fora da tela, para ela não travar. */
    private fun background(call: PluginCall, work: () -> JSObject) {
        execute {
            try { call.resolve(work()) } catch (e: Refused) { call.reject(e.message) } catch (e: Exception) { call.reject("Não consegui usar o cofre do celular.") }
        }
    }
}
