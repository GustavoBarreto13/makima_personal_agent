package br.com.gustavo.makima.widgets

import org.json.JSONArray
import org.json.JSONObject

/**
 * O que foi tocado nos widgets e em que pé está (spec 098, FR-001, FR-002, FR-016). Sem nada de Android: dá para testar
 * no computador, como a fila do banco ([br.com.gustavo.makima.bank.BankQueue]).
 *
 * Cada toque vira uma [WidgetAction]. O widget mostra o resultado na hora; o envio sai depois, na ordem, uma vez só:
 *
 *     toque → SENDING → DONE → (desfazer) → UNDONE
 *                 └─ recusado → FAILED (o item volta sozinho, porque o dado do servidor nunca foi mexido)
 */
enum class ActionState { SENDING, DONE, FAILED, UNDONE }

/** O que o widget sabe fazer. A volta de cada um está em [requestFor]. */
object ActionKind {
    const val TASK = "task"
    const val HABIT = "habit"
    /** Tirar a marca de um hábito que já veio marcado do servidor. A volta é marcar de novo. */
    const val HABIT_OFF = "habit_off"
    /** Refeição: `data` tem `block` e, se foi perguntado, `portion`. */
    const val MEAL = "meal"
    /** Água: `ref` é a garrafa e `data` tem `quantity` e `ml`. */
    const val WATER = "water"
    /** Texto da janela de escrever: `data` tem `kind`, `fields` ou `text`, e `done` ("Tarefa criada"). */
    const val CAPTURE = "capture"
    /** Foco: `ref` é a tarefa ao começar e o número do foco nos outros (0 = o que está em andamento). */
    const val FOCUS_START = "focus_start"
    const val FOCUS_PAUSE = "focus_pause"
    const val FOCUS_RESUME = "focus_resume"
    const val FOCUS_FINISH = "focus_finish"
    /** "Mais 5 minutos", no aviso do fim do foco. */
    const val FOCUS_EXTEND = "focus_extend"
    /** Saiu do app com a trava do foco ligada e não voltou em 15 segundos (spec 112). */
    const val FOCUS_LEAVE = "focus_leave"
    /** Próximo episódio: `data` tem `agent`, `work`, `from` e `next`. */
    const val EPISODE = "episode"

    val HABITS = setOf(HABIT, HABIT_OFF)
    val CARE = setOf(MEAL, WATER)
    val FOCUS = setOf(FOCUS_START, FOCUS_PAUSE, FOCUS_RESUME, FOCUS_EXTEND, FOCUS_FINISH, FOCUS_LEAVE)
    /** Pausar se desfaz retomando, e tempo a mais se desfaz concluindo: não há um "Desfazer" para eles. */
    val NO_UNDO = setOf(FOCUS_PAUSE, FOCUS_RESUME, FOCUS_EXTEND)
}

