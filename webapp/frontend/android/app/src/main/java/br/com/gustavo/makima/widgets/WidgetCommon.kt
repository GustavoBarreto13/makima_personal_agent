package br.com.gustavo.makima.widgets

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceModifier
import androidx.glance.action.Action
import androidx.glance.action.clickable
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextAlign
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import org.json.JSONObject
import kotlin.math.max
import kotlin.math.roundToInt

/** O que o widget tem para desenhar agora. */
sealed interface Load<out T> {
    /** Primeira carga: ainda sem dado nenhum. */
    data object Loading : Load<Nothing>
    /** Sem token ou token recusado: "Abra o app para entrar". */
    data object NeedsLogin : Load<Nothing>
    /** Sem rede e nada em cache. */
    data object Unavailable : Load<Nothing>
    /** `stale` = a última tentativa falhou e este é o dado antigo (mostra "Sem conexão · atualizado às"). */
    data class Data<T>(val value: T, val fetchedAt: Long, val stale: Boolean) : Load<T>
}

/** Idade (ms) a partir da qual abrir/redesenhar o widget busca de novo; antes disso usa o cache (cliques rápidos não gastam rede). */
const val FRESH_MS = 60_000L

suspend fun <T> loadSource(ctx: Context, key: String?, parse: (JSONObject) -> T): Load<T> {
    // Sem token não há o que tentar. Com token, o servidor decide: `needs_login` marcado por uma chamada antiga não bloqueia.
    if (key == null || WidgetStore.token(ctx) == null) return Load.NeedsLogin
    var cached = WidgetStore.cached(ctx, key)
    var failed = false
    if (cached == null || System.currentTimeMillis() - cached.fetchedAt > FRESH_MS) {
        when (WidgetApi.refresh(ctx, key)) {
            is ApiResult.Ok -> cached = WidgetStore.cached(ctx, key)
            ApiResult.LoginNeeded -> return Load.NeedsLogin
            else -> failed = true
        }
    }
    return when {
        cached != null -> Load.Data(parse(cached.data), cached.fetchedAt, stale = failed)
        failed -> Load.Unavailable
        else -> Load.Loading
    }
}

/** Colunas × linhas do tamanho pedido (a célula do launcher ≈ 80×96 dp, menos 16 de margem — igual aos mockups). */
data class Grid(val cols: Int, val rows: Int)

fun gridOf(size: DpSize) = Grid(max(1, ((size.width.value + 16f) / 80f).roundToInt()), max(1, ((size.height.value + 16f) / 96f).roundToInt()))

