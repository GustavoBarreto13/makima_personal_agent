package br.com.gustavo.makima

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognitionSupport
import android.speech.RecognitionSupportCallback
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.activity.result.ActivityResult
import com.getcapacitor.JSObject
import com.getcapacitor.PermissionState
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.ActivityCallback
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback

/**
 * Voz (spec 099): segurar para falar e, como alternativa, a janela "Fale agora" do Android.
 *
 * O microfone só fica ligado entre [start] e [stop]/[cancel]. Se o português estiver instalado no aparelho, a fala não sai
 * dele. Sem isso, quem ouve é o serviço do Google, e só com `allowCloud`, que a tela pede à pessoa antes.
 */
@CapacitorPlugin(name = "VoiceInput", permissions = [Permission(alias = "mic", strings = [Manifest.permission.RECORD_AUDIO])])
class VoiceInputPlugin : Plugin() {

    private val main = Handler(Looper.getMainLooper())
    private var ears: SpeechRecognizer? = null
    /** Quem espera o texto, depois de soltar o botão. */
    private var ending: PluginCall? = null
    private var heard = ""
    private var failure: String? = null
    private var done = false

    private fun request(offline: Boolean) = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
        putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, offline)
    }

    // ── o que este aparelho sabe fazer ──

    /** `local`, `download` (dá para baixar o português), `cloud` (só com o Google) ou `none`. */
    @PluginMethod
    fun support(call: PluginCall) = support { call.resolve(JSObject().put("mode", it)) }

    private fun support(answer: (String) -> Unit) {
        main.post {
            if (!SpeechRecognizer.isRecognitionAvailable(context)) return@post answer("none")
            // Antes do Android 13 não há como confirmar que o idioma está no aparelho: não prometemos o que não sabemos.
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU || !SpeechRecognizer.isOnDeviceRecognitionAvailable(context)) return@post answer("cloud")
            val asked = SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
            var answered = false
            fun finish(mode: String) { if (answered) return; answered = true; asked.destroy(); answer(mode) }
            asked.checkRecognitionSupport(request(true), context.mainExecutor, object : RecognitionSupportCallback {
                override fun onSupportResult(s: RecognitionSupport) = finish(
                    when {
                        s.installedOnDeviceLanguages.any(::portuguese) -> "local"
                        (s.supportedOnDeviceLanguages + s.pendingOnDeviceLanguages).any(::portuguese) -> "download"
                        else -> "cloud"
                    },
                )
                override fun onError(error: Int) = finish("cloud")
            })
            // Alguns aparelhos nunca respondem.
            main.postDelayed({ finish("cloud") }, 3000)
        }
    }

    private fun portuguese(tag: String) = tag.replace('_', '-').equals("pt-BR", ignoreCase = true)

    /** Pede ao Android para baixar o português. Ele avisa a pessoa pelo próprio sistema. */
    @PluginMethod
    fun download(call: PluginCall) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return call.reject("Este Android não baixa o idioma pelo app.")
        main.post {
            SpeechRecognizer.createOnDeviceSpeechRecognizer(context).apply { triggerModelDownload(request(true)); main.postDelayed({ destroy() }, 5000) }
            call.resolve()
        }
    }

    // ── segurar para falar ──

    @PluginMethod
    fun start(call: PluginCall) {
        if (getPermissionState("mic") != PermissionState.GRANTED) return requestPermissionForAlias("mic", call, "micAnswered")
        support { mode ->
            when {
                mode == "local" -> listenNow(call, offline = true)
                mode == "none" -> call.reject("Este aparelho não reconhece fala.", "indisponivel")
                call.getBoolean("allowCloud") == true -> listenNow(call, offline = false)
                else -> call.reject("Falta a sua autorização.", "autorizar")
            }
        }
    }

    @PermissionCallback
    private fun micAnswered(call: PluginCall) {
        // A pergunta do Android tirou o dedo do botão: a fala só começa no próximo toque.
        if (getPermissionState("mic") == PermissionState.GRANTED) call.reject("Pronto. Segure o botão de novo para falar.", "de-novo")
        else call.reject("Sem o microfone, dá para escrever.", "microfone")
    }

    private fun listenNow(call: PluginCall, offline: Boolean) {
        close()
        heard = ""; failure = null; done = false
        val local = offline && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
        ears = (if (local) SpeechRecognizer.createOnDeviceSpeechRecognizer(context) else SpeechRecognizer.createSpeechRecognizer(context)).apply {
            setRecognitionListener(object : RecognitionListener {
                private fun best(b: Bundle?) = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                override fun onPartialResults(partial: Bundle?) { best(partial).takeIf { it.isNotBlank() }?.let { heard = it; notifyListeners("partial", JSObject().put("text", it)) } }
                override fun onResults(results: Bundle?) { best(results).takeIf { it.isNotBlank() }?.let { heard = it }; finish() }
                override fun onError(error: Int) {
                    // Silêncio não é falha. Nas outras, o que já foi ouvido ainda vale.
                    if (error != SpeechRecognizer.ERROR_NO_MATCH && error != SpeechRecognizer.ERROR_SPEECH_TIMEOUT && heard.isBlank()) failure = "Não consegui ouvir agora. Você pode escrever."
                    finish()
                }
                override fun onReadyForSpeech(params: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            startListening(request(offline))
        }
        call.resolve()
    }

    /** O reconhecedor terminou. Se a pessoa já soltou o botão, responde; senão, guarda até ela soltar. */
    private fun finish() {
        done = true
        close()
        ending?.let(::reply)
        ending = null
    }

    private fun reply(call: PluginCall) { failure?.let { call.reject(it) } ?: call.resolve(JSObject().put("text", heard)) }

    private fun close() { ears?.destroy(); ears = null }

    @PluginMethod
    fun stop(call: PluginCall) {
        main.post {
            if (done || ears == null) return@post reply(call)
            ending = call
            ears?.stopListening()
            // O microfone já está desligado; isto só impede a tela de esperar para sempre.
            main.postDelayed({ if (ending === call) finish() }, 6000)
        }
    }

    @PluginMethod
    fun cancel(call: PluginCall) {
        main.post { heard = ""; ears?.cancel(); done = true; close(); call.resolve() }
    }

    /** O app saiu da frente: microfone desligado, sem exceção. */
    override fun handleOnPause() { main.post { ears?.cancel(); if (ears != null) finish() } }
    override fun handleOnDestroy() { main.post(::close) }

    // ── a janela do Android (caminho antigo, mantido) ──

    @PluginMethod
    fun listen(call: PluginCall) {
        val intent = request(false).putExtra(RecognizerIntent.EXTRA_PROMPT, call.getString("prompt", "Fale agora"))
        try { startActivityForResult(call, intent, "onSpeechResult") } catch (e: ActivityNotFoundException) { call.reject("Reconhecimento de voz indisponível neste aparelho.") }
    }

    @ActivityCallback
    private fun onSpeechResult(call: PluginCall?, result: ActivityResult) {
        val said = if (result.resultCode == Activity.RESULT_OK) result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() else null
        call?.resolve(JSObject().put("text", said.orEmpty()))
    }
}