data class WidgetAction(
    val id: String,
    val kind: String,
    val ref: Int,
    /** Título do item, para a lista "Feito pelos widgets". Vazio quando o widget é privado. */
    val label: String,
    /** Dia (São Paulo) e instante do toque: um envio atrasado continua valendo no dia certo (FR-037). */
    val day: String,
    val at: Long,
    val state: ActionState = ActionState.SENDING,
    /** O pedido já saiu alguma vez. Sem resposta, não dá para saber se o servidor gravou. */
    val tried: Boolean = false,
    /** Foi desfeito aqui, mas o servidor ainda não sabe. */
    val undoWaiting: Boolean = false,
    /** Quando o servidor confirmou a última mudança. Dado buscado antes disso ainda está velho. */
    val settledAt: Long = 0,
    /** Último toque ou recusa: decide o que aparece na linha de baixo. */
    val touchedAt: Long = at,
    /** Motivo da recusa, em português. */
    val message: String? = null,
    /** O que só este tipo de ação precisa, em JSON (ver [ActionKind]). */
    val data: String = "{}",
    /** O servidor respondeu à ida, com [undo] (vazio quando aquilo já estava feito e não há o que voltar). */
    val replied: Boolean = false,
    /** Quando a ida foi confirmada. Um total buscado depois disso já conta com ela. */
    val doneAt: Long = 0,
    /** O que o servidor pediu para receber de volta no Desfazer. O widget guarda sem olhar dentro. */
    val undo: String? = null,
) {
    val extra: JSONObject get() = JSONObject(data)

    /** Ainda dá para voltar? */
    val canUndo: Boolean
        get() = kind !in ActionKind.NO_UNDO && (state == ActionState.SENDING || state == ActionState.DONE) && !(replied && undo == null)

    /** Ainda há algo a mandar. */
    val waiting: Boolean get() = state == ActionState.SENDING || undoWaiting

    /** Duas ações com a mesma chave mexem na mesma coisa. Hábito conta por dia: hoje não esbarra em ontem. */
    val item: String
        get() = when (kind) {
            ActionKind.TASK -> "task/$ref"
            ActionKind.HABIT, ActionKind.HABIT_OFF -> "habit/$ref/$day"
            // Pequena dose pode repetir: cada uma é um registro. As quatro refeições são uma por dia.
            ActionKind.MEAL -> extra.optString("block").let { if (it == DOSE) "meal/$id" else "meal/$it/$day" }
            ActionKind.EPISODE -> extra.let { "episode/${it.optString("agent")}:${it.optString("work")}" }
            in ActionKind.FOCUS -> "focus"
            else -> "$kind/$id"
        }

    /**
     * A ação muda o que o servidor mandou em [fetchedAt]?
     * `true` = está valendo; `false` = foi desfeita; `null` = o dado do servidor já diz tudo.
     */
    fun effect(fetchedAt: Long): Boolean? = when (state) {
        ActionState.SENDING -> true
        ActionState.DONE -> if (fetchedAt < settledAt) true else null
        ActionState.UNDONE -> if (undoWaiting || fetchedAt < settledAt) false else null
        ActionState.FAILED -> null
    }

    fun toJson(): JSONObject = JSONObject()
        .put("id", id).put("kind", kind).put("ref", ref).put("label", label).put("day", day).put("at", at)
        .put("state", state.name).put("tried", tried).put("undoWaiting", undoWaiting)
        .put("settledAt", settledAt).put("touchedAt", touchedAt).put("message", message ?: JSONObject.NULL)
        .put("data", data).put("replied", replied).put("doneAt", doneAt).put("undo", undo ?: JSONObject.NULL)

    companion object {
        /** Por quanto tempo o widget oferece "Desfazer". Na lista do app são [ActionLog.KEEP_MS]. */
        const val UNDO_WINDOW_MS = 60_000L
        const val DOSE = "pequena_dose"

        fun from(o: JSONObject) = WidgetAction(
            id = o.getString("id"), kind = o.getString("kind"), ref = o.getInt("ref"), label = o.optString("label"),
            day = o.getString("day"), at = o.getLong("at"), state = ActionState.valueOf(o.getString("state")),
            tried = o.optBoolean("tried"), undoWaiting = o.optBoolean("undoWaiting"),
            settledAt = o.optLong("settledAt"), touchedAt = o.optLong("touchedAt"), message = o.optStringOrNull("message"),
            data = o.optString("data").ifBlank { "{}" }, replied = o.optBoolean("replied"), doneAt = o.optLong("doneAt"), undo = o.optStringOrNull("undo"),
        )
    }
}

/** Um pedido ao servidor. */
data class WidgetRequest(val method: String, val path: String, val body: JSONObject?, val key: String)

/** Um passo da fila: a ação e se é a ida (`undo = false`) ou a volta. */
data class SendStep(val action: WidgetAction, val undo: Boolean)