/** Abre o app num deep link (`makima://kaguya/nova`…). */
fun openApp(ctx: Context, uri: String): Action = actionStartActivity(
    Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage(ctx.packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
)

// ── Peças visuais ─────────────────────────────────────────────────────────────────────────────────────

@Composable
fun WText(
    text: String,
    color: ColorProvider,
    size: Int = 13,
    bold: Boolean = false,
    maxLines: Int = 1,
    align: TextAlign? = null,
    modifier: GlanceModifier = GlanceModifier,
) = Text(
    text = text,
    maxLines = maxLines,
    modifier = modifier,
    style = TextStyle(color = color, fontSize = size.sp, fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal, textAlign = align),
)

/** O cartão do widget: fundo sólido (`--ds-card`), raio 24, sem vidro nem animação (limites do Glance). */
@Composable
fun WidgetCard(c: WColors, onClick: Action? = null, content: @Composable () -> Unit) {
    val base = GlanceModifier.fillMaxSize().background(c.card).cornerRadius(24.dp).padding(12.dp)
    Box(modifier = if (onClick != null) base.clickable(onClick) else base) { content() }
}

/** Círculo cheio com um conteúdo no meio (a caixinha de concluir, a célula do hábito). */
@Composable
fun Dot(color: ColorProvider, size: Int, onClick: Action? = null, content: @Composable () -> Unit = {}) {
    val m = GlanceModifier.size(size.dp).background(color).cornerRadius((size / 2).dp)
    Box(modifier = if (onClick != null) m.clickable(onClick) else m, contentAlignment = Alignment.Center) { content() }
}

/** Círculo só com o contorno: o aro de [ring] com o miolo na cor do cartão. */
@Composable
fun RingDot(ring: ColorProvider, fill: ColorProvider, size: Int, onClick: Action? = null, content: @Composable () -> Unit = {}) {
    Dot(ring, size, onClick) { Dot(fill, size - 4) { content() } }
}

/** A caixinha de concluir (alvo de toque de 44 dp ao redor do desenho de 22). */
@Composable
fun CheckBox(c: WColors, done: Boolean, priority: Int, onClick: Action) {
    val ring = when (priority) { 3 -> c.danger; 2 -> c.accent; else -> c.ink3 }
    Box(modifier = GlanceModifier.size(44.dp).clickable(onClick), contentAlignment = Alignment.Center) {
        if (done) Dot(c.accent, 22) { WText("✓", c.onAccent, 13, bold = true) }
        else RingDot(ring, c.card, 22) { if (priority == 3) WText("!", c.danger, 12, bold = true) }
    }
}

/** Cabeçalho: título, contagem e o `+` (abre o app no formulário de nova tarefa). */
@Composable
fun WidgetHeader(c: WColors, title: String, count: Int?, onAdd: Action?, narrow: Boolean) {
    Row(modifier = GlanceModifier.fillMaxWidth().height(32.dp), verticalAlignment = Alignment.CenterVertically) {
        WText(title, c.accentText, 15, bold = true, modifier = GlanceModifier.defaultWeight())
        if (count != null && !narrow) {
            Spacer(GlanceModifier.width(6.dp))
            WText("$count", c.ink3, 13)
        }
        if (onAdd != null) {
            Spacer(GlanceModifier.width(6.dp))
            Box(modifier = GlanceModifier.size(36.dp).clickable(onAdd), contentAlignment = Alignment.Center) {
                Dot(c.accent, 28) { WText("+", c.onAccent, 18, bold = true) }
            }
        }
    }
}

@Composable
fun Message(c: WColors, title: String, sub: String? = null, action: Action? = null, actionLabel: String? = null) {
    Column(modifier = GlanceModifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically, horizontalAlignment = Alignment.CenterHorizontally) {
        WText(title, c.ink1, 14, bold = true, maxLines = 2, align = TextAlign.Center)
        if (sub != null) WText(sub, c.ink3, 12, maxLines = 2, align = TextAlign.Center)
        if (action != null && actionLabel != null) {
            Spacer(GlanceModifier.height(8.dp))
            Box(modifier = GlanceModifier.background(c.accent).cornerRadius(20.dp).padding(horizontal = 14.dp, vertical = 8.dp).clickable(action)) {
                WText(actionLabel, c.onAccent, 13, bold = true)
            }
        }
    }
}

/** Estados que não são "tem dado": entrar, sem rede, carregando. Devolve false quando o widget deve desenhar o conteúdo. */
@Composable
fun StateBody(c: WColors, ctx: Context, load: Load<*>): Boolean {
    when (load) {
        Load.NeedsLogin -> Message(c, "Sessão expirada", "Abra o app para entrar de novo.", openApp(ctx, "makima://makima/"), "Abrir a Makima")
        Load.Unavailable -> Message(c, "Sem conexão", "Os dados aparecem quando a rede voltar.")
        Load.Loading -> Message(c, "Carregando…")
        is Load.Data<*> -> return false
    }
    return true
}

/** Faixa de "Sem conexão · atualizado às HH:MM" (ocupa espaço, nunca cobre o conteúdo). */
@Composable
fun StaleLine(c: WColors, load: Load<*>) {
    if (load is Load.Data<*> && load.stale) {
        WText("Sem conexão · atualizado às ${clockLabel(load.fetchedAt)}", c.danger, 11, modifier = GlanceModifier.fillMaxWidth().padding(top = 4.dp))
    }
}

/** "Concluída · Desfazer": vale poucos segundos depois de uma ação (ver [WidgetStore.undo]). */
@Composable
fun UndoLine(c: WColors, ctx: Context, type: String) {
    val u = WidgetStore.undo(ctx)?.takeIf { it.optString("type") == type } ?: return
    Row(modifier = GlanceModifier.fillMaxWidth().height(36.dp), verticalAlignment = Alignment.CenterVertically) {
        WText(u.optString("label"), c.success, 13, bold = true, modifier = GlanceModifier.defaultWeight())
        Box(modifier = GlanceModifier.padding(horizontal = 8.dp, vertical = 8.dp).clickable(actionRunCallback<UndoAction>())) {
            WText("Desfazer", c.accent, 13, bold = true)
        }
    }
}
