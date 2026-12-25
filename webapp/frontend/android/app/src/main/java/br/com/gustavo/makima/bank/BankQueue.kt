package br.com.gustavo.makima.bank

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest

/**
 * Regras do leitor de notificações do banco (spec 092, US 1), sem nada de Android: dá para testar no computador.
 *
 * O que ele garante:
 *  - só os bancos da lista entram; o resto é descartado antes de ler o texto;
 *  - cada notificação tem um número próprio: reenviar nunca vira duas compras;
 *  - a fila é guardada em ordem e só perde um item quando o servidor confirma.
 */

/** Lista FECHADA de apps lidos. Incluir um banco aqui é uma decisão do dono, nunca uma configuração escondida. */
val BANK_APPS: Map<String, String> = linkedMapOf(
    "com.nu.production" to "Nubank",
    "com.itau" to "Itaú",
)

/** O que sobra de uma notificação do banco: só o necessário para a Nami entender a compra. */
data class BankEvent(val id: String, val app: String, val title: String, val text: String, val at: Long) {
    fun toJson(): JSONObject = JSONObject().put("id", id).put("app", app).put("titulo", title).put("texto", text).put("quando", at)
}

private const val MAX_TITLE = 200
private const val MAX_TEXT = 1000

/** Impressão digital em hexadecimal: identifica sem guardar o texto. */
fun sha256(s: String): String = MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }

/**
 * Escolhe o que mandar de uma notificação, ou `null` para descartar.
 *
 * Sem "R$" não há compra para conferir. Esse corte acontece no celular, então código de acesso e propaganda sem valor
 * nem saem dele.
 */
fun pickText(app: String, title: String?, text: String?, bigText: String?): Pair<String, String>? {
    if (app !in BANK_APPS) return null
    val short = text.orEmpty().trim()
    val long = bigText.orEmpty().trim()
    // O texto curto é o preferido (o MacroDroid lê o mesmo); o longo só entra quando o curto não diz o valor.
    val body = if ("R$" in short || "R$" !in long) short else long
    if ("R$" !in body && "R$" !in title.orEmpty()) return null
    return title.orEmpty().trim().take(MAX_TITLE) to body.take(MAX_TEXT)
}

/**
 * A fila, guardada como um JSON só:
 *  - `items`: o que falta enviar, em ordem;
 *  - `seen`: impressões digitais do que já passou por aqui (nunca texto);
 *  - `refused`: o que o servidor não aceitou ou não coube na fila. Nada some calado: a tela mostra e a pessoa decide.
 */
class BankQueue(json: String? = null) {
    private val items = mutableListOf<JSONObject>()
    private val seen = mutableListOf<JSONObject>()
    private val refused = mutableListOf<JSONObject>()

    init {
        // Arquivo estragado não pode derrubar o serviço: começa vazio.
        val o = runCatching { JSONObject(json ?: "{}") }.getOrDefault(JSONObject())
        for ((name, list) in listOf("items" to items, "seen" to seen, "refused" to refused)) {
            o.optJSONArray(name)?.let { a -> for (i in 0 until a.length()) a.optJSONObject(i)?.let(list::add) }
        }
    }

    val size: Int get() = items.size

    /**
     * Põe uma notificação no fim da fila.
     *
     * @param key Identidade que o Android dá à notificação na tela.
     * @param postedAt Hora em que ela apareceu; relógio errado (zero ou negativo) vira [now].
     * @return `false` se ela já tinha passado por aqui.
     */
    fun add(key: String, app: String, title: String, text: String, postedAt: Long, now: Long = System.currentTimeMillis()): Boolean {
        val same = sha256("$key\n$title\n$text")
        val id = sha256("$same\n$postedAt")
        // O Android entrega de novo a MESMA notificação quando o banco só a atualiza (mesma identidade, segundos depois) e
        // quando o serviço reconecta (mesma hora). Duas compras iguais têm identidade ou hora diferentes, e as duas ficam.
        if (seen.any { it.optString("id") == id || (it.optString("same") == same && kotlin.math.abs(it.optLong("at") - postedAt) < UPDATE_MS) }) return false
        seen.add(JSONObject().put("id", id).put("same", same).put("at", postedAt))
        items.add(BankEvent(id, app, title, text, if (postedAt > 0) postedAt else now).toJson())
        // Cheia (meses sem internet): a mais antiga sai da fila, mas fica à vista entre as recusadas.
        while (items.size > MAX_ITEMS) keepRefused(items.removeAt(0))
        // `seen` é sempre maior que a fila: o que ainda espera envio nunca é esquecido, senão entraria de novo.
        while (seen.size > MAX_SEEN) seen.removeAt(0)
        return true
    }

    /** O próximo a enviar (o mais antigo), sem tirar da fila. */
    fun peek(): JSONObject? = items.firstOrNull()

    /** Tira da fila só o item que o servidor confirmou. */
    fun done(id: String) { items.removeAll { it.optString("id") == id } }

    /** O servidor não aceitou este item, e insistir não mudaria nada: sai da fila e fica guardado para a pessoa ver. */
    fun refuse(id: String) {
        items.filter { it.optString("id") == id }.forEach(::keepRefused)
        done(id)
    }

    private fun keepRefused(item: JSONObject) {
        refused.add(item)
        // Cheia: sai primeiro o que a pessoa já disse que lançou; o que ela ainda não viu, só em último caso.
        while (refused.size > MAX_REFUSED) refused.remove(refused.firstOrNull { it.has(SEEN_AT) } ?: refused.first())
    }

    /** Os recusados que ainda esperam a pessoa, do mais novo para o mais antigo: número próprio e texto. */
    fun refusedItems(): List<Pair<String, String>> =
        refused.reversed().filter { !it.has(SEEN_AT) }.map { it.getString("id") to it.optString("texto").ifBlank { it.optString("titulo") } }

    /** "Já lancei" de UM item. Ele fica guardado por um dia, para o Desfazer trazer de volta. */
    fun dismissRefused(id: String, now: Long = System.currentTimeMillis()) {
        refused.removeAll { it.has(SEEN_AT) && now - it.optLong(SEEN_AT) > UNDO_MS }
        refused.filter { it.optString("id") == id }.forEach { it.put(SEEN_AT, now) }
    }

    /** Desfazer do "Já lancei". */
    fun restoreRefused(id: String) = refused.filter { it.optString("id") == id }.forEach { it.remove(SEEN_AT) }

    fun toJson(): String = JSONObject().put("items", JSONArray(items)).put("seen", JSONArray(seen)).put("refused", JSONArray(refused)).toString()

    companion object {
        const val UPDATE_MS = 10_000L
        const val MAX_ITEMS = 500
        const val MAX_SEEN = 1_000
        const val MAX_REFUSED = 500
        const val UNDO_MS = 86_400_000L
        private const val SEEN_AT = "lancado_em"
    }
}

/** O que fazer com o item depois da resposta do servidor. */
enum class SendResult { REMOVE, REFUSE, SLOW_DOWN, RETRY_LATER, WAIT_LOGIN }

/** Decide pelo código HTTP; `null` = sem rede. Só some da fila sozinho o que foi aceito. */
fun afterSend(code: Int?): SendResult = when (code) {
    null -> SendResult.RETRY_LATER
    in 200..299 -> SendResult.REMOVE
    400, 413, 422 -> SendResult.REFUSE
    429 -> SendResult.SLOW_DOWN
    401, 403 -> SendResult.WAIT_LOGIN
    else -> SendResult.RETRY_LATER
}