/** O pedido de cada passo. Ida e volta têm chaves diferentes: o servidor grava cada uma no máximo uma vez. */
fun requestFor(step: SendStep): WidgetRequest {
    val a = step.action
    val key = a.id + if (step.undo) "-undo" else ""
    if (step.undo) return WidgetRequest("POST", "/api/widgets/undo", JSONObject(a.undo ?: "{}"), key)
    val touch = JSONObject().put("day", a.day).put("at", isoSaoPaulo(a.at))
    val x = a.extra
    /** O toque com alguns campos de `data`. Campo que falta não vai. */
    fun post(path: String, vararg fields: String): WidgetRequest {
        for (f in fields) if (x.has(f)) touch.put(f, x.get(f))
        return WidgetRequest("POST", "/api/widgets/$path", touch, key)
    }
    return when (a.kind) {
        ActionKind.HABIT -> post("habits/${a.ref}/checkin")
        ActionKind.HABIT_OFF -> WidgetRequest("DELETE", "/api/widgets/habits/${a.ref}/checkin?day=${a.day}", null, key)
        ActionKind.MEAL -> post("care/meal", "block", "portion")
        ActionKind.WATER -> { touch.put("bottle_id", a.ref); post("care/water", "quantity") }
        ActionKind.CAPTURE -> post("capture", "kind", "fields", "text")
        ActionKind.FOCUS_START -> { if (a.ref > 0) touch.put("task_id", a.ref); post("focus/start", "minutes") }
        ActionKind.FOCUS_PAUSE -> post("focus/${a.ref}/pause")
        ActionKind.FOCUS_RESUME -> post("focus/${a.ref}/resume")
        ActionKind.FOCUS_FINISH -> post("focus/${a.ref}/finish")
        ActionKind.FOCUS_EXTEND -> post("focus/${a.ref}/extend")
        ActionKind.FOCUS_LEAVE -> post("focus/${a.ref}/leave")
        ActionKind.EPISODE -> post("continue/${x.optString("agent")}/${x.optString("work")}/advance", "from")
        else -> post("tasks/${a.ref}/complete")
    }
}

/** A lista de ações, guardada como um JSON só, da mais antiga para a mais nova. */
class ActionLog(json: String? = null) {
    private val list = mutableListOf<WidgetAction>()

    init {
        // Um registro estragado some sozinho, sem levar os outros nem derrubar o widget.
        val a = runCatching { JSONArray(json ?: "[]") }.getOrDefault(JSONArray())
        for (i in 0 until a.length()) runCatching { WidgetAction.from(a.getJSONObject(i)) }.getOrNull()?.let(list::add)
    }

    val all: List<WidgetAction> get() = list.toList()
    fun find(id: String): WidgetAction? = list.firstOrNull { it.id == id }
    fun toJson(): String = JSONArray(list.map { it.toJson() }).toString()

    /**
     * Anota um toque.
     *
     * @return A ação criada, ou `null` quando é o mesmo toque de novo (dedo que bateu duas vezes), que não vale outra vez.
     */
    fun add(id: String, kind: String, ref: Int, label: String, now: Long, data: JSONObject = JSONObject()): WidgetAction? {
        val a = WidgetAction(id, kind, ref, label, day = dayKey(0, now), at = now, data = data.toString())
        // O que pode repetir (garrafa, pequena dose) só é barrado quando é o mesmo dedo batendo duas vezes.
        if (list.any { it.kind == kind && it.ref == ref && it.data == a.data && it.state != ActionState.UNDONE && it.state != ActionState.FAILED && now - it.at < REPEAT_MS }) return null
        val last = list.lastOrNull { it.item == a.item }
        if (last != null && last.kind == kind && (last.state == ActionState.SENDING || (last.state == ActionState.DONE && now - last.at < REPEAT_MS))) return null
        list.add(a)
        prune(now)
        return a
    }

