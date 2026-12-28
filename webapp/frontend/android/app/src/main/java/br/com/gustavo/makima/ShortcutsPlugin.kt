package br.com.gustavo.makima

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.net.Uri
import androidx.core.content.ContextCompat
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import org.json.JSONArray
import org.json.JSONObject

/**
 * Atalhos do ícone do app e ícones avulsos na tela inicial (spec 100, US4). Um atalho só abre uma tela: nunca grava.
 */
object Shortcuts {
    const val MAX = 4
    private const val FILE = "makima_shortcuts"
    private const val PURPLE = 0xFF5B3FA6.toInt()

    /** Os de sempre, com os mesmos números de antes: quem os tinha na tela inicial continua com eles funcionando. */
    private val USUAL = listOf(
        Item("shortcut_nova_tarefa", "makima://kaguya/nova", "Nova tarefa", "task"),
        Item("shortcut_novo_gasto", "makima://nami/novo-gasto", "Novo gasto", "expense"),
        Item("shortcut_diario", "makima://violet/novo", "Diário", "journal"),
        Item("shortcut_foco", "makima://kaguya/foco/iniciar", "Iniciar foco", "focus"),
    )
    private val UNSAID = Item("shortcut_nao_dito", "makima://violet/naodito/novo", "Não dito", "unsaid")

    class Item(val id: String, val link: String, val label: String, val icon: String)

    /** Lê o que veio da tela. O endereço é sempre um caminho do próprio app. */
    fun item(o: JSONObject): Item? {
        val path = o.optString("path")
        val label = o.optString("label").trim().take(40)
        if (!Regex("^[\\w.~-]+(/[\\w.~-]+)*$").matches(path) || label.isEmpty()) return null
        return Item("own_$path", "makima://$path", label, o.optString("icon"))
    }

    fun chosen(ctx: Context): JSONArray = JSONArray(ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString("own", "[]"))

    fun choose(ctx: Context, own: JSONArray) { ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE).edit().putString("own", own.toString()).commit(); publish(ctx) }

    /** Escreve os atalhos do ícone: os escolhidos ou, sem escolha, os de sempre. */
    @JvmStatic
    fun publish(ctx: Context) {
        runCatching {
            val own = chosen(ctx).let { a -> (0 until a.length()).mapNotNull { item(a.getJSONObject(it)) } }.take(MAX)
            // Quem fixou um dos antigos na tela inicial: o Android o apagaria, porque ele deixou de vir no pacote do app.
            val old = (USUAL + UNSAID).map { info(ctx, it) }
            ShortcutManagerCompat.enableShortcuts(ctx, old)
            ShortcutManagerCompat.updateShortcuts(ctx, old)
            ShortcutManagerCompat.setDynamicShortcuts(ctx, own.ifEmpty { USUAL }.map { info(ctx, it) })
        }
    }

    fun info(ctx: Context, i: Item): ShortcutInfoCompat = ShortcutInfoCompat.Builder(ctx, i.id)
        .setShortLabel(i.label).setLongLabel(i.label).setIcon(icon(ctx, i.icon))
        .setIntent(Intent(Intent.ACTION_VIEW, Uri.parse(i.link), ctx, MainActivity::class.java)).build()

    /** Desenho branco sobre a cor da marca. O Android recorta no formato da tela inicial da pessoa. */
    private fun icon(ctx: Context, name: String): IconCompat {
        val res = listOf("ic_shortcut_$name", "wg_ic_$name").firstNotNullOfOrNull { ctx.resources.getIdentifier(it, "drawable", ctx.packageName).takeIf { id -> id != 0 } } ?: R.drawable.ic_stat_makima
        val px = 432
        val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
        Canvas(bmp).apply {
            drawColor(PURPLE)
            val edge = px * 32 / 100
            ContextCompat.getDrawable(ctx, res)!!.mutate().apply { setTint(0xFFFFFFFF.toInt()); setBounds(edge, edge, px - edge, px - edge) }.draw(this)
        }
        return IconCompat.createWithAdaptiveBitmap(bmp)
    }
}

@CapacitorPlugin(name = "Shortcuts")
class ShortcutsPlugin : Plugin() {
    @PluginMethod
    fun canPin(call: PluginCall) = call.resolve(JSObject().put("ok", ShortcutManagerCompat.isRequestPinShortcutSupported(context)))

    /** Pede ao Android um ícone `{path, label, icon}` na tela inicial. É ele quem mostra a confirmação. */
    @PluginMethod
    fun pin(call: PluginCall) {
        val i = Shortcuts.item(call.data) ?: return call.reject("Não dá para fixar esta tela.")
        call.resolve(JSObject().put("ok", ShortcutManagerCompat.requestPinShortcut(context, Shortcuts.info(context, i), null)))
    }

    /** Os atalhos escolhidos para o ícone do app. Vazio = os de sempre. */
    @PluginMethod
    fun launcher(call: PluginCall) = call.resolve(JSObject().put("items", JSArray.from(Shortcuts.chosen(context).let { a -> Array(a.length()) { a.getJSONObject(it) } })))

    @PluginMethod
    fun setLauncher(call: PluginCall) {
        val list = call.getArray("items", JSArray())!!
        if (list.length() > Shortcuts.MAX) return call.reject("São até ${Shortcuts.MAX} atalhos.")
        if ((0 until list.length()).any { Shortcuts.item(list.getJSONObject(it)) == null }) return call.reject("Um dos atalhos não é uma tela do app.")
        Shortcuts.choose(context, list)
        call.resolve()
    }
}
