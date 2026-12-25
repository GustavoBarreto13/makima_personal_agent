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
 * A fila, guardada como um JSON só: `items` (o que falta enviar, em ordem) e `seen` (o que já passou por aqui).
 *
 * `seen` guarda só impressões digitais, nunca texto.
 */
class BankQueue(json: String? = null) {
    private val items = mutableListOf<JSONObject>()
    private val seen = mutableListOf<JSONObject>()

    init {
        // Arquivo estragado não pode derrubar o serviço: começa vazio.
        val o = runCatching { JSONObject(json ?: "{}") }.getOrDefault(JSONObject())
        o.optJSONArray("items")?.let { a -> for (i in 0 until a.length()) a.optJSONObject(i)?.let(items::add) }
        o.optJSONArray("seen")?.let { a -> for (i in 0 until a.length()) a.optJSONObject(i)?.let(seen::add) }
    }

    val size: Int get() = items.size

    /**
     * Põe uma notificação no fim da fila.
     *
     * @param key Identidade que o Android dá à notificação na tela.
     * @param postedAt Hora em que ela apareceu.
     * @return `false` se ela já tinha passado por aqui.
     */
    fun add(key: String, app: String, title: String, text: String, postedAt: Long): Boolean {
        val same = sha256("$key\n$title\n$text")
        val id = sha256("$same\n$postedAt")
        // O Android entrega de novo a MESMA notificação quando o banco só a atualiza (mesma identidade, segundos depois) e
        // quando o serviço reconecta (mesma hora). Duas compras iguais têm identidade ou hora diferentes, e as duas ficam.
        if (seen.any { it.optString("id") == id || (it.optString("same") == same && kotlin.math.abs(it.optLong("at") - postedAt) < UPDATE_MS) }) return false
        seen.add(JSONObject().put("id", id).put("same", same).put("at", postedAt))
        while (seen.size > MAX_SEEN) seen.removeAt(0)
        items.add(BankEvent(id, app, title, text, postedAt).toJson())
        while (items.size > MAX_ITEMS) items.removeAt(0)
        return true
    }

    /** O próximo a enviar (o mais antigo), sem tirar da fila. */
    fun peek(): JSONObject? = items.firstOrNull()

    /** Tira da fila só o item que o servidor confirmou. */
    fun done(id: String) { items.removeAll { it.optString("id") == id } }

    /** Desligou o leitor: some tudo o que esperava envio. */
    fun clear() { items.clear(); seen.clear() }

    fun toJson(): String = JSONObject().put("items", JSONArray(items)).put("seen", JSONArray(seen)).toString()

    companion object {
        const val UPDATE_MS = 10_000L
        const val MAX_SEEN = 300
        const val MAX_ITEMS = 500
    }
}

/** O que fazer com o item depois da resposta do servidor. */
enum class SendResult { REMOVE, RETRY_LATER, WAIT_LOGIN }

/** Decide pelo código HTTP; `null` = sem rede. Só sai da fila o que foi aceito ou o que nunca seria aceito (dado inválido). */
fun afterSend(code: Int?): SendResult = when (code) {
    null -> SendResult.RETRY_LATER
    in 200..299, 400, 413, 422 -> SendResult.REMOVE
    401, 403 -> SendResult.WAIT_LOGIN
    else -> SendResult.RETRY_LATER
}