    /** A ação que o Desfazer de um item desfaz agora, ou `null` se o prazo passou. */
    fun undoable(kind: String, ref: Int, now: Long): WidgetAction? =
        list.lastOrNull { it.kind == kind && it.ref == ref && (kind == ActionKind.TASK || it.day == dayKey(0, now)) }
            ?.takeIf { it.canUndo && now - it.at < WidgetAction.UNDO_WINDOW_MS }

    /**
     * Desfaz uma ação.
     *
     * Se o pedido nem saiu, ele é cancelado e o servidor nunca fica sabendo. Se já saiu (mesmo sem resposta), a volta é
     * enviada em seguida.
     *
     * @param byRow `true` quando o toque foi na própria linha. Logo depois do primeiro toque ele é ignorado: é o dedo
     *   que bateu duas vezes, não um arrependimento. O botão "Desfazer" vale sempre.
     */
    fun undo(id: String, now: Long, byRow: Boolean = false): Boolean {
        val a = find(id) ?: return false
        if (!a.canUndo) return false
        if (byRow && now - a.at < REPEAT_MS) return false
        replace(a.copy(state = ActionState.UNDONE, undoWaiting = a.tried, settledAt = if (a.tried) a.settledAt else now, touchedAt = now, message = null))
        return true
    }

    /**
     * O próximo pedido, na ordem dos toques. [skip] são itens que já falharam nesta rodada: os outros não esperam por eles.
     *
     * Só a resposta da ida diz como voltar. Se ela se perdeu, a ida é repetida com a mesma chave (o servidor não grava
     * de novo) e a volta sai em seguida.
     */
    fun next(skip: Set<String> = emptySet()): SendStep? =
        list.firstOrNull { it.waiting && it.item !in skip }?.let { SendStep(it, undo = it.undoWaiting && it.replied) }

    fun waiting(): Int = list.count { it.waiting }

    /** Vai sair agora: a partir daqui o servidor pode ter gravado, mesmo que a resposta se perca. */
    fun sending(id: String) { find(id)?.let { replace(it.copy(tried = true)) } }

    /** O servidor aceitou o passo. [undo] é o que ele pede de volta para desfazer; vazio se aquilo já estava feito antes. */
    fun accepted(step: SendStep, now: Long, undo: String? = null) {
        val a = find(step.action.id) ?: return
        if (step.undo) return replace(a.copy(undoWaiting = false, settledAt = now))
        val b = a.copy(replied = true, undo = undo, doneAt = now)
        replace(
            when {
                a.state == ActionState.SENDING -> b.copy(state = ActionState.DONE, settledAt = now)
                a.state == ActionState.UNDONE && undo == null -> b.copy(state = ActionState.DONE, undoWaiting = false, settledAt = now, touchedAt = now, message = CHANGED)
                else -> b // desfeito enquanto o pedido viajava: a volta é o próximo passo
            },
        )
    }

    /** O servidor recusou, e insistir não mudaria nada. */
    fun refused(step: SendStep, code: Int, message: String, now: Long) {
        val a = find(step.action.id) ?: return
        val why = message.ifBlank { "Não consegui concluir. Tente de novo." }
        replace(
            when {
                // Voltar de novo teria a mesma resposta: o item fica como está e o Desfazer sai.
                step.undo -> a.copy(state = ActionState.DONE, undoWaiting = false, undo = null, settledAt = now, touchedAt = now, message = if (code == 409) CHANGED else why)
                // A pessoa já tinha desfeito: não há mais nada para voltar.
                a.state == ActionState.UNDONE -> a.copy(undoWaiting = false, settledAt = now)
                else -> a.copy(state = ActionState.FAILED, settledAt = now, touchedAt = now, message = why)
            },
        )
    }

    private fun replace(a: WidgetAction) { list.indexOfFirst { it.id == a.id }.takeIf { it >= 0 }?.let { list[it] = a } }

