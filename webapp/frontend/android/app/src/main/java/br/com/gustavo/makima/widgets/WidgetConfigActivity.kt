package br.com.gustavo.makima.widgets

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.roundToInt

/** Uma opção com um valor guardado e o nome que a pessoa lê. */
private data class Option(val value: String?, val name: String)

/**
 * Uma fonte da agenda, como na barra lateral do Calendário da Kaguya: `group` = "Makima" ou "Google" (um item por calendário do Google),
 * `color` = `#RRGGBB` (as mesmas prefs do Calendário: mudar aqui muda lá) e `on` = visível por padrão lá.
 */
private data class AgendaSource(val id: String, val name: String, val group: String, val color: String?, val on: Boolean)

// Plano B quando o servidor não responde ao abrir o ajuste: as fontes da Makima, todas ligadas (sem calendários do Google).
private val DEFAULT_AGENDA_SOURCES = listOf("tasks" to "Tarefas e compromissos", "nami" to "Nami", "frieren" to "Frieren", "violet" to "Violet", "akane" to "Akane", "marin" to "Marin", "mai" to "Mai", "komi" to "Komi")
    .map { (id, name) -> AgendaSource(id, name, "Makima", null, true) }

/** As 12 cores de evento do Google Calendar, com nome para o leitor de tela. */
private val CALENDAR_PALETTE = listOf("#D50000" to "Tomate", "#E67C73" to "Flamingo", "#F4511E" to "Tangerina", "#F6BF26" to "Banana", "#33B679" to "Sálvia", "#0B8043" to "Manjericão", "#039BE5" to "Pavão", "#3F51B5" to "Mirtilo", "#7986CB" to "Lavanda", "#8E24AA" to "Uva", "#616161" to "Grafite", "#795548" to "Cacau")

private val THEMES = listOf(Option("auto", "Igual ao celular"), Option("light", "Claro"), Option("dark", "Escuro"))
private val AGENDA_PERIODS = listOf(1 to "Hoje", 7 to "7 dias", 14 to "14 dias", 30 to "30 dias", 90 to "90 dias", 180 to "180 dias").map { (n, s) -> Option("$n", s) }
private val WHEN = listOf(Option("hoje", "Hoje"), Option("amanha", "Amanhã"), Option("semana", "7 dias"), Option("sem-data", "Sem data"), Option("todas", "Todas"))
private val PRIORITIES = listOf(Option(null, "Qualquer"), Option("3", "Alta"), Option("2", "Média"), Option("1", "Baixa"))
private val SPACES = listOf(Option(null, "Tudo"), Option("personal", "Pessoal"), Option("work", "Trabalho"))
private val SORTS = listOf(Option(null, "Data"), Option("priority", "Prioridade"), Option("time", "Hora"), Option("manual", "Como na lista"))

/**
 * A tela de ajuste de UM widget: abre ao soltá-lo na tela inicial, ao segurá-lo e escolher configurar, pelo filtro dele e
 * pela galeria do app. É a mesma em todos os casos.
 *
 * Tudo muda na hora, na prévia do alto e no widget. Cada mudança tem Desfazer. Os outros widgets não mudam (FR-024).
 */
class WidgetConfigActivity : ComponentActivity() {
    private var widgetId = AppWidgetManager.INVALID_APPWIDGET_ID

    /** O caminho de volta de cada mudança, da mais nova para a mais velha. */
    private val undo = mutableStateListOf<() -> Unit>()

