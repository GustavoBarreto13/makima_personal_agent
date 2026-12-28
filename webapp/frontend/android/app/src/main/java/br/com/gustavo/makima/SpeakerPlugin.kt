package br.com.gustavo.makima

import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import java.util.Locale

/** Lê um texto em voz alta com a voz do próprio Android (spec 099). Só começa a pedido e para com um toque. */
@CapacitorPlugin(name = "Speaker")
class SpeakerPlugin : Plugin() {

    private var voice: TextToSpeech? = null
    private var speaking: PluginCall? = null

    @PluginMethod
    fun speak(call: PluginCall) {
        val text = call.getString("text").orEmpty()
        silence()
        speaking = call
        val ready = voice
        if (ready != null) return say(ready, text)
        // A voz demora um instante para carregar: só na primeira vez.
        voice = TextToSpeech(context) { status ->
            val made = voice
            if (status != TextToSpeech.SUCCESS || made == null || made.setLanguage(Locale.forLanguageTag("pt-BR")) < TextToSpeech.LANG_AVAILABLE) {
                voice?.shutdown(); voice = null
                speaking?.reject("Este aparelho não tem uma voz em português."); speaking = null
            } else say(made, text)
        }
    }

    private fun say(tts: TextToSpeech, text: String) {
        val call = speaking ?: return
        // A voz recusa textos longos de uma vez: vai em pedaços, cortados no fim de uma frase quando dá.
        val parts = pieces(text, TextToSpeech.getMaxSpeechInputLength() - 1)
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) {}
            override fun onDone(id: String?) { if (id == call.callbackId + parts.lastIndex) end(call) }
            @Deprecated("Exigido pela classe") override fun onError(id: String?) = end(call)
        })
        if (parts.isEmpty()) return end(call)
        parts.forEachIndexed { i, part -> tts.speak(part, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, call.callbackId + i) }
    }

    private fun end(call: PluginCall) { if (speaking === call) speaking = null; call.resolve(JSObject()) }

    private fun silence() { voice?.stop(); speaking?.let(::end) }

    @PluginMethod
    fun stop(call: PluginCall) { silence(); call.resolve() }

    override fun handleOnDestroy() { silence(); voice?.shutdown(); voice = null }

    companion object {
        internal fun pieces(text: String, max: Int): List<String> {
            val out = mutableListOf<String>()
            var rest = text.trim()
            while (rest.length > max) {
                val cut = rest.lastIndexOfAny(charArrayOf('.', '!', '?', '\n'), max - 1).takeIf { it > 0 } ?: rest.lastIndexOf(' ', max - 1).takeIf { it > 0 } ?: (max - 1)
                out += rest.substring(0, cut + 1).trim()
                rest = rest.substring(cut + 1).trim()
            }
            return if (rest.isEmpty()) out else out + rest
        }
    }
}