    /** Guarda 7 dias e 50 ações. O que ainda espera envio nunca é apagado. */
    private fun prune(now: Long) {
        list.removeAll { !it.waiting && now - it.at > KEEP_MS }
        var extra = list.count { !it.waiting } - KEEP
        list.removeAll { !it.waiting && extra-- > 0 }
    }

    companion object {
        const val KEEP = 50
        const val KEEP_MS = 7 * 86_400_000L
        const val REPEAT_MS = 1_000L
        const val CHANGED = "Isso mudou depois. Abra para ver."
    }
}

// ── O que o widget mostra: o dado do servidor com as ações por cima ───────────────────────────────────

/** A última ação de cada item, que é a que vale. */
private fun lastPerItem(actions: List<WidgetAction>): Map<String, WidgetAction> = actions.associateBy { it.item }

/** A linha concluída fica no lugar, apagada, enquanto o Desfazer vale (FR-038). */
private fun inWindow(a: WidgetAction, now: Long) = now - a.at < WidgetAction.UNDO_WINDOW_MS

/**
 * Aplica as ações sobre a resposta do servidor. O dado guardado nunca é alterado: se o envio falha, basta parar de
 * aplicar a ação e o item reaparece como estava.
 *
 * Cada tarefa concluída sai com `done: true` enquanto o Desfazer vale, e some depois.
 */
fun applyActions(data: JSONObject, fetchedAt: Long, actions: List<WidgetAction>, now: Long): JSONObject {
    if (data.has("water_ml")) return applyCare(JSONObject(data.toString()), fetchedAt, actions, now)
    if (data.has("suggestions")) return applyNow(JSONObject(data.toString()), fetchedAt, actions, now)
    if (actions.isEmpty() && !data.toString().contains(HELD)) return data
    val last = lastPerItem(actions)
    val o = JSONObject(data.toString())
    val today = dayKey(0, now)
    when {
        o.has("today_index") -> eachObject(o.optJSONArray("items")) { h ->
            val a = last["habit/${h.optInt("id")}/$today"]
            val on = a?.effect(fetchedAt)?.let { if (a.kind == ActionKind.HABIT_OFF) !it else it } ?: return@eachObject
            h.put("done_today", on)
            h.optJSONArray("week")?.put(o.optInt("today_index"), if (on) "done" else "pending")
        }
        o.has("days") -> eachObject(o.optJSONArray("days")) { d -> d.put("items", taskRows(d.optJSONArray("items"), fetchedAt, last, now).first) }
        o.has("priorities") -> for (part in DAY_PARTS) {
            val (rows, change) = taskRows(o.optJSONArray(part), fetchedAt, last, now)
            o.put(part, rows)
            if (part == "more") o.put("more_count", maxOf(0, o.optInt("more_count") + change))
        }
        isContinue(o) -> eachObject(o.optJSONArray("items")) { w ->
            val a = last["episode/${w.optString("agent")}:${w.optString("ref")}"] ?: return@eachObject
            // Só vale enquanto o widget ainda mostra o ponto de onde a pessoa avançou.
            if (a.effect(fetchedAt) == true && w.optJSONObject("action")?.optString("from") == a.extra.optString("from")) w.put("progress", a.extra.optString("next")).put("done", true)
        }
        o.has("items") -> {
            val (rows, change) = taskRows(o.optJSONArray("items"), fetchedAt, last, now)
            o.put("items", rows).put("total", maxOf(0, o.optInt("total") + change))
        }
    }
    return o
}

private val DAY_PARTS = listOf("priorities", "more", "tomorrow")

private fun isContinue(o: JSONObject) = o.optJSONArray("items")?.optJSONObject(0)?.has("agent") == true

/**
 * Refeições e água com os toques por cima. Virou o dia sem internet: tudo começa sem anotação, nunca o de ontem.
 *
 * O total de água é uma soma, então não basta saber "vale ou não vale": é preciso saber se o total do servidor já
 * contava com aquela garrafa.
 */
