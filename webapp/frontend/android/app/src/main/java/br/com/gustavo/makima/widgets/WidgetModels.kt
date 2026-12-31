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

/** Quanto falta para a meia-noite de São Paulo, com um segundo de folga. */
fun msToMidnight(now: Long = System.currentTimeMillis()): Long = Calendar.getInstance(SP).run {
    timeInMillis = now
    add(Calendar.DAY_OF_MONTH, 1); set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 1); set(Calendar.MILLISECOND, 0)
    timeInMillis - now
}

/** Instante com o fuso de São Paulo, como o servidor espera: "2026-12-02T23:50:00-03:00". */
fun isoSaoPaulo(ms: Long): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.ROOT).apply { timeZone = SP }.format(Date(ms))

/** O caminho de volta: "2026-12-02T23:50:00-03:00" (com ou sem frações de segundo) em milissegundos. Ilegível = nulo. */
fun instantMs(iso: String): Long? = runCatching {
    SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.ROOT).parse(iso.replace(Regex("\\.\\d+"), ""))!!.time
}.getOrNull()

private val DOW = arrayOf("dom", "seg", "ter", "qua", "qui", "sex", "sáb")

/** Índice do dia da semana (0 = domingo) de uma data "AAAA-MM-DD". */
fun dowOf(day: String): Int {
    val (y, m, d) = day.split("-").map { it.toInt() }
    return Calendar.getInstance(SP).apply { clear(); set(y, m - 1, d) }.get(Calendar.DAY_OF_WEEK) - 1
}

fun dowShort(day: String) = DOW[dowOf(day)]

private val DOW_LONG = arrayOf("domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado")
fun dowLong(day: String) = DOW_LONG[dowOf(day)]

private val MONTHS = arrayOf("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")

/** "Dezembro", ou "Janeiro de 2027" quando o ano não é o de [today]. Aceita "AAAA-MM" e "AAAA-MM-DD". */
fun monthName(month: String, today: String = dayKey()): String =
    MONTHS[month.substring(5, 7).toInt() - 1] + if (month.take(4) == today.take(4)) "" else " de ${month.take(4)}"

/** "AAAA-MM" deslocado em [n] meses. */
fun shiftMonth(month: String, n: Int): String {
    val at = month.take(4).toInt() * 12 + month.substring(5, 7).toInt() - 1 + n
    return "%04d-%02d".format(Locale.ROOT, at / 12, at % 12 + 1)
}

/** "AAAA-MM-DD" deslocado em [n] dias (a conta é do calendário, então vira mês e ano certo). */
fun shiftDay(day: String, n: Int): String {
    val (y, m, d) = day.split("-").map { it.toInt() }
    val c = Calendar.getInstance(SP).apply { clear(); set(y, m - 1, d); add(Calendar.DAY_OF_MONTH, n) }
    return "%04d-%02d-%02d".format(Locale.ROOT, c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))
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

data class TaskItem(
    val id: Int, val title: String, val due: String?, val time: String?, val priority: Int, val late: Boolean, val done: Boolean = false,
    val list: String? = null, val tags: List<String> = emptyList(),
    /** Pagar também lança a despesa: a caixinha abre a tarefa no app, onde o valor é conferido. */
    val payment: Boolean = false,
    /** Item de saúde: o servidor já trocou o título. */
    val private: Boolean = false,
)
data class TasksPayload(val title: String, val total: Int, val late: Int, val items: List<TaskItem>)

fun parseTasks(o: JSONObject): TasksPayload {
    val arr = o.optJSONArray("items") ?: JSONArray()
    val items = taskItems(arr)
    return TasksPayload(o.optString("title", "Tarefas"), o.optInt("total", items.size), o.optInt("late"), items)
}

private fun taskItems(arr: JSONArray?): List<TaskItem> = (0 until (arr?.length() ?: 0)).map { i ->
    val t = arr!!.getJSONObject(i)
    val tags = t.optJSONArray("tags")
    TaskItem(
        t.getInt("id"), t.optString("title"), t.optStringOrNull("due") ?: t.optStringOrNull("day"), t.optStringOrNull("time"), t.optInt("priority"), t.optBoolean("late"), t.optBoolean("done"),
        t.optJSONObject("list")?.optStringOrNull("name"), (0 until (tags?.length() ?: 0)).map { tags!!.getString(it) }, t.optBoolean("payment"), t.optBoolean("private"),
    )
}

