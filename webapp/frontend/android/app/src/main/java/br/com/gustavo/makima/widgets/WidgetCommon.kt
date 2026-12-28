package br.com.gustavo.makima.widgets

import android.content.Context
import androidx.compose.ui.unit.DpSize
import org.json.JSONObject
import kotlin.math.max
import kotlin.math.roundToInt

/** O que o widget tem para desenhar agora. */
sealed interface Load<out T> {
    /** Primeira carga: ainda sem dado nenhum. */
    data object Loading : Load<Nothing>
    /** Sem token ou token recusado: "Entre na Makima". */
    data object NeedsLogin : Load<Nothing>
    /** Sem rede e nada em cache. */
    data object Unavailable : Load<Nothing>
    /** `stale` = o dado é antigo (a última busca falhou ou já faz tempo): a linha de baixo oferece "Atualizar". */
    data class Data<T>(val value: T, val fetchedAt: Long, val stale: Boolean) : Load<T>
}

/** Idade (ms) a partir da qual desenhar o widget pede uma busca nova; antes disso o cache serve. */
const val FRESH_MS = 60_000L
/** Idade em que o dado passa a ser "antigo": a atualização de 30 min já devia ter vindo, com uma folga. */
const val STALE_MS = 45 * 60_000L

/**
 * O que há para mostrar AGORA, sem esperar a internet. Dado velho aparece do mesmo jeito, e a busca corre por fora e
 * redesenha quando chega (FR-003).
 */
fun <T> loadSource(ctx: Context, key: String?, parse: (JSONObject) -> T, now: Long = System.currentTimeMillis()): Load<T> {
    if (key == null || WidgetStore.needsLogin(ctx)) return Load.NeedsLogin
    val shown = WidgetStore.shown(ctx, key, now)
    val (triedAt, ok) = WidgetStore.lastTry(ctx, key)
    // `triedAt` evita um laço: a busca que falhou redesenha, e o redesenho não pede outra em seguida.
    if (now - maxOf(shown?.fetchedAt ?: 0, triedAt) > FRESH_MS) WidgetUpdater.refreshIfIdle(ctx)
    return when {
        shown != null -> Load.Data(parse(shown.data), shown.fetchedAt, stale = !ok || now - shown.fetchedAt > STALE_MS)
        ok -> Load.Loading
        else -> Load.Unavailable
    }
}

/** Colunas × linhas do tamanho pedido (a célula do launcher ≈ 80×96 dp, menos 16 de margem — igual aos mockups). */
data class Grid(val cols: Int, val rows: Int)

fun gridOf(size: DpSize) = Grid(max(1, ((size.width.value + 16f) / 80f).roundToInt()), max(1, ((size.height.value + 16f) / 96f).roundToInt()))

/** O texto da caixinha para o leitor de tela. */
fun checkLabel(title: String, done: Boolean) = if (done) "$title, concluída. Toque para desfazer" else "Concluir $title"

/** Num widget pequeno não sobra uma linha só para isto: a de baixo toma o lugar de um texto quando tem algo a dizer. */
fun speaks(foot: Foot?): Boolean = foot is Foot.Undo || foot is Foot.Note