private fun applyCare(o: JSONObject, fetchedAt: Long, actions: List<WidgetAction>, now: Long): JSONObject {
    val today = dayKey(0, now)
    if (o.optString("day") != today) {
        eachObject(o.optJSONArray("blocks")) { it.put("state", "open") }
        o.put("water_ml", 0).put("day", today)
    }
    var ml = o.optInt("water_ml")
    for (a in actions) if (a.day == today) when (a.kind) {
        ActionKind.WATER -> {
            val counted = a.replied && fetchedAt >= a.doneAt && !(a.state == ActionState.UNDONE && !a.undoWaiting && fetchedAt >= a.settledAt)
            val wanted = a.state == ActionState.SENDING || a.state == ActionState.DONE
            if (wanted && !counted) ml += a.extra.optInt("ml")
            if (!wanted && counted) ml -= a.extra.optInt("ml")
        }
        ActionKind.MEAL -> a.effect(fetchedAt)?.let { on ->
            eachObject(o.optJSONArray("blocks")) { b -> if (b.optString("block") == a.extra.optString("block")) b.put("state", if (on) "noted" else a.extra.optString("was", "open")) }
        }
    }
    return o.put("water_ml", maxOf(0, ml))
}

/** Quanto tempo depois de encerrar o foco o widget ainda oferece "Concluir tarefa" e "Mais 15 min". */
private const val FINISHED_MS = 10 * 60_000L

/** Sugestões e foco com os toques por cima: começar, pausar e encerrar aparecem sem esperar o servidor. */
private fun applyNow(o: JSONObject, fetchedAt: Long, actions: List<WidgetAction>, now: Long): JSONObject {
    val done = actions.filter { it.kind == ActionKind.TASK && it.state != ActionState.FAILED && it.state != ActionState.UNDONE && it.effect(fetchedAt) != null }.map { it.ref }.toSet()
    val left = JSONArray()
    eachObject(o.optJSONArray("suggestions")) { if (it.optInt("task_id") !in done) left.put(it) }
    o.put("suggestions", left)
    var focus = o.optJSONObject("focus")
    val steps = actions.filter { it.kind in ActionKind.FOCUS && it.state != ActionState.FAILED }
    for (a in steps) if (a.effect(fetchedAt) == true) focus = when (a.kind) {
        ActionKind.FOCUS_START -> JSONObject(a.data).put("id", 0).put("task_id", a.ref).put("paused_at", JSONObject.NULL)
            .put("started_at", isoSaoPaulo(a.at)).put("ends_at", isoSaoPaulo(a.at + a.extra.optInt("minutes") * 60_000L))
        ActionKind.FOCUS_PAUSE -> focus?.put("paused_at", isoSaoPaulo(a.at))
        ActionKind.FOCUS_RESUME -> focus?.let { f ->
            val stopped = a.at - (f.optStringOrNull("paused_at")?.let(::instantMs) ?: a.at)
            moveEnds(f, (instantMs(f.optString("ends_at")) ?: a.at) + stopped).put("paused_at", JSONObject.NULL)
        }
        ActionKind.FOCUS_EXTEND -> focus?.let { f -> moveEnds(f, maxOf(instantMs(f.optString("ends_at")) ?: 0, a.at + 5 * 60_000L)).put("paused_at", JSONObject.NULL) }
        else -> null
    } else if (a.kind == ActionKind.FOCUS_START && a.effect(fetchedAt) == false) focus = null
    o.put("focus", focus ?: JSONObject.NULL)
    val end = steps.lastOrNull()?.takeIf { it.kind == ActionKind.FOCUS_FINISH && it.state != ActionState.UNDONE && now - it.at < FINISHED_MS }
    if (focus == null && end != null && end.extra.optInt("task_id") > 0 && end.extra.optInt("task_id") !in done) o.put("finished", end.extra)
    return o
}