/** Meu dia: até três prioridades, o que cabe se sobrar energia e amanhã. */
data class DayPayload(val priorities: List<TaskItem>, val more: List<TaskItem>, val moreCount: Int, val tomorrow: List<TaskItem>)

fun parseDay(o: JSONObject): DayPayload {
    // Uma busca nova pode trazer a próxima prioridade enquanto a concluída ainda está na tela: nunca passam de três.
    val all = taskItems(o.optJSONArray("priorities"))
    val room = 3 - all.count { it.done }
    var open = 0
    return DayPayload(all.filter { it.done || ++open <= room }, taskItems(o.optJSONArray("more")), o.optInt("more_count"), taskItems(o.optJSONArray("tomorrow")))
}

/** Uma linha da lista de Tarefas. */
sealed interface TaskRow {
    /** Título de grupo. [key] é o que fica guardado quando a pessoa abre ou recolhe. */
    data class Head(val key: String, val label: String, val count: Int, val open: Boolean) : TaskRow
    data class Item(val t: TaskItem) : TaskRow
    /** "Mais N na Kaguya". */
    data class More(val key: String, val n: Int) : TaskRow
}

/** Cada grupo mostra cinco linhas numa lista, e dez em "Se sobrar energia". */
private const val GROUP_ROWS = 5

private fun group(key: String, label: String, items: List<TaskItem>, total: Int, open: Boolean, limit: Int): List<TaskRow> = buildList {
    if (items.isEmpty()) return@buildList
    add(TaskRow.Head(key, label, total, open))
    if (!open) return@buildList
    items.take(limit).forEach { add(TaskRow.Item(it)) }
    (total - minOf(limit, items.size)).takeIf { it > 0 }?.let { add(TaskRow.More(key, it)) }
}

/** @param open Grupos abertos; nulo = a pessoa nunca mexeu, e só o primeiro está aberto. */
fun dayRows(p: DayPayload, open: Set<String>?): List<TaskRow> =
    group("today", "Hoje", p.priorities, p.priorities.size, open?.contains("today") ?: true, 3) +
        group("more", "Se sobrar energia", p.more, maxOf(p.moreCount, p.more.size), open?.contains("more") ?: false, 10) +
        group("tomorrow", "Amanhã", p.tomorrow, p.tomorrow.size, open?.contains("tomorrow") ?: false, GROUP_ROWS)

/** Uma lista ou filtro, em grupos por dia. O que ficou de dias anteriores entra em Hoje, sem data nem aviso (FR-023). */
fun listRows(items: List<TaskItem>, sort: String?, open: Set<String>?, today: String): List<TaskRow> {
    val sorted = when (sort) {
        "priority" -> items.sortedByDescending { it.priority }
        "time" -> items.sortedBy { it.time ?: "99" }
        else -> items
    }
    fun keyOf(t: TaskItem) = when {
        t.due == null -> "none"
        t.due <= today -> today
        t.due <= shiftDay(today, 6) -> t.due
        else -> "later"
    }
    val groups = sorted.groupBy(::keyOf)
    val order = groups.keys.sortedBy { when (it) { "later" -> "9998"; "none" -> "9999"; else -> it } }
    return order.flatMapIndexed { i, key ->
        val label = when (key) { "later" -> "Depois"; "none" -> "Sem data"; today -> "Hoje"; shiftDay(today, 1) -> "Amanhã"; else -> dowLong(key).replaceFirstChar(Char::uppercase) }
        // O dia guardado é o nome, não a data: quem recolheu "Amanhã" quer "Amanhã" recolhido amanhã também.
        val id = when (key) { today -> "today"; shiftDay(today, 1) -> "tomorrow"; "later", "none" -> key; else -> dowShort(key) }
        val list = groups.getValue(key)
        group(id, label, list, list.size, open?.contains(id) ?: (i == 0), GROUP_ROWS)
    }
}

/** "Casa · Média · #mercado": a prioridade vai escrita, para não depender só da cor. */
fun detailOf(t: TaskItem, full: Boolean, timeToo: Boolean = false): String? = listOfNotNull(
    if (timeToo) t.time else null, if (full) t.list else null,
    if (full) when (t.priority) { 3 -> "Alta"; 2 -> "Média"; 1 -> "Baixa"; else -> null } else null,
).plus(if (full) t.tags.take(2).map { "#$it" } else emptyList()).joinToString(" · ").ifBlank { null }

