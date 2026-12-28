package br.com.gustavo.makima.widgets

import br.com.gustavo.makima.lock.LockStore
import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Resultado de uma chamada: o JSON, ou o motivo de não ter vindo. */
sealed interface ApiResult {
    data class Ok(val json: JSONObject) : ApiResult
    /** Token recusado (401/403): o widget mostra "Abra o app". */
    data object LoginNeeded : ApiResult
    /** Sem rede, servidor fora ou 5xx: o widget segue com o último dado e mostra "Sem conexão". */
    data object Offline : ApiResult
    /** Recusa de negócio (400/404/409): `message` vem do servidor, em português. */
    data class Rejected(val code: Int, val message: String) : ApiResult
}

/** Cliente HTTP mínimo dos widgets (`/api/widgets/…`). Sem bibliotecas: poupa tamanho e bateria. */
object WidgetApi {
    private const val TIMEOUT_MS = 12_000
    private const val TAG = "MakimaWidget"
    private val WORKS = setOf("frieren", "marin", "mai", "futaba")

    suspend fun get(ctx: Context, path: String): ApiResult = call(ctx, "GET", path)
    suspend fun post(ctx: Context, path: String): ApiResult = call(ctx, "POST", path)
    /** POST com corpo JSON. (O HttpURLConnection do Android não aceita PATCH: o servidor usa POST nessas rotas.) */
    suspend fun post(ctx: Context, path: String, body: org.json.JSONObject): ApiResult = call(ctx, "POST", path, body.toString())
    /** Um passo da fila. A chave faz o servidor gravar uma vez só, mesmo que o pedido chegue duas vezes. */
    suspend fun send(ctx: Context, r: WidgetRequest): ApiResult = call(ctx, r.method, r.path, r.body?.toString(), r.key)

    private suspend fun call(ctx: Context, method: String, path: String, body: String? = null, key: String? = null): ApiResult = withContext(Dispatchers.IO) {
        val token = WidgetStore.token(ctx) ?: return@withContext ApiResult.LoginNeeded
        val base = WidgetStore.apiBase(ctx)
        if (base.isBlank()) return@withContext ApiResult.Offline
        var conn: HttpURLConnection? = null
        try {
            conn = (URL(base + path).openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = TIMEOUT_MS
                readTimeout = TIMEOUT_MS
                setRequestProperty("Authorization", "Bearer $token")
                setRequestProperty("Accept", "application/json")
                if (key != null) setRequestProperty("Idempotency-Key", key)
                if (method == "POST") {
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                    outputStream.use { it.write((body ?: "{}").toByteArray()) }
                }
            }
            val code = conn.responseCode
            val text = (if (code in 200..299) conn.inputStream else conn.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            // Só método, caminho e status (nunca o token nem o conteúdo): é o que permite diagnosticar um widget vazio pelo logcat.
            Log.i(TAG, "$method ${path.substringBefore('?')} -> $code (${text.length} bytes)")
            when {
                code in 200..299 -> WidgetStore.markLoggedIn(ctx).let { ApiResult.Ok(runCatching { JSONObject(text) }.getOrDefault(JSONObject())) }
                code == 401 || code == 403 -> { WidgetStore.markNeedsLogin(ctx); ApiResult.LoginNeeded }
                code in 400..499 -> ApiResult.Rejected(code, runCatching { JSONObject(text).optString("detail") }.getOrDefault("").ifBlank { "Não foi possível." })
                else -> ApiResult.Offline
            }
        } catch (e: java.io.IOException) {
            Log.w(TAG, "$method ${path.substringBefore('?')} falhou: ${e.javaClass.simpleName}")
            ApiResult.Offline
        } finally {
            conn?.disconnect()
        }
    }

    /** Busca uma fonte, guarda no cache e devolve o resultado. Falha de rede não apaga o cache antigo. */
    suspend fun refresh(ctx: Context, key: String): ApiResult {
        val askedAt = System.currentTimeMillis()
        var path = SourceKey.path(key)
        // Obra de agente protegido nem é pedida: assim ela não fica guardada aqui (spec 100).
        if (SourceKey.kindOf(key) == SourceKey.KIND_CONTINUE && LockStore.agents(ctx).isNotEmpty()) {
            path += (if ('?' in path) "&" else "?") + "agents=" + (WORKS - LockStore.agents(ctx)).ifEmpty { setOf("nenhum") }.joinToString(",")
        }
        val r = get(ctx, path)
        if (r is ApiResult.Ok) {
            WidgetStore.saveCache(ctx, key, r.json, askedAt)
            if (SourceKey.kindOf(key) == SourceKey.KIND_CONTINUE) withContext(Dispatchers.IO) { Covers.fetch(ctx, parseContinue(r.json)) }
        } else WidgetStore.markTry(ctx, key, ok = false)
        return r
    }
}
