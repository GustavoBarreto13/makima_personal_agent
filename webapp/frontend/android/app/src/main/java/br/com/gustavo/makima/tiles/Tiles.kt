package br.com.gustavo.makima.tiles

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import br.com.gustavo.makima.focus.FocusNotice
import br.com.gustavo.makima.widgets.ApiResult
import br.com.gustavo.makima.widgets.CaptureActivity
import br.com.gustavo.makima.widgets.WidgetApi
import br.com.gustavo.makima.widgets.clockLabel
import br.com.gustavo.makima.widgets.instantMs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

// Os seis blocos do painel rápido (spec 100, US4): os quadradinhos ao puxar a barra de cima. Nenhum grava sozinho; o de
// Silêncio só muda os avisos deste aparelho. Com o celular bloqueado, o Android pede o desbloqueio antes de abrir.

/** Um bloco que abre uma tela. */
abstract class OpenTile : TileService() {
    protected abstract fun screen(ctx: Context): Intent

    protected fun link(uri: String): Intent = Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage(packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    override fun onStartListening() = paint(Tile.STATE_INACTIVE, null)

    protected fun paint(state: Int, detail: String?) {
        val t = qsTile ?: return
        t.state = state
        if (Build.VERSION.SDK_INT >= 29) t.subtitle = detail
        t.updateTile()
    }

    override fun onClick() = unlockAndRun { open() }

    @SuppressLint("StartActivityAndCollapseDeprecated") // o jeito novo só existe a partir do Android 14
    private fun open() {
        val i = screen(this)
        if (Build.VERSION.SDK_INT >= 34) startActivityAndCollapse(PendingIntent.getActivity(this, javaClass.name.hashCode(), i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        else @Suppress("DEPRECATION") startActivityAndCollapse(i)
    }
}

/** Registrar, Gasto e Nota abrem a janela de escrever, a mesma do widget de Captura. */
class CaptureTile : OpenTile() { override fun screen(ctx: Context) = CaptureActivity.intent(ctx, "texto", null, null) }
class ExpenseTile : OpenTile() { override fun screen(ctx: Context) = CaptureActivity.intent(ctx, "gasto", null, null) }
class NoteTile : OpenTile() { override fun screen(ctx: Context) = CaptureActivity.intent(ctx, "nota", null, null) }
class VoiceTile : OpenTile() { override fun screen(ctx: Context) = link("makima://falar") }

/** Foco: aceso enquanto há um em andamento, com a hora em que termina. O cronômetro não tem fim: diz só que está contando. */
class FocusTile : OpenTile() {
    override fun screen(ctx: Context) = link("makima://foco")

    override fun onStartListening() {
        val f = FocusNotice.current(this) ?: return paint(Tile.STATE_INACTIVE, null)
        paint(Tile.STATE_ACTIVE, if (f.pausedAt != null) "Pausado" else if (f.countUp) "Contando" else "Até ${clockLabel(f.endsAt)}")
    }
}

/** Silêncio: uma hora sem avisos da Makima neste aparelho. Tocar de novo acaba com ele. */
class QuietTile : TileService() {
    private val scope = CoroutineScope(Dispatchers.Main)
    private val prefs get() = getSharedPreferences("makima_quiet", Context.MODE_PRIVATE)

    override fun onStartListening() {
        paint()
        // Pode ter mudado pelas Preferências do app.
        scope.launch { val r = WidgetApi.get(applicationContext, "/api/widgets/quiet"); if (r is ApiResult.Ok) keep(r.json) }
    }

    override fun onClick() {
        val on = until() > System.currentTimeMillis()
        paint("Um instante…")
        scope.launch {
            val r = WidgetApi.post(applicationContext, "/api/widgets/quiet", JSONObject().put("minutes", if (on) 0 else MINUTES))
            // Sem resposta, o bloco não finge que silenciou.
            if (r is ApiResult.Ok) keep(r.json) else paint(if (r == ApiResult.LoginNeeded) "Abra o app" else "Sem conexão")
        }
    }

    private fun until() = prefs.getLong("until", 0)

    private suspend fun keep(o: JSONObject) {
        withContext(Dispatchers.IO) { prefs.edit().putLong("until", if (o.isNull("quiet_until")) 0 else instantMs(o.optString("quiet_until")) ?: 0).commit() }
        paint()
    }

    private fun paint(note: String? = null) {
        val t = qsTile ?: return
        val on = until() > System.currentTimeMillis()
        t.state = if (on) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        if (Build.VERSION.SDK_INT >= 29) t.subtitle = note ?: if (on) "Até ${clockLabel(until())}" else "Por 1 hora"
        t.updateTile()
    }

    private companion object { const val MINUTES = 60 }
}
