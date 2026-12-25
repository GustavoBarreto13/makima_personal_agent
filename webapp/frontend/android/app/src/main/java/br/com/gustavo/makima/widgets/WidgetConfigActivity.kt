package br.com.gustavo.makima.widgets

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Uma opção da lista de fontes de tarefas: o que vai em `source` e o nome que o usuário lê. */
private data class SourceOption(val source: String, val name: String, val group: String)

private val DEFAULT_SOURCES = listOf(
    SourceOption("view:myday", "Meu Dia", "Visões"),
    SourceOption("view:today", "Hoje + vencidas", "Visões"),
    SourceOption("view:next7", "Próximos 7 dias", "Visões"),
    SourceOption("view:inbox", "Caixa de entrada", "Visões"),
)

/**
 * Uma fonte da agenda, como na barra lateral do Calendário da Kaguya: `group` = "Makima" ou "Google" (um item por calendário do Google),
 * `color` = `#RRGGBB` (as mesmas prefs do Calendário: mudar aqui muda lá) e `on` = visível por padrão lá.
 */
private data class AgendaSource(val id: String, val name: String, val group: String, val color: String?, val on: Boolean)

// Plano B quando o servidor não responde ao abrir a configuração: as fontes da Makima, todas ligadas (sem calendários do Google).
private val DEFAULT_AGENDA_SOURCES = listOf("tasks" to "Tarefas e compromissos", "nami" to "Nami", "frieren" to "Frieren", "violet" to "Violet", "akane" to "Akane", "marin" to "Marin", "mai" to "Mai", "komi" to "Komi")
    .map { (id, name) -> AgendaSource(id, name, "Makima", null, true) }

/** As 12 cores de evento do Google Calendar — a paleta oferecida para cada calendário. */
private val CALENDAR_PALETTE = listOf("#D50000", "#E67C73", "#F4511E", "#F6BF26", "#33B679", "#0B8043", "#039BE5", "#3F51B5", "#7986CB", "#8E24AA", "#616161", "#795548")

private val AGENDA_PERIODS = listOf(1 to "Hoje", 7 to "7 dias", 14 to "14 dias", 30 to "30 dias", 90 to "90 dias", 180 to "180 dias")

/**
 * A tela que o Android abre ao soltar o widget na tela inicial (e ao tocar na engrenagem): escolhe a fonte, o período, o hábito
 * e o modo discreto — cada widget guarda a própria configuração (ver [WidgetStore.config]).
 */
class WidgetConfigActivity : ComponentActivity() {
    private var widgetId = AppWidgetManager.INVALID_APPWIDGET_ID

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setResult(Activity.RESULT_CANCELED) // voltar sem salvar não cria o widget
        widgetId = intent?.extras?.getInt(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID) ?: AppWidgetManager.INVALID_APPWIDGET_ID
        if (widgetId == AppWidgetManager.INVALID_APPWIDGET_ID) { finish(); return }

        val provider = AppWidgetManager.getInstance(this).getAppWidgetInfo(widgetId)?.provider?.className.orEmpty()
        val kind = when {
            provider.endsWith("TasksReceiver") -> SourceKey.KIND_TASKS
            provider.endsWith("AgendaReceiver") -> SourceKey.KIND_AGENDA
            provider.endsWith("HabitReceiver") -> "habit"
            provider.endsWith("NamiReceiver") -> SourceKey.KIND_NAMI
            else -> SourceKey.KIND_HABITS
        }
        val initial = WidgetStore.config(this, widgetId)

