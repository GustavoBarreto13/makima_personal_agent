package br.com.gustavo.makima.widgets

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

private val SP: TimeZone = TimeZone.getTimeZone("America/Sao_Paulo")

/** "AAAA-MM-DD" de hoje + [offset] dias, no fuso do usuário (UTC-3) — nunca o do aparelho em viagem nem UTC. */
fun dayKey(offset: Int = 0, now: Long = System.currentTimeMillis()): String {
    val c = Calendar.getInstance(SP).apply { timeInMillis = now; add(Calendar.DAY_OF_MONTH, offset) }
    return "%04d-%02d-%02d".format(Locale.ROOT, c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))
}

/** "HH:MM" no fuso do usuário, para o rodapé "atualizado às". */
fun clockLabel(ms: Long): String = SimpleDateFormat("HH:mm", Locale("pt", "BR")).apply { timeZone = SP }.format(Date(ms))

private val DOW = arrayOf("dom", "seg", "ter", "qua", "qui", "sex", "sáb")

/** Índice do dia da semana (0 = domingo) de uma data "AAAA-MM-DD". */
fun dowOf(day: String): Int {
    val (y, m, d) = day.split("-").map { it.toInt() }
    return Calendar.getInstance(SP).apply { clear(); set(y, m - 1, d) }.get(Calendar.DAY_OF_WEEK) - 1
}

fun dowShort(day: String) = DOW[dowOf(day)]

/** "AAAA-MM-DD" deslocado em [n] dias (a conta é do calendário, então vira mês e ano certo). */
fun shiftDay(day: String, n: Int): String {
    val (y, m, d) = day.split("-").map { it.toInt() }
    val c = Calendar.getInstance(SP).apply { clear(); set(y, m - 1, d); add(Calendar.DAY_OF_MONTH, n) }
    return "%04d-%02d-%02d".format(Locale.ROOT, c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))
}

private val MONTHS = arrayOf("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")

/** Data curta para o que ficou para trás: "Ontem" ou "qua 25" até uma semana atrás; antes disso o mês entra ("16 out"). */
fun pastLabel(day: String, today: String = dayKey()): String {
    val near = (1..7).any { shiftDay(today, -it) == day }
    return if (near) (dayLabel(day, today) ?: day) else "${day.takeLast(2).toInt()} ${MONTHS[day.substring(5, 7).toInt() - 1]}"
}

/** Rótulo do dia para a lista: Hoje, Amanhã, Ontem ou "qua 3" — sempre relativo a [today], não ao relógio do aparelho. */
fun dayLabel(day: String?, today: String = dayKey()): String? {
    if (day == null) return null
    return when (day) {
        today -> "Hoje"
        shiftDay(today, 1) -> "Amanhã"
        shiftDay(today, -1) -> "Ontem"
        else -> "${dowShort(day)} ${day.takeLast(2).toInt()}"
    }
}

// ── Tarefas ───────────────────────────────────────────────────────────────────────────────────────────

data class TaskItem(val id: Int, val title: String, val due: String?, val time: String?, val priority: Int, val late: Boolean)
data class TasksPayload(val title: String, val total: Int, val late: Int, val items: List<TaskItem>)

fun parseTasks(o: JSONObject): TasksPayload {
    val arr = o.optJSONArray("items") ?: JSONArray()
    val items = (0 until arr.length()).map { i ->
        val t = arr.getJSONObject(i)
        TaskItem(t.getInt("id"), t.optString("title"), t.optStringOrNull("due"), t.optStringOrNull("time"), t.optInt("priority"), t.optBoolean("late"))
    }
    return TasksPayload(o.optString("title", "Tarefas"), o.optInt("total", items.size), o.optInt("late"), items)
}

// ── Agenda ────────────────────────────────────────────────────────────────────────────────────────────

