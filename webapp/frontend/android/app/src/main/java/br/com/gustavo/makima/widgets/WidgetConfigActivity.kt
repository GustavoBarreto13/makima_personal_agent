package br.com.gustavo.makima.widgets

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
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

private val AGENDA_KINDS = listOf("task" to "Tarefas", "event" to "Eventos", "birthday" to "Aniversários", "bill" to "Finanças", "session" to "Cinema")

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
        var days by remember { mutableStateOf(initial.optInt("days", 7)) }
        var kinds by remember { mutableStateOf(initial.optString("kinds", SourceKey.ALL_AGENDA_KINDS).split(",").filter { it.isNotBlank() }.toSet()) }
        var habitId by remember { mutableStateOf(initial.optInt("habitId", -1)) }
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
                    for ((n, label) in listOf(1 to "Hoje", 3 to "3 dias", 7 to "7 dias")) ChoiceRow(label, days == n) { days = n }
                    Text("Mostrar", style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                    for ((k, label) in AGENDA_KINDS) Row(
                        modifier = Modifier.fillMaxWidth().clickable { kinds = if (k in kinds) kinds - k else kinds + k },
                        verticalAlignment = Alignment.CenterVertically,
                    ) { Checkbox(checked = k in kinds, onCheckedChange = { kinds = if (it) kinds + k else kinds - k }); Text(label) }
                }
                "habit" -> {
                    Text("Qual hábito", style = MaterialTheme.typography.titleSmall)
                    if (habits.isEmpty()) Text("Carregando os hábitos…", style = MaterialTheme.typography.bodySmall)
                    for ((id, name) in habits) ChoiceRow(name, id == habitId) { habitId = id }
                }
                else -> Text("Mostra a semana dos seus hábitos. Um toque na bolinha de hoje marca o hábito.", style = MaterialTheme.typography.bodyMedium)
            }
            SwitchRow("Modo discreto", discreet) { discreet = it }
            Text("Esconde títulos e nomes; mostra só contagens.", style = MaterialTheme.typography.bodySmall)
            Button(
                modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
                enabled = kind != "habit" || habitId >= 0,
                onClick = {
                    val cfg = JSONObject().put("discreet", discreet)
                    when (kind) {
                        SourceKey.KIND_TASKS -> cfg.put("source", source).put("groupByDay", groupByDay)
                        SourceKey.KIND_AGENDA -> cfg.put("days", days).put("kinds", kinds.joinToString(",").ifBlank { SourceKey.ALL_AGENDA_KINDS })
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