/** Muda a hora do fim do foco. A pausa vem logo depois, então o fim dela anda junto. */
private fun moveEnds(f: JSONObject, ends: Long): JSONObject {
    val before = instantMs(f.optString("ends_at")) ?: ends
    f.optStringOrNull("break_ends_at")?.let(::instantMs)?.let { f.put("break_ends_at", isoSaoPaulo(it + ends - before)) }
    return f.put("ends_at", isoSaoPaulo(ends))
}

/** As linhas de tarefa com as ações aplicadas, e quanto a contagem do servidor muda. */
private fun taskRows(items: JSONArray?, fetchedAt: Long, last: Map<String, WidgetAction>, now: Long): Pair<JSONArray, Int> {
    val out = JSONArray()
    var change = 0
    eachObject(items) { t ->
        val a = if (isTask(t)) last["task/${t.optInt("id")}"] else null
        val held = t.optBoolean(HELD) // o servidor já não manda esta linha: ela só está aqui por causa do Desfazer
        val done = when {
            a == null || a.state == ActionState.FAILED -> if (held) return@eachObject else false
            a.state == ActionState.UNDONE -> false
            else -> if (held) true else a.effect(fetchedAt) ?: false
        }
        if (done && !held) change--
        if (!done && held) change++
        if (!done) out.put(t) else if (inWindow(a!!, now)) out.put(t.put("done", true))
    }
    return out to change
}

/**
 * Uma busca nova já não traz a tarefa recém-concluída. Para nenhuma linha sumir debaixo do dedo, ela é posta de volta no
 * mesmo lugar, marcada, até o prazo do Desfazer acabar.
 */
fun holdRows(old: JSONObject?, new: JSONObject, actions: List<WidgetAction>, now: Long): JSONObject {
    if (old == null || new.has("today_index")) return new
    val keep = lastPerItem(actions).values.filter { it.kind == ActionKind.TASK && (it.waiting || inWindow(it, now)) && it.state != ActionState.FAILED }.map { it.ref }.toSet()
    if (keep.isEmpty()) return new
    if (new.has("days")) {
        val before = mutableMapOf<String, JSONArray?>()
        eachObject(old.optJSONArray("days")) { before[it.optString("date")] = it.optJSONArray("items") }
        eachObject(new.optJSONArray("days")) { d -> d.put("items", putBack(before[d.optString("date")], d.optJSONArray("items"), keep)) }
    } else if (new.has("priorities")) for (part in DAY_PARTS) new.put(part, putBack(old.optJSONArray(part), new.optJSONArray(part), keep))
    else if (new.has("items") && !isContinue(new)) new.put("items", putBack(old.optJSONArray("items"), new.optJSONArray("items"), keep))
    return new
}

private fun putBack(old: JSONArray?, new: JSONArray?, keep: Set<Int>): JSONArray {
    val rows = mutableListOf<JSONObject>().apply { eachObject(new) { add(it) } }
    var i = -1
    eachObject(old) { t ->
        i++
        if (isTask(t) && t.optInt("id") in keep && rows.none { isTask(it) && it.optInt("id") == t.optInt("id") }) rows.add(minOf(i, rows.size), JSONObject(t.toString()).put(HELD, true))
    }
    return JSONArray(rows)
}

/** A fonte guardada em [data] mostra este item? Só os widgets dela são redesenhados (FR-005). */
fun showsItem(data: JSONObject, action: WidgetAction): Boolean {
    if (data.has("water_ml")) return action.kind in ActionKind.CARE
    if (data.has("suggestions")) return action.kind in ActionKind.FOCUS || action.kind == ActionKind.TASK
    if (isContinue(data)) return action.kind == ActionKind.EPISODE
    if (data.has("priorities")) return action.kind == ActionKind.TASK && DAY_PARTS.any { p -> data.optJSONArray(p)?.let { a -> (0 until a.length()).any { i -> a.optJSONObject(i)?.optInt("id") == action.ref } } == true }
    val habits = data.has("today_index")
    if (action.kind != ActionKind.TASK && action.kind !in ActionKind.HABITS) return false
    if (habits != (action.kind != ActionKind.TASK)) return false
    var found = false
    val look = { a: JSONArray? -> eachObject(a) { if ((habits || isTask(it)) && it.optInt("id", -1) == action.ref) found = true } }
    if (data.has("days")) eachObject(data.optJSONArray("days")) { look(it.optJSONArray("items")) } else look(data.optJSONArray("items"))
    return found
}