// ── Agenda ────────────────────────────────────────────────────────────────────────────────────────────

/** `color` = `#RRGGBB` do calendário de origem (a mesma do Calendário da Kaguya); `id` só nas tarefas (abre a tarefa). */
data class AgendaItem(val kind: String, val title: String, val time: String?, val source: String, val end: String? = null, val loc: String? = null, val color: String? = null, val id: Int? = null, val done: Boolean = false, val part: String? = null, val private: Boolean = false)
data class AgendaDay(val date: String, val items: List<AgendaItem>)

data class AgendaPayload(val days: List<AgendaDay>) {
    /** Sem os itens de agentes protegidos (spec 100): a conta da Nami, o aniversário da Komi. */
    fun without(agents: Set<String>) = if (agents.isEmpty()) this else AgendaPayload(days.map { d -> d.copy(items = d.items.filter { it.source !in agents }) })
}

fun parseAgenda(o: JSONObject): AgendaPayload {
    val days = o.optJSONArray("days") ?: JSONArray()
    val parsed = (0 until days.length()).map { i ->
        val d = days.getJSONObject(i)
        val arr = d.optJSONArray("items") ?: JSONArray()
        AgendaDay(d.getString("date"), (0 until arr.length()).map { j ->
            val it = arr.getJSONObject(j)
            AgendaItem(it.optString("kind"), it.optString("title"), it.optStringOrNull("time"), it.optString("source"), it.optStringOrNull("end"), it.optStringOrNull("loc"), it.optStringOrNull("color"), if (it.isNull("id") || !it.has("id")) null else it.optInt("id"), it.optBoolean("done"), it.optStringOrNull("part"), it.optBoolean("private"))
        })
    }
    return AgendaPayload(parsed)
}

/** Uma linha da Agenda. Cada dia e cada bloco é um item próprio, para a lista rolar sem pulos. */
sealed interface AgendaRow {
    data class Day(val date: String) : AgendaRow
    data class Block(val date: String, val item: AgendaItem, val past: Boolean, val n: Int) : AgendaRow
    /** A linha do agora. */
    data object Now : AgendaRow
    /** "Nada marcado hoje". */
    data object Free : AgendaRow
}

/** Texto de horário como no Google Agenda: "14:00 – 15:00", ou só o início quando não há fim. */
fun timeLabel(item: AgendaItem): String? = item.time?.let { t -> if (item.end != null && item.end != t) "$t – ${item.end}" else t }

/** Acabou? Vale o fim; sem fim, a hora em que começou. Dia inteiro nunca "acaba". Tarefa também não: ela espera. */
private fun ended(i: AgendaItem, clock: String) = i.kind != "task" && i.time != null && (i.end?.takeIf { it > i.time } ?: i.time) <= clock

/**
 * As linhas da lista. Dias sem nada somem, menos hoje.
 *
 * @param clock Agora, "HH:MM", para a linha do agora e para clarear o que já acabou.
 */
fun agendaRows(days: List<AgendaDay>, today: String, clock: String): List<AgendaRow> = buildList {
    for (d in days) {
        if (d.date < today || (d.items.isEmpty() && d.date != today)) continue
        add(AgendaRow.Day(d.date))
        if (d.items.isEmpty()) { add(AgendaRow.Free); continue }
        val sorted = d.items.sortedBy { it.time ?: "" } // dia inteiro primeiro; o resto por horário
        // Entre o último que começou e o próximo. Sem nenhum horário no dia, a linha não diria nada.
        val nowAt = if (d.date == today && sorted.any { it.time != null }) sorted.indexOfFirst { it.time != null && it.time > clock }.let { if (it < 0) sorted.size else it } else -1
        sorted.forEachIndexed { n, item ->
            if (n == nowAt) add(AgendaRow.Now)
            add(AgendaRow.Block(d.date, item, past = d.date == today && ended(item, clock), n = n))
        }
        if (nowAt == sorted.size) add(AgendaRow.Now)
    }
}

/** O widget pequeno: hoje e o próximo que ainda não acabou. Sem nada à frente hoje, o próximo dia que tem algo. */
fun nextBlock(days: List<AgendaDay>, today: String, clock: String): AgendaRow.Block? {
    val rows = agendaRows(days, today, clock).filterIsInstance<AgendaRow.Block>().filter { !it.past && !it.item.done }
    return rows.firstOrNull { it.item.time != null && it.item.kind != "task" && it.date == rows.first().date } ?: rows.firstOrNull()
}

