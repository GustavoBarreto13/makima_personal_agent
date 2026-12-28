package br.com.gustavo.makima.widgets

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.ui.graphics.toArgb
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.widget.addTextChangedListener
import androidx.lifecycle.lifecycleScope
import br.com.gustavo.makima.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

/**
 * A janela de escrever da Captura rápida (spec 098, US1): abre por cima da tela inicial, com o teclado já aberto, sem
 * abrir o app. É uma tela simples do Android, sem o site dentro: por isso aparece em menos de um segundo.
 *
 * O texto nunca se perde: fechar guarda o rascunho, e o que o servidor recusar volta para cá.
 */
class CaptureActivity : AppCompatActivity() {
    private lateinit var kind: CaptureKind
    private lateinit var p: WidgetColors
    private lateinit var root: FrameLayout
    private lateinit var box: LinearLayout
    private lateinit var field: EditText
    private lateinit var info: TextView
    private lateinit var saveButton: TextView
    private lateinit var clear: TextView
    private lateinit var choices: LinearLayout

    /** O que o servidor entendeu, e de qual texto: se a pessoa continuou escrevendo, já não vale. */
    private var understood: Pair<String, JSONObject>? = null
    private var reading: Job? = null
    private var saved = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        kind = captureKind(intent.getStringExtra(KIND).orEmpty())
        val night = (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
        p = WidgetPalette.of("makima", night)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        build()
        if (WidgetStore.needsLogin(this)) return askLogin()
        field.setText(WidgetStore.draft(this))
        field.setSelection(field.text.length)
        field.requestFocus()
        // Alguns aparelhos ignoram o pedido automático do teclado: pede de novo quando a janela estiver pronta.
        field.post { keyboard().showSoftInput(field, 0) }
    }

    // ── Desenho ───────────────────────────────────────────────────────────────────────────────────────

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun keyboard() = getSystemService(InputMethodManager::class.java)

    private fun label(text: String, size: Float, color: Int, strong: Boolean = false) = TextView(this).apply {
        this.text = text
        setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
        setTextColor(color)
        gravity = Gravity.CENTER_VERTICAL
        if (strong) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    }

    /** Um botão de texto, com 48 dp de altura para o dedo. */
    private fun link(text: String, onTap: () -> Unit) = label(text, 14f, p.accentText.toArgb(), strong = true).apply {
        minHeight = dp(48)
        setPadding(dp(8), 0, dp(8), 0)
        setOnClickListener { onTap() }
    }

    private fun pill(text: String, main: Boolean, onTap: () -> Unit) = label(text, 14f, (if (main) p.onAccent else p.ink1).toArgb(), strong = true).apply {
        gravity = Gravity.CENTER
        minHeight = dp(48)
        setPadding(dp(18), 0, dp(18), 0)
        background = GradientDrawable().apply { cornerRadius = dp(16).toFloat(); setColor((if (main) p.accent else soft(p)).toArgb()) }
        setOnClickListener { onTap() }
    }

