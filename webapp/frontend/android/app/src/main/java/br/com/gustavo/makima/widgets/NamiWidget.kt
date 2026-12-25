package br.com.gustavo.makima.widgets

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.LocalSize
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.width
import org.json.JSONObject

/**
 * Widget da Nami (spec 092, FR-041): o "livre" da semana, quantas compras há pra conferir e o botão de lançar.
 *
 * O número e o rótulo chegam prontos do servidor, os mesmos do Início: aqui nada é calculado.
 */
class NamiWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val cfg = WidgetStore.config(context, GlanceAppWidgetManager(context).getAppWidgetId(id))
        val load = loadSource(context, SourceKey.of(SourceKey.KIND_NAMI, cfg), ::parseNami)
        provideContent { NamiContent(context, cfg, load) }
    }
}

class NamiReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = NamiWidget()
    override fun onEnabled(context: Context) = WidgetUpdater.schedule(context)
    override fun onDeleted(context: Context, appWidgetIds: IntArray) = appWidgetIds.forEach { WidgetStore.deleteConfig(context, it) }
    /** Tirou o último widget da Nami: o valor guardado para ele sai do aparelho. */
    override fun onDisabled(context: Context) = WidgetStore.pruneCache(context, WidgetStore.cacheKeys(context).filterNot { it.startsWith("nami") }.toSet())
}

@Composable
private fun NamiContent(ctx: Context, cfg: JSONObject, load: Load<NamiPayload>) {
    val c = WColors("nami")
    val g = gridOf(LocalSize.current)
    val home = openApp(ctx, "makima://nami")
    WidgetCard(c) {
        if (load !is Load.Data<NamiPayload>) {
            // Sem dado ainda (sem rede, carregando): a mensagem não pode levar embora o botão, que funciona sem internet.
            if (g.rows <= 1) Row(modifier = GlanceModifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically) {
                Box(modifier = GlanceModifier.defaultWeight()) { StateBody(c, ctx, load) }
                if (canAddExpense(load)) AddExpense(c, ctx, GlanceModifier.width(48.dp), short = true)
            } else Column(modifier = GlanceModifier.fillMaxSize()) {
                Box(modifier = GlanceModifier.fillMaxWidth().defaultWeight()) { StateBody(c, ctx, load) }
                if (canAddExpense(load)) AddExpense(c, ctx, GlanceModifier.fillMaxWidth(), short = false)
            }
            return@WidgetCard
        }
        val p = discreetNami(load.value, cfg.optBoolean("discreet"))
        val value = p.value ?: HIDDEN_VALUE
        if (g.rows <= 1) {
            // Baixo e largo (4×1): tudo numa linha, com o botão à direita.
            Row(modifier = GlanceModifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = GlanceModifier.defaultWeight().clickable(home)) {
                    WText(value, c.ink1, 18, bold = true)
                    WText(if (load.stale) "Sem conexão · ${clockLabel(load.fetchedAt)}" else inboxLabel(p.inbox) ?: p.label ?: "Dinheiro da semana", if (load.stale) c.danger else c.ink3, 12)
                }
                Spacer(GlanceModifier.width(8.dp))
                AddExpense(c, ctx, GlanceModifier.width(if (g.cols >= 3) 104.dp else 48.dp), short = g.cols < 3)
            }
        } else {
            Column(modifier = GlanceModifier.fillMaxSize()) {
                Column(modifier = GlanceModifier.fillMaxWidth().defaultWeight().clickable(home), verticalAlignment = Alignment.CenterVertically) {
                    WText(p.label ?: "Dinheiro da semana", c.ink3, 12)
                    WText(value, c.ink1, if (g.cols >= 3) 26 else 20, bold = true)
                    inboxLabel(p.inbox)?.let { WText(it, c.accentText, 13, bold = true) }
                }
                AddExpense(c, ctx, GlanceModifier.fillMaxWidth(), short = false)
                StaleLine(c, load)
            }
        }
    }
}

/** Abre o app direto no lançamento rápido (o mesmo atalho do ícone). Funciona também sem internet: o app guarda e envia depois. */
@Composable
private fun AddExpense(c: WColors, ctx: Context, modifier: GlanceModifier, short: Boolean) {
    Box(
        modifier = modifier.height(48.dp).background(c.accent).cornerRadius(16.dp).clickable(openApp(ctx, "makima://nami/novo-gasto")),
        contentAlignment = Alignment.Center,
    ) { WText(if (short) "+" else "Lançar gasto", c.onAccent, if (short) 20 else 13, bold = true) }
}