/** Na agenda há eventos junto com tarefas; na lista de tarefas não vem `kind`. */
private fun isTask(o: JSONObject) = o.has("id") && !o.isNull("id") && o.optString("kind", "task") == "task"

private const val HELD = "held"

private inline fun eachObject(a: JSONArray?, block: (JSONObject) -> Unit) {
    if (a != null) for (i in 0 until a.length()) a.optJSONObject(i)?.let(block)
}

// ── A linha de baixo ──────────────────────────────────────────────────────────────────────────────────

/** O que a linha de baixo diz. Uma coisa por vez, no mesmo espaço, para o conteúdo não mudar de tamanho (FR-039). */
sealed interface Foot {
    /** "Concluída · Desfazer". */
    data class Undo(val text: String, val actionId: String) : Foot
    data class Note(val text: String) : Foot
    /** "Atualizado às 9:41", ou "De 9:41" com o botão de atualizar quando [old]. */
    data class Updated(val text: String, val old: Boolean) : Foot
}

/** @param kinds O que este widget faz: o Desfazer de um hábito não aparece na lista de tarefas. */
fun footOf(actions: List<WidgetAction>, kinds: Set<String>, fetchedAt: Long, old: Boolean, now: Long): Foot {
    val mine = actions.filter { it.kind in kinds }
    val a = mine.maxByOrNull { it.touchedAt }?.takeIf { now - it.touchedAt < WidgetAction.UNDO_WINDOW_MS }
    if (a != null) when {
        a.message != null -> Foot.Note(a.message)
        a.state == ActionState.UNDONE -> Foot.Note("Voltou como estava")
        a.canUndo -> Foot.Undo(doneText(a), a.id)
        a.kind in ActionKind.NO_UNDO -> null
        else -> Foot.Note(doneText(a))
    }?.let { return it }
    val waiting = mine.count { it.waiting }
    if (waiting > 0) return Foot.Note(if (waiting == 1) "1 registro espera internet" else "$waiting registros esperam internet")
    val at = clockLabel(fetchedAt).removePrefix("0")
    return if (old) Foot.Updated("De $at", true) else Foot.Updated("Atualizado às $at", false)
}

/** O que o toque fez, em duas ou três palavras. */
fun doneText(a: WidgetAction): String = when (a.kind) {
    ActionKind.HABIT -> "Marcado hoje"
    ActionKind.HABIT_OFF -> "Desmarcado"
    ActionKind.MEAL -> when (a.extra.optString("block")) {
        "cafe_manha" -> "Café anotado"; "almoco" -> "Almoço anotado"; "cafe_tarde" -> "Lanche anotado"; "janta" -> "Janta anotada"
        else -> "Pequena dose anotada"
    }
    ActionKind.WATER -> "Água anotada"
    ActionKind.CAPTURE -> a.extra.optString("done", "Salvo")
    ActionKind.EPISODE -> a.extra.optString("next", "Episódio marcado")
    ActionKind.FOCUS_START -> "Foco iniciado"
    ActionKind.FOCUS_PAUSE -> "Foco pausado"
    ActionKind.FOCUS_RESUME -> "Foco retomado"
    ActionKind.FOCUS_FINISH -> "Foco encerrado"
    ActionKind.FOCUS_LEAVE -> "Foco parado ao sair do app"
    ActionKind.FOCUS_EXTEND -> "Mais 5 minutos de foco"
    else -> "Concluída"
}