    private fun row(vararg views: Pair<View, Boolean>) = LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        for ((v, fills) in views) addView(v, LinearLayout.LayoutParams(if (fills) 0 else WRAP_CONTENT, WRAP_CONTENT, if (fills) 1f else 0f))
    }

    private fun build() {
        clear = link("Limpar", ::wipe)
        field = EditText(this).apply {
            hint = kind.hint
            contentDescription = kind.title
            background = null
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 18f)
            setTextColor(p.ink1.toArgb()); setHintTextColor(p.ink3.toArgb())
            setPadding(0, dp(8), 0, dp(8))
            // Várias linhas na tela, mas a tecla do canto salva em vez de quebrar a linha (menos na nota e no texto livre).
            val long = kind.kind == null || kind.kind == "note"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES or InputType.TYPE_TEXT_FLAG_AUTO_CORRECT or if (long) InputType.TYPE_TEXT_FLAG_MULTI_LINE else 0
            maxLines = 5
            if (!long) { setHorizontallyScrolling(false); imeOptions = EditorInfo.IME_ACTION_DONE }
            setOnEditorActionListener { _, action, _ -> (action == EditorInfo.IME_ACTION_DONE).also { if (it) save() } }
            addTextChangedListener { changed() }
        }
        info = label("", 13f, p.ink3.toArgb()).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE; maxLines = 2 }
        saveButton = pill("Salvar", main = true, ::save)
        choices = LinearLayout(this).apply { visibility = View.GONE }
        box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            isClickable = true // o toque aqui dentro não conta como "tocar fora"
            background = GradientDrawable().apply { val r = dp(22).toFloat(); cornerRadii = floatArrayOf(r, r, r, r, 0f, 0f, 0f, 0f); setColor(p.card.toArgb()) }
            setPadding(dp(18), dp(8), dp(18), dp(12))
            addView(row(label(kind.title, 16f, p.ink1.toArgb(), strong = true) to true, clear to false, link("Mais opções", ::more) to false))
            addView(field, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(choices)
            addView(row(info to true, saveButton to false))
        }
        root = FrameLayout(this).apply {
            setOnClickListener { close() }
            contentDescription = "Fechar e guardar o rascunho"
            addView(box, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))
        }
        // O Android avisa por aqui quanto espaço o teclado ocupa: a caixa sobe junto com ele.
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, i ->
            v.setPadding(0, 0, 0, maxOf(i.getInsets(WindowInsetsCompat.Type.ime()).bottom, i.getInsets(WindowInsetsCompat.Type.systemBars()).bottom))
            i
        }
        setContentView(root)
        box.alpha = 0f; box.translationY = dp(24).toFloat()
        box.animate().alpha(1f).translationY(0f).setDuration(OPEN_MS)
    }

    /** Troca o miolo da caixa por uma frase e botões (entrar, ou a confirmação). */
    private fun say(text: String, vararg buttons: View) {
        box.removeAllViews()
        box.addView(row(label(text, 16f, p.ink1.toArgb(), strong = true).apply { minHeight = dp(56); accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE } to true, *buttons.map { it to false }.toTypedArray()))
    }

    private fun askLogin() = say("Entre na Makima para guardar", pill("Abrir", main = true) { openApp("makima://makima") })

    // ── Escrever ──────────────────────────────────────────────────────────────────────────────────────

    private val text get() = field.text.toString().trim()

    private fun changed() {
        val now = text
        clear.visibility = if (now.isEmpty()) View.INVISIBLE else View.VISIBLE
        saveButton.isEnabled = now.isNotEmpty(); saveButton.alpha = if (now.isEmpty()) 0.45f else 1f
        if (saved) return
        WidgetStore.saveDraft(this, field.text.toString())
        choices.visibility = View.GONE
        reading?.cancel()
        if (now.isEmpty()) { hint(""); return }
        reading = lifecycleScope.launch {
            delay(READ_AFTER_MS) // espera a pessoa parar de digitar
            val body = JSONObject().put("text", now).apply { kind.kind?.let { put("kind", it) } }
            val r = (WidgetApi.post(this@CaptureActivity, "/api/widgets/capture/parse", body) as? ApiResult.Ok)?.json ?: return@launch
            if (text != now) return@launch
            understood = now to r
            hint(chips(r))
            offer(r)
        }
    }

    private fun hint(text: String, warn: Boolean = false) { info.text = text; info.setTextColor((if (warn) p.danger else p.ink3).toArgb()) }

    /** O que a Makima entendeu, em poucas palavras: "Amanhã 10:00 · Casa". */
    private fun chips(r: JSONObject): String {
        val f = r.optJSONObject("fields") ?: return ""
        val people = r.optJSONArray("people").let { a -> (0 until (a?.length() ?: 0)).map { a!!.getJSONObject(it).optString("name") } }
        return when (r.optString("kind")) {
            "task" -> listOfNotNull(
                listOfNotNull(dayLabel(f.optStringOrNull("due_date") ?: contextDay()), f.optStringOrNull("due_time")).joinToString(" ").ifBlank { null },
                contextList()?.second,
            ) + people
            "expense", "income" -> listOfNotNull(f.optDouble("valor").takeIf { !it.isNaN() && it > 0 }?.let { "R$ " + "%.2f".format(it).replace('.', ',') }, f.optStringOrNull("categoria"), dayLabel(f.optStringOrNull("data"))) + people
            "note" -> listOf("Nota") + people
            else -> emptyList()
        }.joinToString(" · ")
    }

    /** Dúvida do servidor (até 3 opções): tocar em uma resolve. Só aparece no texto livre. */
    private fun offer(r: JSONObject) {
        choices.removeAllViews()
        if (kind.kind != null) return
        val all = r.optJSONArray("choices") ?: JSONArray()
        for (i in 0 until all.length()) {
            val c = all.getJSONObject(i)
            val what = c.optString("kind")
            val href = c.optStringOrNull("href")
            val tap: (() -> Unit)? = when {
                what in RECORDS -> ({ save(asKind = what) })
                href != null -> ({ openApp("makima:/" + href.substringBefore('?') + if ("registrar=1" in href) "/registrar" else "") })
                else -> null // conversar e ações diretas são do app: "Mais opções" leva o texto para lá
            }
            if (tap != null) choices.addView(pill(c.optString("label"), main = false, tap).apply { setPadding(dp(12), 0, dp(12), 0) }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginEnd = dp(8) })
        }
        choices.visibility = if (choices.childCount > 0) View.VISIBLE else View.GONE
    }

    /** Apagar o rascunho também se desfaz: o mesmo botão vira "Desfazer" até a pessoa escrever de novo. */
    private fun wipe() {
        val old = field.text.toString()
        field.setText("")
        hint("Texto apagado")
        clear.visibility = View.VISIBLE
        clear.text = "Desfazer"
        clear.setOnClickListener { field.setText(old); field.setSelection(old.length) }
        field.addTextChangedListener(object : android.text.TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun afterTextChanged(s: android.text.Editable?) {
                clear.text = "Limpar"
                clear.setOnClickListener { wipe() }
                field.post { field.removeTextChangedListener(this) }
            }
        })
    }

    /** O contexto do widget de onde a janela foi aberta: a lista filtrada e o dia (FR-014). */
    private fun contextList(): Pair<Int, String?>? = intent.getStringExtra(LIST)?.split(":", limit = 2)?.let { l -> l[0].toIntOrNull()?.let { it to l.getOrNull(1) } }
    private fun contextDay(): String? = intent.getStringExtra(DAY)
    private fun context() = JSONObject().apply {
        if (kind.kind != "task") return@apply
        contextList()?.let { put("project_id", it.first) }
        contextDay()?.let { put("due_date", it) }
    }

    // ── Guardar ───────────────────────────────────────────────────────────────────────────────────────

    /**
     * Guarda sem esperar a internet: a ação entra na fila, e a janela já confirma.
     *
     * @param asKind O tipo escolhido numa dúvida; nulo = o do botão tocado no widget.
     */
    private fun save(asKind: String? = kind.kind) {
        val now = text
        if (now.isEmpty() || saved) return
        val r = understood?.takeIf { it.first == now }?.second
        val missing = r?.optJSONArray("missing")?.toString().orEmpty()
        // Falta o valor: pergunta aqui, sem fechar. Sem a leitura do servidor, basta ver se há um número.
        if ((asKind == "expense" || asKind == "income") && ("valor" in missing || (r == null && now.none(Char::isDigit)))) return hint("Falta o valor. Quanto foi?", warn = true)
        val same = r != null && r.optString("kind") == asKind && missing == "[]"
        val sent = asKind ?: r?.optString("kind")?.takeIf { it in RECORDS && r.optString("confidence") == "high" }
        val data = JSONObject().put("typed", field.text.toString()).put("done", DONE[sent] ?: "Guardado")
        if (sent != null) data.put("kind", sent)
        val extra = context()
        if (same) data.put("fields", merge(extra, r!!.getJSONObject("fields")))
        else { data.put("text", now); if (extra.length() > 0) data.put("fields", extra) }
        saved = true
        reading?.cancel()
        WidgetStore.saveDraft(this, "")
        val app = applicationContext
        // O escopo é do app: mesmo que a janela feche agora, a gravação termina.
        scope.launch {
            WidgetTap.act(app, ActionKind.CAPTURE, 0, "", data)
            val id = WidgetStore.actions(app).all.lastOrNull { it.kind == ActionKind.CAPTURE }?.id ?: return@launch
            launch(Dispatchers.Main) { if (!isFinishing) confirm(id, data.optString("done")) }
        }
        keyboard().hideSoftInputFromWindow(field.windowToken, 0)
    }

    /** O dia do widget só vale quando a pessoa não escreveu outro. */
    private fun merge(base: JSONObject, over: JSONObject) = base.apply { over.keys().forEach { k -> if (!over.isNull(k)) put(k, over.get(k)) } }

    /** "Tarefa criada · Desfazer", por alguns segundos. Se o servidor recusar nesse tempo, o texto volta com o motivo. */
    private fun confirm(actionId: String, done: String) {
        say(done, link("Desfazer") {
            lifecycleScope.launch { WidgetTap.undo(applicationContext, actionId); reopen("Voltou como estava") }
        })
        lifecycleScope.launch {
            repeat((CONFIRM_MS / 250).toInt()) {
                delay(250)
                val a = WidgetStore.actions(this@CaptureActivity).find(actionId)
                if (a?.state == ActionState.FAILED) { reopen(a.message.orEmpty(), warn = true); return@launch }
                if (a?.state == ActionState.UNDONE) return@launch
            }
            close()
        }
    }

    private fun reopen(why: String, warn: Boolean = false) {
        saved = false
        (field.parent as? android.view.ViewGroup)?.removeView(field)
        build()
        field.setText(WidgetStore.draft(this)); field.setSelection(field.text.length); field.requestFocus()
        field.post { keyboard().showSoftInput(field, 0); hint(why, warn) }
    }

    // ── Sair ──────────────────────────────────────────────────────────────────────────────────────────

    /** Leva o texto para o painel Registrar do app, com todos os campos. */
    private fun more() {
        WidgetStore.handOver(this, field.text.toString(), kind.kind)
        openApp("makima://makima/registrar")
    }

    private fun openApp(uri: String) {
        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage(packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        finishAndRemoveTask()
    }

    private fun close() {
        if (isFinishing) return
        keyboard().hideSoftInputFromWindow(field.windowToken, 0)
        box.animate().alpha(0f).translationY(dp(24).toFloat()).setDuration(CLOSE_MS).withEndAction { finishAndRemoveTask(); @Suppress("DEPRECATION") overridePendingTransition(0, 0) }
    }

    @Deprecated("O gesto de voltar fecha com o mesmo movimento do toque fora.")
    override fun onBackPressed() = close()

    companion object {
        private const val KIND = "capture_kind"
        private const val LIST = "capture_list"
        private const val DAY = "capture_day"
        private const val OPEN_MS = 200L
        private const val CLOSE_MS = 150L
        private const val READ_AFTER_MS = 350L
        private const val CONFIRM_MS = 4_000L
        private val RECORDS = setOf("expense", "income", "task", "note")
        private val DONE = mapOf("expense" to "Gasto salvo", "income" to "Receita salva", "task" to "Tarefa criada", "note" to "Nota criada")
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

        /** @param list "12" ou "12:Casa". O endereço separa um botão do outro para o Android. */
        fun intent(ctx: Context, kind: String, list: String?, day: String?): Intent = Intent(ctx, CaptureActivity::class.java)
            .setData(Uri.fromParts("makima-write", "$kind/${list.orEmpty()}/${day.orEmpty()}", null))
            .putExtra(KIND, kind).putExtra(LIST, list).putExtra(DAY, day)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
    }
}