/** `color` = `#RRGGBB` do calendário de origem (a mesma do Calendário da Kaguya); `id` só nas tarefas (abre a tarefa). */
data class AgendaItem(val kind: String, val title: String, val time: String?, val source: String, val end: String? = null, val loc: String? = null, val color: String? = null, val id: Int? = null)
data class AgendaDay(val date: String, val items: List<AgendaItem>)

/** `overdue` = tarefas abertas vencidas antes de hoje (como a Kaguya mostra em Hoje), mais antigas primeiro. */
data class AgendaPayload(val days: List<AgendaDay>, val overdue: List<TaskItem>)

fun parseAgenda(o: JSONObject): AgendaPayload {
    val days = o.optJSONArray("days") ?: JSONArray()
    val late = o.optJSONArray("overdue") ?: JSONArray()
    val overdue = (0 until late.length()).map { i -> late.getJSONObject(i).let { TaskItem(it.getInt("id"), it.optString("title"), it.optStringOrNull("due"), it.optStringOrNull("time"), it.optInt("priority"), true) } }
    val parsed = (0 until days.length()).map { i ->
        val d = days.getJSONObject(i)
        val arr = d.optJSONArray("items") ?: JSONArray()
        AgendaDay(d.getString("date"), (0 until arr.length()).map { j ->
            val it = arr.getJSONObject(j)
            AgendaItem(it.optString("kind"), it.optString("title"), it.optStringOrNull("time"), it.optString("source"), it.optStringOrNull("end"), it.optStringOrNull("loc"), it.optStringOrNull("color"), if (it.isNull("id") || !it.has("id")) null else it.optInt("id"))
        })
    }
    return AgendaPayload(parsed, overdue)
}

// ── Hábitos ───────────────────────────────────────────────────────────────────────────────────────────

/** `week` tem 7 estados (domingo → sábado): done · miss · off · pending · future. */
data class HabitItem(val id: Int, val name: String, val color: String?, val consistency: Int, val recentDone: Int, val recentTotal: Int, val doneToday: Boolean, val week: List<String>)
data class HabitsPayload(val items: List<HabitItem>, val todayIndex: Int)

fun parseHabits(o: JSONObject): HabitsPayload {
    val arr = o.optJSONArray("items") ?: JSONArray()
    val items = (0 until arr.length()).map { i ->
        val h = arr.getJSONObject(i)
        val w = h.optJSONArray("week") ?: JSONArray()
        HabitItem(
            h.getInt("id"), h.optString("name"), h.optStringOrNull("color"), h.optInt("consistency"),
            h.optInt("recent_done"), h.optInt("recent_total"), h.optBoolean("done_today"),
            (0 until w.length()).map { w.getString(it) },
        )
    }
    return HabitsPayload(items, o.optInt("today_index"))
}

/** `optString` devolve "null" para JSON null; aqui null vira null de verdade. */
fun JSONObject.optStringOrNull(name: String): String? = if (isNull(name) || !has(name)) null else getString(name).ifBlank { null }

// ── Nami (spec 092) ───────────────────────────────────────────────────────────────────────────────────

/** `value` e `label` chegam prontos ("R$ 210,50", "livre esta semana") ou nulos no modo discreto; `inbox` = compras na caixa. */
data class NamiPayload(val value: String?, val label: String?, val inbox: Int)

fun parseNami(o: JSONObject) = NamiPayload(o.optStringOrNull("value"), o.optStringOrNull("label"), o.optInt("inbox"))

/** Modo discreto: o dinheiro e o rótulo ("passou do que entra") somem da tela inicial; a contagem fica. */
fun discreetNami(p: NamiPayload, discreet: Boolean): NamiPayload = if (discreet) p.copy(value = null, label = null) else p

const val HIDDEN_VALUE = "R$ •••••"

fun inboxLabel(n: Int): String? = if (n > 0) "$n pra conferir" else null

/** Lançar um gasto funciona sem internet (o app guarda e envia depois): o botão só some quando falta entrar na conta. */
fun canAddExpense(load: Load<*>): Boolean = load != Load.NeedsLogin