        setContent {
            val dark = isSystemInDarkTheme()
            val p = WidgetPalette.of("kaguya", dark)
            val scheme = if (dark) darkColorScheme(primary = p.accent, onPrimary = p.onAccent, background = p.card, surface = p.card, onSurface = p.ink1, onBackground = p.ink1)
            else lightColorScheme(primary = p.accent, onPrimary = p.onAccent, background = p.card, surface = p.card, onSurface = p.ink1, onBackground = p.ink1)
            MaterialTheme(colorScheme = scheme) {
                Surface(modifier = Modifier.fillMaxSize()) { ConfigScreen(kind, initial) { cfg -> save(cfg) } }
            }
        }
    }

    private fun save(cfg: JSONObject) {
        WidgetStore.saveConfig(this, widgetId, cfg)
        lifecycleScope.launch {
            WidgetUpdater.schedule(applicationContext)
            WidgetUpdater.refreshAllNow(applicationContext) // já mostra o dado novo (e redesenha com a configuração nova)
            setResult(Activity.RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId))
            finish()
        }
    }

    @Composable
    private fun ConfigScreen(kind: String, initial: JSONObject, onSave: (JSONObject) -> Unit) {
        var source by remember { mutableStateOf(initial.optString("source", "view:myday")) }
        var groupByDay by remember { mutableStateOf(initial.optBoolean("groupByDay")) }
        var days by remember { mutableStateOf(initial.optInt("days", SourceKey.DEFAULT_AGENDA_DAYS)) }
        var overdue by remember { mutableStateOf(initial.optBoolean("overdue", true)) }
        var agendaSources by remember { mutableStateOf(DEFAULT_AGENDA_SOURCES) }
        // Fontes marcadas. Vazio e sem escolha antiga = "as que o Calendário da Kaguya mostra" (os `on` do servidor).
        var picked by remember { mutableStateOf(initial.optString("sources", "").split(",").filter { it.isNotBlank() }.toSet()) }
        var habitId by remember { mutableStateOf(initial.optInt("habitId", -1)) }
        var colorFor by remember { mutableStateOf<AgendaSource?>(null) } // calendário cuja cor está sendo escolhida
        val scope = rememberCoroutineScope()
        var discreet by remember { mutableStateOf(initial.optBoolean("discreet")) }
        var sources by remember { mutableStateOf(DEFAULT_SOURCES) }
        var habits by remember { mutableStateOf(emptyList<Pair<Int, String>>()) }

        // As opções vêm do servidor (listas, filtros e tags do usuário). Sem rede, ficam só as visões fixas.
        LaunchedEffect(kind) {
            if (kind == SourceKey.KIND_TASKS) {
                (WidgetApi.get(this@WidgetConfigActivity, "/api/widgets/sources") as? ApiResult.Ok)?.json?.let { j ->
                    val out = DEFAULT_SOURCES.toMutableList()
                    for ((field, group) in listOf("lists" to "Listas", "filters" to "Filtros salvos", "tags" to "Tags")) {
                        val arr = j.optJSONArray(field) ?: continue
                        for (i in 0 until arr.length()) arr.getJSONObject(i).let { out += SourceOption(it.getString("source"), it.getString("name"), group) }
                    }
                    sources = out
                }
            } else if (kind == SourceKey.KIND_AGENDA) {
                (WidgetApi.get(this@WidgetConfigActivity, "/api/widgets/sources") as? ApiResult.Ok)?.json?.optJSONArray("agenda")?.let { arr ->
                    val list = (0 until arr.length()).map {
                        arr.getJSONObject(it).let { o -> AgendaSource(o.getString("id"), o.optString("name", o.getString("id")), o.optString("group", "Makima"), o.optStringOrNull("color"), o.optBoolean("on", true)) }
                    }
                    if (list.isNotEmpty()) agendaSources = list
                }
                // "gcal" (escolha antiga = todos os calendários do Google) vira a lista de calendários; sem escolha = o que o Calendário mostra.
                if (picked.isEmpty()) picked = agendaSources.filter { it.on }.map { it.id }.toSet()
                else if ("gcal" in picked) picked = picked - "gcal" + agendaSources.filter { it.group == "Google" && it.on }.map { it.id }
            } else if (kind == "habit") {
                (WidgetApi.refresh(this@WidgetConfigActivity, "habits") as? ApiResult.Ok)?.let { r ->
                    habits = parseHabits(r.json).items.map { it.id to it.name }
                    if (habitId < 0) habits.firstOrNull()?.let { habitId = it.first }
                }
            }
        }

        Column(modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Configurar widget", style = MaterialTheme.typography.headlineSmall)
            when (kind) {
                SourceKey.KIND_TASKS -> {
                    for (group in sources.map { it.group }.distinct()) {
                        Text(group, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                        for (s in sources.filter { it.group == group }) ChoiceRow(s.name, s.source == source) { source = s.source }
                    }
                    SwitchRow("Agrupar por dia", groupByDay) { groupByDay = it }
                }
                SourceKey.KIND_AGENDA -> {
                    Text("Período", style = MaterialTheme.typography.titleSmall)
                    for ((n, label) in AGENDA_PERIODS) ChoiceRow(label, days == n) { days = n }
                    SwitchRow("Mostrar tarefas atrasadas", overdue) { overdue = it }
                    Text("Como em Hoje na Kaguya: as tarefas abertas que venceram antes de hoje, no topo, com a caixinha de concluir.", style = MaterialTheme.typography.bodySmall)
                    Text("Mostrar", style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                    Text("Começa como o seu Calendário da Kaguya; desmarque o que não quiser ver. Toque na bolinha para trocar a cor (vale também no Calendário).", style = MaterialTheme.typography.bodySmall)
                    for (group in agendaSources.map { it.group }.distinct()) {
                        Text(group, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                        for (src in agendaSources.filter { it.group == group }) Row(
                            modifier = Modifier.fillMaxWidth().clickable { picked = if (src.id in picked) picked - src.id else picked + src.id },
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Checkbox(checked = src.id in picked, onCheckedChange = { picked = if (it) picked + src.id else picked - src.id })
                            Text(src.name, modifier = Modifier.weight(1f))
                            Box(
                                modifier = Modifier.size(28.dp).clip(CircleShape).background(hexColor(src.color) ?: MaterialTheme.colorScheme.outline).clickable { colorFor = src },
                            )
                        }
                    }
                }
                "habit" -> {
                    Text("Qual hábito", style = MaterialTheme.typography.titleSmall)
                    if (habits.isEmpty()) Text("Carregando os hábitos…", style = MaterialTheme.typography.bodySmall)
                    for ((id, name) in habits) ChoiceRow(name, id == habitId) { habitId = id }
                }
                SourceKey.KIND_NAMI -> Text("Mostra quanto está livre, quantas compras há pra conferir e um botão para lançar um gasto.", style = MaterialTheme.typography.bodyMedium)
                else -> Text("Mostra a semana dos seus hábitos. Um toque na bolinha de hoje marca o hábito.", style = MaterialTheme.typography.bodyMedium)
            }
            SwitchRow("Modo discreto", discreet) { discreet = it }
            Text(if (kind == SourceKey.KIND_NAMI) "Esconde o valor; mostra só a contagem." else "Esconde títulos e nomes; mostra só contagens.", style = MaterialTheme.typography.bodySmall)
            colorFor?.let { src ->
                AlertDialog(
                    onDismissRequest = { colorFor = null },
                    title = { Text("Cor de ${src.name}") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            for (row in CALENDAR_PALETTE.chunked(4)) Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                for (hex in row) Box(
                                    modifier = Modifier.size(44.dp).clip(CircleShape).background(hexColor(hex)!!).clickable {
                                        // Grava nas prefs do Calendário (as mesmas da Kaguya) e já mostra a nova cor na lista.
                                        agendaSources = agendaSources.map { if (it.id == src.id) it.copy(color = hex) else it }
                                        colorFor = null
                                        scope.launch { WidgetApi.post(this@WidgetConfigActivity, "/api/widgets/calendars/${src.id}", JSONObject().put("color", hex)) }
                                    },
                                )
                            }
                        }
                    },
                    confirmButton = { TextButton(onClick = { colorFor = null }) { Text("Fechar") } },
                )
            }
            Button(
                modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
                enabled = kind != "habit" || habitId >= 0,
                onClick = {
                    val cfg = JSONObject().put("discreet", discreet)
                    when (kind) {
                        SourceKey.KIND_TASKS -> cfg.put("source", source).put("groupByDay", groupByDay)
                        SourceKey.KIND_AGENDA -> {
                            // Igual ao padrão do Calendário = não guarda nada (acompanha o que o usuário mostrar/ocultar lá depois).
                            val defaults = agendaSources.filter { it.on }.map { it.id }.toSet()
                            cfg.put("days", days).put("overdue", overdue).put("sources", if (picked == defaults || picked.isEmpty()) "" else picked.sorted().joinToString(","))
                        }
                        "habit" -> cfg.put("habitId", habitId)
                    }
                    onSave(cfg)
                },
            ) { Text("Salvar") }
        }
    }

    @Composable
    private fun ChoiceRow(label: String, selected: Boolean, onClick: () -> Unit) {
        Row(modifier = Modifier.fillMaxWidth().clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically) {
            RadioButton(selected = selected, onClick = onClick)
            Text(label)
        }
    }

    @Composable
    private fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
        Row(modifier = Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(label, modifier = Modifier.weight(1f))
            Switch(checked = checked, onCheckedChange = onChange)
        }
    }
}