    /** A configuração guardada. Trocar este valor redesenha a tela e a prévia. */
    private var raw by mutableStateOf(JSONObject())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        widgetId = intent?.extras?.getInt(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID) ?: AppWidgetManager.INVALID_APPWIDGET_ID
        val model = WidgetUpdater.modelOf(this, widgetId)
        if (model == null) { setResult(Activity.RESULT_CANCELED); finish(); return }
        // O widget já nasce com o padrão: sair desta tela sem mexer em nada também o deixa pronto.
        setResult(Activity.RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId))
        raw = WidgetStore.rawConfig(this, widgetId)

        setContent {
            val dark = isSystemInDarkTheme()
            val p = WidgetPalette.of("makima", dark)
            val scheme = if (dark) darkColorScheme(primary = p.accent, secondaryContainer = p.line, onPrimary = p.onAccent, background = p.card, surface = p.card, onSurface = p.ink1, onBackground = p.ink1)
            else lightColorScheme(primary = p.accent, secondaryContainer = p.line, onPrimary = p.onAccent, background = p.card, surface = p.card, onSurface = p.ink1, onBackground = p.ink1)
            MaterialTheme(colorScheme = scheme) { Surface(Modifier.fillMaxSize()) { Screen(model) } }
        }
    }

    override fun onStop() {
        super.onStop()
        // A fonte pode ter mudado: busca o dado novo.
        WidgetUpdater.refreshSoon(applicationContext)
    }

    /** Muda só o que a pessoa tocou: o que esta tela não mostra continua como estava. */
    private fun change(block: (JSONObject) -> Unit) {
        val before = raw.toString()
        undo.add { store(JSONObject(before)) }
        store(JSONObject(before).also(block))
    }

    private fun store(cfg: JSONObject) {
        raw = cfg
        WidgetStore.saveConfig(this, widgetId, cfg)
        WidgetUpdater.redrawOne(this, widgetId)
        // O dado da fonte escolhida ainda não está no aparelho: busca e redesenha, com a prévia junto.
        val key = WidgetUpdater.keyOf(this, widgetId) ?: return
        if (WidgetStore.cached(this, key) == null) lifecycleScope.launch {
            WidgetApi.refresh(this@WidgetConfigActivity, key)
            WidgetUpdater.redrawOne(this@WidgetConfigActivity, widgetId)
            if (raw.toString() == cfg.toString()) raw = JSONObject(cfg.toString())
        }
    }

    // ── A tela ────────────────────────────────────────────────────────────────────────────────────────

    @Composable
    private fun Screen(model: String) {
        val cfg = WidgetConfig.from(raw)
        Column(Modifier.fillMaxSize().safeDrawingPadding()) {
            Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 12.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(WidgetUpdater.nameOf(this@WidgetConfigActivity, model), style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f).semantics { heading() })
                if (undo.isNotEmpty()) TextButton(onClick = { undo.removeAt(undo.lastIndex)() }) { Text("Desfazer") }
                Button(onClick = { finish() }) { Text("Pronto") }
            }
            Preview()
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                when (model) {
                    "captura" -> CaptureOptions(cfg)
                    "tarefas" -> TaskOptions(cfg)
                    "agenda" -> AgendaOptions(cfg)
                    "continuar" -> ContinueOptions(cfg)
                    "habito" -> HabitOptions(cfg)
                }
                if (model != "captura") {
                    SwitchRow("Modo privado", when (model) {
                        "nami" -> "Esconde o valor."
                        "maomao" -> "Mostra só um botão de registrar."
                        else -> "Esconde títulos e nomes."
                    }, cfg.private && !(model == "nami" && cfg.reveal)) { on ->
                        // `discreet` era o nome antigo; `reveal` é o olho da Nami. Os dois saem para valer só a escolha de agora.
                        change { it.put("private", on); it.remove("discreet"); it.remove("reveal") }
                    }
                }
                Title("Tema")
                Chips(THEMES, cfg.theme) { v -> change { it.put("theme", v) } }
                Title("Transparência do fundo")
                Transparency(cfg.transparency)
            }
        }
    }

    /** O widget de verdade, desenhado pelo mesmo código da tela inicial. Toques aqui não fazem nada. */
    @Composable
    private fun Preview() {
        val now = raw // ler aqui faz a prévia mudar junto com a escolha
        val grid = remember { gridOf(this, widgetId) }
        Box(
            Modifier.fillMaxWidth().padding(20.dp, 12.dp).clip(RoundedCornerShape(24.dp)).background(MaterialTheme.colorScheme.onSurface.copy(alpha = .18f)).padding(16.dp),
            contentAlignment = Alignment.Center,
        ) {
            AndroidView(
                modifier = Modifier.widthIn(max = (grid.cols * 82).dp).fillMaxWidth().heightIn(max = (grid.rows * 86).coerceAtMost(240).dp).semantics { contentDescription = "Prévia do widget" },
                factory = { ctx -> object : FrameLayout(ctx) { override fun onInterceptTouchEvent(e: android.view.MotionEvent) = true } },
                update = { box ->
                    now.length()
                    box.removeAllViews()
                    runCatching { WidgetUpdater.preview(box.context, widgetId)?.let { box.addView(it.apply(box.context, box), ViewGroup.LayoutParams.MATCH_PARENT, (grid.rows * 86).coerceAtMost(240).dpx()) } }
                },
            )
        }
    }

    private fun Int.dpx() = (this * resources.displayMetrics.density).toInt()

    // ── Opções de cada widget ─────────────────────────────────────────────────────────────────────────

    @Composable
    private fun ColumnScope.CaptureOptions(cfg: WidgetConfig) {
        Title("Botões")
        Hint("Escolha até 4. Eles aparecem na ordem em que você marca.")
        for (k in CAPTURE_KINDS) {
            val on = k.id in cfg.buttons
            // O último botão não sai: um widget vazio não serve para nada.
            CheckRow(k.label, on, enabled = if (on) cfg.buttons.size > 1 else cfg.buttons.size < 4) {
                change { it.put("buttons", JSONArray(if (on) cfg.buttons - k.id else cfg.buttons + k.id)) }
            }
        }
    }

    @Composable
    private fun ColumnScope.TaskOptions(cfg: WidgetConfig) {
        var lists by remember { mutableStateOf(emptyList<Option>()) }
        var saved by remember { mutableStateOf(emptyList<Option>()) }
        var tags by remember { mutableStateOf(emptyList<Option>()) }
        LaunchedEffect(Unit) {
            val j = (WidgetApi.get(this@WidgetConfigActivity, "/api/widgets/sources") as? ApiResult.Ok)?.json ?: return@LaunchedEffect
            fun read(field: String, prefix: String) = j.optJSONArray(field).let { a -> (0 until (a?.length() ?: 0)).map { a!!.getJSONObject(it) } }
                .filter { it.optString("source").startsWith(prefix) }.map { Option(it.getString("source").removePrefix(prefix), it.optString("name")) }
            lists = read("lists", "project:"); saved = read("filters", "filter:"); tags = read("tags", "tag:")
        }
        val day = cfg.view == "day"
        Title("O que mostrar")
        Chips(listOf(Option("day", "Meu dia"), Option("list", "Uma lista com filtros")), cfg.view) { v ->
            change { it.put("view", v); if (v == "list" && cfg.filters.isEmpty() && !it.has("source")) filter(it, mapOf("when" to "hoje"), lists, saved, tags) }
        }
        if (day) return Hint("Até três prioridades, e o resto recolhido.")

        // O widget antigo guardava uma fonte só (`source`). Ela vale até a pessoa escolher um filtro aqui.
        fun set(key: String, value: String?) = change { filter(it, if (value == null) cfg.filters - key else cfg.filters + (key to value), lists, saved, tags) }
        val any = Option(null, "Todas")
        Title("Quando")
        Chips(WHEN, cfg.filters["when"] ?: if (cfg.filters.isEmpty()) "" else "todas") { set("when", it) }
        if (lists.isNotEmpty()) { Title("Lista"); Chips(listOf(any) + lists, cfg.filters["list_id"]) { set("list_id", it) } }
        if (tags.isNotEmpty()) { Title("Etiqueta"); Chips(listOf(any) + tags, cfg.filters["tag"]) { set("tag", it) } }
        if (saved.isNotEmpty()) { Title("Filtro salvo"); Chips(listOf(Option(null, "Nenhum")) + saved, cfg.filters["saved"]) { set("saved", it) } }
        Title("Prioridade")
        Chips(PRIORITIES, cfg.filters["priority"]) { set("priority", it) }
        Title("Espaço")
        Chips(SPACES, cfg.filters["space"]) { set("space", it) }
        Title("Ordem")
        Chips(SORTS, cfg.sort) { v -> change { if (v == null) it.remove("sort") else it.put("sort", v) } }
    }

    /** Guarda os filtros e o nome que aparece no alto do widget ("Hoje · Casa"). */
    private fun filter(o: JSONObject, filters: Map<String, String>, lists: List<Option>, saved: List<Option>, tags: List<Option>) {
        o.put("filters", JSONObject(filters))
        fun name(all: List<Option>, key: String) = filters[key]?.let { v -> all.firstOrNull { it.value == v }?.name }
        val title = listOfNotNull(name(WHEN, "when")?.takeIf { it != "Todas" }, name(saved, "saved"), name(lists, "list_id"), name(tags, "tag"), name(PRIORITIES, "priority")?.let { "Prioridade " + it.lowercase() }, name(SPACES, "space"))
        o.put("title", title.take(2).joinToString(" · ").ifEmpty { "Tarefas" })
    }

    @Composable
    private fun ColumnScope.AgendaOptions(cfg: WidgetConfig) {
        var sources by remember { mutableStateOf(DEFAULT_AGENDA_SOURCES) }
        var colorFor by remember { mutableStateOf<AgendaSource?>(null) } // calendário cuja cor está sendo escolhida
        LaunchedEffect(Unit) {
            val a = (WidgetApi.get(this@WidgetConfigActivity, "/api/widgets/sources") as? ApiResult.Ok)?.json?.optJSONArray("agenda") ?: return@LaunchedEffect
            (0 until a.length()).map { a.getJSONObject(it).let { o -> AgendaSource(o.getString("id"), o.optString("name", o.getString("id")), o.optString("group", "Makima"), o.optStringOrNull("color"), o.optBoolean("on", true)) } }
                .takeIf { it.isNotEmpty() }?.let { sources = it }
        }
        val defaults = sources.filter { it.on }.map { it.id }.toSet()
        // Vazio = as que o Calendário da Kaguya mostra. "gcal" (escolha antiga) = todos os calendários do Google.
        val picked = cfg.sources.split(",").filter(String::isNotBlank).toSet().let { s ->
            when { s.isEmpty() -> defaults; "gcal" in s -> s - "gcal" + sources.filter { it.group == "Google" && it.on }.map { it.id }; else -> s }
        }
        Title("Visão")
        val month = cfg.view == "month"
        Chips(listOf(Option("list", "Lista"), Option("month", "Mês")), if (month) "month" else "list") { v -> change { it.put("view", v) } }
        if (!month) { Title("Período"); Chips(AGENDA_PERIODS, "${cfg.days}") { v -> change { it.put("days", v!!.toInt()) } } }
        for (group in sources.map { it.group }.distinct()) {
            Title(if (group == "Google") "Calendários do Google" else "Da Makima")
            for (s in sources.filter { it.group == group }) {
                val on = s.id in picked
                CheckRow(s.name, on, enabled = !on || picked.size > 1, end = {
                    Box(Modifier.size(48.dp).clip(CircleShape).clickable(role = Role.Button) { colorFor = s }.semantics { contentDescription = "Cor de ${s.name}" }, contentAlignment = Alignment.Center) {
                        Box(Modifier.size(24.dp).clip(CircleShape).background(hexColor(s.color) ?: MaterialTheme.colorScheme.outline))
                    }
                }) {
                    val next = if (on) picked - s.id else picked + s.id
                    // Igual ao padrão do Calendário = não guarda nada: acompanha o que a pessoa mostrar ou ocultar lá depois.
                    change { it.put("sources", if (next == defaults) "" else next.sorted().joinToString(",")) }
                }
            }
        }
        colorFor?.let { src ->
            fun paint(hex: String) {
                sources = sources.map { if (it.id == src.id) it.copy(color = hex) else it }
                lifecycleScope.launch { WidgetApi.post(this@WidgetConfigActivity, "/api/widgets/calendars/${src.id}", JSONObject().put("color", hex)); WidgetUpdater.refreshSoon(applicationContext) }
            }
            AlertDialog(
                onDismissRequest = { colorFor = null },
                title = { Text("Cor de ${src.name}") },
                text = {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Muda também no Calendário da Kaguya.")
                        for (line in CALENDAR_PALETTE.chunked(4)) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            for ((hex, name) in line) Box(
                                Modifier.size(48.dp).clip(CircleShape).background(hexColor(hex)!!).clickable(role = Role.Button) {
                                    src.color?.let { old -> undo.add { paint(old) } }
                                    paint(hex)
                                    colorFor = null
                                }.semantics { contentDescription = name },
                            )
                        }
                    }
                },
                confirmButton = { TextButton(onClick = { colorFor = null }) { Text("Fechar") } },
            )
        }
    }

    @Composable
    private fun ColumnScope.ContinueOptions(cfg: WidgetConfig) {
        var works by remember { mutableStateOf(emptyList<Option>()) }
        LaunchedEffect(Unit) {
            val a = (WidgetApi.get(this@WidgetConfigActivity, "/api/widgets/continue") as? ApiResult.Ok)?.json?.optJSONArray("items") ?: return@LaunchedEffect
            works = (0 until a.length()).map { a.getJSONObject(it) }.map { Option(it.optString("agent") + ":" + it.optString("ref"), it.optString("title")) }
        }
        Title("O que mostrar")
        Chips(listOf(Option(null, "O mais recente")) + works, cfg.target) { v -> change { if (v == null) it.remove("target") else it.put("target", v) } }
    }

    @Composable
    private fun ColumnScope.HabitOptions(cfg: WidgetConfig) {
        var habits by remember { mutableStateOf(emptyList<Option>()) }
        LaunchedEffect(Unit) {
            (WidgetApi.refresh(this@WidgetConfigActivity, "habits") as? ApiResult.Ok)?.let { r -> habits = parseHabits(r.json).items.map { Option("${it.id}", it.name) } }
        }
        Title("Qual hábito")
        if (habits.isEmpty()) Hint("Buscando seus hábitos.")
        Chips(habits, if (cfg.habitId < 0) habits.firstOrNull()?.value else "${cfg.habitId}") { v -> change { it.put("habitId", v!!.toInt()) } }
    }

    // ── Peças ─────────────────────────────────────────────────────────────────────────────────────────

    @Composable
    private fun Title(text: String) = Text(text, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 12.dp, bottom = 2.dp).semantics { heading() })

    @Composable
    private fun Hint(text: String) = Text(text, style = MaterialTheme.typography.bodySmall)

    /** Uma escolha entre várias, em botões que quebram a linha. */
    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    private fun Chips(options: List<Option>, selected: String?, onPick: (String?) -> Unit) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (o in options) {
                val on = o.value == selected
                val shape = RoundedCornerShape(16.dp)
                Box(
                    Modifier.heightIn(min = 48.dp).clip(shape)
                        .then(if (on) Modifier.background(MaterialTheme.colorScheme.primary) else Modifier.border(1.dp, MaterialTheme.colorScheme.outline, shape))
                        .selectable(on, role = Role.RadioButton) { if (!on) onPick(o.value) }.padding(horizontal = 16.dp),
                    contentAlignment = Alignment.Center,
                ) { Text(o.name, color = if (on) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface) }
            }
        }
    }

    @Composable
    private fun CheckRow(label: String, on: Boolean, enabled: Boolean, end: @Composable () -> Unit = {}, onTap: () -> Unit) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.weight(1f).heightIn(min = 48.dp).toggleable(on, enabled, Role.Checkbox) { onTap() }, verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = on, onCheckedChange = null, enabled = enabled, modifier = Modifier.padding(end = 12.dp))
                Text(label)
            }
            end()
        }
    }

    @Composable
    private fun SwitchRow(label: String, detail: String, on: Boolean, onChange: (Boolean) -> Unit) {
        Row(Modifier.fillMaxWidth().padding(top = 12.dp).heightIn(min = 48.dp).toggleable(on, role = Role.Switch, onValueChange = onChange), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) { Text(label); Hint(detail) }
            Switch(checked = on, onCheckedChange = null)
        }
    }

    /** De 10 em 10, até 60%: acima disso o texto some em cima da foto da tela inicial. Grava ao soltar o dedo. */
    @Composable
    private fun Transparency(value: Int) {
        var now by remember(value) { mutableStateOf(value.toFloat()) }
        Slider(
            value = now, onValueChange = { now = it }, valueRange = 0f..WidgetConfig.MAX_TRANSPARENCY.toFloat(), steps = 5,
            onValueChangeFinished = { now.roundToInt().let { n -> if (n != value) change { it.put("transparency", n) } } },
            modifier = Modifier.semantics { contentDescription = "Transparência do fundo" },
        )
        Hint("${now.roundToInt()}%")
    }
}
