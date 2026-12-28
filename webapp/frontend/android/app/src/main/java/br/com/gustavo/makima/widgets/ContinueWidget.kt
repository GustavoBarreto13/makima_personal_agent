package br.com.gustavo.makima.widgets

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import android.widget.RemoteViews
import br.com.gustavo.makima.R
import br.com.gustavo.makima.lock.LockStore
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

// Widget Continuar (spec 098, US4): até quatro obras em andamento, com a próxima ação de cada uma.

class ContinueReceiver : ViewsReceiver()

private val TYPES = mapOf("frieren" to ("Livro" to R.drawable.wg_ic_book), "marin" to ("Anime" to R.drawable.wg_ic_anime), "mai" to ("Série" to R.drawable.wg_ic_series), "futaba" to ("Jogo" to R.drawable.wg_ic_game))

fun drawContinue(ctx: Context, id: Int, g: Grid): RemoteViews {
    val cfg = WidgetStore.config(ctx, id)
    val (load, foot) = read(ctx, SourceKey.of(SourceKey.KIND_CONTINUE, cfg), setOf(ActionKind.EPISODE), ::parseContinue)
    val works = (load as? Load.Data)?.value.orEmpty().filter { !LockStore.isProtected(ctx, it.agent) }.take(4)
    val log = WidgetStore.actions(ctx).all
    return Pen(ctx, id, cfg, "makima").run {
        val small = g.cols <= 2
        frame(if (small && works.isNotEmpty()) null else "Continuar", "makima://makima", foot, footed = g.rows > 2 || (!small && speaks(foot))).apply {
            if (state(load)) return@apply
            if (works.isEmpty()) return@apply message("Nada em andamento.", "Escolher algo", Taps.open("makima://makima/agentes"))
            if (small) {
                val w = works.first()
                body(
                    text(R.layout.widget_text_fill, if (cfg.private) kindOf(w) else w.title, 16f, 2) { it.ink1 },
                    *listOfNotNull(if (cfg.private) null else text(R.layout.widget_text, w.progress, 12f) { it.ink3 }, button(R.layout.widget_button_full, labelOf(w), actionOf(w, log), main = !w.done)).toTypedArray(),
                )
            } else list(works.map { w -> rowId("work/${w.agent}/${w.ref}") to work(w, log, cfg.private) }, types = 1)
        }
    }
}

private fun kindOf(w: Work) = TYPES[w.agent]?.first ?: "Em andamento"
private fun linkOf(w: Work) = "makima:/" + w.href.substringBefore('?')
private fun labelOf(w: Work) = when { w.done -> "Desfazer"; w.agent == "frieren" -> "Marcar página"; w.agent == "futaba" -> "Registrar"; else -> w.label }

private fun actionOf(w: Work, log: List<WidgetAction>) = when {
    w.done -> log.lastOrNull { it.item == "episode/${w.agent}:${w.ref}" && it.canUndo }?.let { Taps.undo(it.id) } ?: Taps.open(linkOf(w))
    // `from` é o episódio à mostra: se o progresso mudou em outro lugar, o servidor não soma por cima.
    w.advance -> Taps.act(ActionKind.EPISODE, 0, w.title, JSONObject().put("agent", w.agent).put("work", w.ref).put("from", w.from).put("next", w.next))
    else -> Taps.open(linkOf(w))
}

private fun Pen.work(w: Work, log: List<WidgetAction>, private: Boolean): RemoteViews = piece(R.layout.widget_work).apply {
    val cover = if (private) null else Covers.read(ctx, w.cover)
    show(R.id.wg_cover, cover != null)
    if (cover != null) setImageViewBitmap(R.id.wg_cover, cover)
    tint(R.id.wg_button_bg) { soft(it) }
    setImageViewResource(R.id.wg_tool, TYPES[w.agent]?.second ?: R.drawable.wg_ic_book)
    tint(R.id.wg_tool) { it.ink2 }
    setTextViewText(R.id.wg_row_title, if (private) kindOf(w) else w.title); ink(R.id.wg_row_title) { it.ink1 }
    line(R.id.wg_row_detail, if (private) null else w.progress) { it.ink3 }
    setTextViewText(R.id.wg_button_text, labelOf(w))
    tint(R.id.wg_block) { soft(it) }; ink(R.id.wg_button_text) { if (w.done) it.accentText else it.ink1 }
    setOnClickFillInIntent(R.id.wg_button, actionOf(if (private) w.copy(title = "") else w, log))
    setOnClickFillInIntent(R.id.wg_row, Taps.open(linkOf(w)))
    setOnClickFillInIntent(R.id.wg_cover_box, Taps.open(linkOf(w)))
}

/**
 * As capas guardadas no aparelho, já no tamanho do widget. Quem desenha só lê do disco; a busca corre junto com a dos
 * dados. Assim a capa nunca atrasa o texto.
 */
object Covers {
    private const val W = 114
    private const val H = 162

    private fun dir(ctx: Context) = File(ctx.cacheDir, "widget_covers")
    private fun file(ctx: Context, url: String) = File(dir(ctx), "%08x.png".format(url.hashCode()))

    fun read(ctx: Context, url: String?): Bitmap? = url?.let { file(ctx, it) }?.takeIf { it.exists() }?.let { BitmapFactory.decodeFile(it.path) }

    /** Baixa as que faltam e apaga as que saíram. Capa que falha fica sem capa: o ícone do tipo aparece no lugar. */
    fun fetch(ctx: Context, works: List<Work>) {
        val wanted = works.mapNotNull { it.cover?.takeIf { u -> u.startsWith("https://") } }
        val keep = wanted.map { file(ctx, it) }.toSet()
        dir(ctx).listFiles()?.filter { it !in keep }?.forEach { it.delete() }
        for (url in wanted) if (!file(ctx, url).exists()) runCatching {
            val conn = (URL(url).openConnection() as HttpURLConnection).apply { connectTimeout = 8_000; readTimeout = 8_000 }
            val bytes = try { conn.inputStream.use { it.readBytes() } } finally { conn.disconnect() }
            // Primeiro só as medidas, para abrir a imagem já reduzida: uma capa grande não pode encher a memória.
            val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
            o.inSampleSize = maxOf(1, minOf(o.outWidth / W, o.outHeight / H)); o.inJustDecodeBounds = false
            val small = fit(BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o) ?: return@runCatching)
            dir(ctx).mkdirs()
            file(ctx, url).outputStream().use { small.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
    }

    fun clear(ctx: Context) { dir(ctx).deleteRecursively() }

    /** Corta no centro e arredonda os cantos. */
    private fun fit(src: Bitmap): Bitmap {
        val out = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888)
        val scale = maxOf(W / src.width.toFloat(), H / src.height.toFloat())
        val shader = BitmapShader(src, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP).apply {
            setLocalMatrix(Matrix().apply { setScale(scale, scale); postTranslate((W - src.width * scale) / 2, (H - src.height * scale) / 2) })
        }
        Canvas(out).drawRoundRect(RectF(0f, 0f, W.toFloat(), H.toFloat()), 15f, 15f, Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG).apply { this.shader = shader })
        return out
    }
}