// ── Maomao ────────────────────────────────────────────────────────────────────────────────────────────

/** [state] é `open` (sem anotação), `planned` ou `noted`. Nada além disso sai da Maomao. */
data class CarePayload(val blocks: Map<String, String>, val waterMl: Int, val bottle: Pair<Int, Int>?)

fun parseCare(o: JSONObject): CarePayload {
    val a = o.optJSONArray("blocks") ?: JSONArray()
    val b = o.optJSONArray("bottles")?.optJSONObject(0)
    return CarePayload((0 until a.length()).associate { a.getJSONObject(it).let { x -> x.getString("block") to x.optString("state") } }, o.optInt("water_ml"), b?.let { it.getInt("id") to it.optInt("volume_ml") })
}

val MEAL_NAMES = linkedMapOf("cafe_manha" to "Café", "almoco" to "Almoço", "cafe_tarde" to "Lanche", "janta" to "Janta")

/** A refeição do horário. Serve só para escolher o que mostrar no widget pequeno: nenhuma é dada como perdida. */
fun mealOfTheHour(clock: String): String = when { clock < "11:00" -> "cafe_manha"; clock < "15:00" -> "almoco"; clock < "18:00" -> "cafe_tarde"; else -> "janta" }

/** "1 L", "1,25 L". */
fun litersLabel(ml: Int): String = java.text.DecimalFormat("0.##", java.text.DecimalFormatSymbols(Locale("pt", "BR"))).format(ml / 1000.0) + " L"

// ── Agora ─────────────────────────────────────────────────────────────────────────────────────────────

data class Suggestion(val taskId: Int, val title: String, val firstStep: String?, val list: String?, val private: Boolean)
data class FocusNow(val id: Int, val taskId: Int, val title: String, val minutes: Int, val startedAt: Long, val endsAt: Long, val pausedAt: Long?, val private: Boolean, val breakEndsAt: Long? = null, val countUp: Boolean = false)
data class NowPayload(val suggestions: List<Suggestion>, val focus: FocusNow?, val finished: Pair<Int, String>?)

fun parseNow(o: JSONObject): NowPayload {
    val a = o.optJSONArray("suggestions") ?: JSONArray()
    val f = o.optJSONObject("focus")
    val focus = f?.let {
        FocusNow(it.optInt("id"), it.optInt("task_id"), it.optString("title", "Foco"), it.optInt("minutes"), instantMs(it.optString("started_at")) ?: return@let null, instantMs(it.optString("ends_at")) ?: return@let null, it.optStringOrNull("paused_at")?.let(::instantMs), it.optBoolean("private"), it.optStringOrNull("break_ends_at")?.let(::instantMs), it.optBoolean("count_up"))
    }
    return NowPayload(
        (0 until a.length()).map { i -> a.getJSONObject(i).let { Suggestion(it.getInt("task_id"), it.optString("title"), it.optStringOrNull("first_step"), it.optStringOrNull("list"), it.optBoolean("private")) } },
        focus, o.optJSONObject("finished")?.let { it.optInt("task_id") to it.optString("title") },
    )
}

// ── Continuar ─────────────────────────────────────────────────────────────────────────────────────────

/** [advance] = um toque marca o próximo episódio; senão o botão abre a obra. [from] e [next] são de onde sai e onde chega. */
data class Work(val agent: String, val ref: String, val title: String, val progress: String, val cover: String?, val href: String, val label: String, val advance: Boolean, val from: String?, val next: String?, val done: Boolean)

fun parseContinue(o: JSONObject): List<Work> {
    val a = o.optJSONArray("items") ?: JSONArray()
    return (0 until a.length()).map { i ->
        val w = a.getJSONObject(i)
        val act = w.optJSONObject("action") ?: JSONObject()
        Work(
            w.getString("agent"), w.getString("ref"), w.optString("title"), w.optString("progress"), w.optStringOrNull("cover"), w.optString("href"),
            act.optString("label", "Abrir"), act.optString("type") == "advance", act.optStringOrNull("from"), act.optStringOrNull("next"), w.optBoolean("done"),
        )
    }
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
