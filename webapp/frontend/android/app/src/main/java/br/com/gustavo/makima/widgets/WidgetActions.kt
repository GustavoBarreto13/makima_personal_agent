package br.com.gustavo.makima.widgets

import android.content.Context
import android.widget.Toast
import androidx.glance.GlanceId
import androidx.glance.action.ActionParameters
import androidx.glance.appwidget.action.ActionCallback
import org.json.JSONArray
import org.json.JSONObject

// Os toques dos widgets: o servidor confirma primeiro (a regra de negócio é dele), depois o cache local é ajustado
// na hora e os widgets redesenham — o usuário vê o resultado sem esperar a próxima atualização periódica.

val KEY_ID = ActionParameters.Key<Int>("id")
val KEY_TITLE = ActionParameters.Key<String>("title")
val KEY_DONE = ActionParameters.Key<Boolean>("done")

private fun toast(ctx: Context, text: String) = Toast.makeText(ctx, text, Toast.LENGTH_SHORT).show()

/** Mostra o motivo de uma recusa/queda e devolve true quando a ação NÃO deve seguir. */
private fun failed(ctx: Context, r: ApiResult): Boolean = when (r) {
    is ApiResult.Ok -> false
    ApiResult.LoginNeeded -> { toast(ctx, "Abra o app para entrar de novo."); true }
    ApiResult.Offline -> { toast(ctx, "Sem conexão. Tente de novo."); true }
    is ApiResult.Rejected -> { toast(ctx, r.message); true }
}

/** Concluir uma tarefa (toque na caixinha): tira a linha de TODAS as listas em cache e abre o "Desfazer". */
class CompleteTaskAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val id = parameters[KEY_ID] ?: return
        val title = parameters[KEY_TITLE].orEmpty()
        if (failed(context, WidgetApi.post(context, "/api/widgets/tasks/$id/complete"))) return
        WidgetCache.removeFromAgendaOverdue(context, id)
        WidgetCache.mutateTasks(context) { items -> (0 until items.length()).map { items.getJSONObject(it) }.filter { it.getInt("id") != id } }
        WidgetStore.setUndo(context, "task", id, "Concluída")
        WidgetUpdater.afterAction(context)
    }
}

/** Marcar/desmarcar o hábito de hoje. Marcar abre o "Desfazer"; desmarcar já é o desfazer. */
class ToggleHabitAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val id = parameters[KEY_ID] ?: return
        val wasDone = parameters[KEY_DONE] ?: false
        val r = if (wasDone) WidgetApi.delete(context, "/api/widgets/habits/$id/checkin") else WidgetApi.post(context, "/api/widgets/habits/$id/checkin")
        if (failed(context, r)) return
        WidgetCache.setHabitToday(context, id, !wasDone)
        if (wasDone) WidgetStore.clearUndo(context) else WidgetStore.setUndo(context, "habit", id, "Marcado hoje")
        WidgetUpdater.afterAction(context)
    }
}

/** "Desfazer" da última ação (tarefa reaberta ou hábito desmarcado). */
class UndoAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val u = WidgetStore.undo(context) ?: return WidgetUpdater.afterAction(context)
        val id = u.getInt("id")
        val r = if (u.getString("type") == "task") WidgetApi.post(context, "/api/widgets/tasks/$id/reopen") else WidgetApi.delete(context, "/api/widgets/habits/$id/checkin")
        if (failed(context, r)) return
        WidgetStore.clearUndo(context)
        // A tarefa reaberta volta para a lista e o hábito para "aberto": busca tudo de novo em vez de adivinhar.
        WidgetUpdater.refreshAllNow(context)
    }
}

/** Ajustes locais no cache logo após uma ação confirmada pelo servidor. */
object WidgetCache {
    /** Reescreve a lista de itens de cada fonte de tarefas em cache. */
    fun mutateTasks(ctx: Context, transform: (JSONArray) -> List<JSONObject>) {
        for (key in WidgetUpdater.cachedKeys(ctx).filter { it.startsWith("tasks|") }) {
            val c = WidgetStore.cached(ctx, key) ?: continue
            val items = transform(c.data.optJSONArray("items") ?: JSONArray())
            val o = JSONObject(c.data.toString())
            o.put("items", JSONArray(items))
            o.put("total", maxOf(0, c.data.optInt("total") - ((c.data.optJSONArray("items")?.length() ?: 0) - items.size)))
            o.put("late", items.count { it.optBoolean("late") })
            WidgetStore.saveCache(ctx, key, o, c.fetchedAt)
        }
    }

    /** Tira a tarefa concluída da seção "Atrasadas" da agenda em cache (a lista de tarefas é tratada em [mutateTasks]). */
    fun removeFromAgendaOverdue(ctx: Context, taskId: Int) {
        for (key in WidgetUpdater.cachedKeys(ctx).filter { it.startsWith("agenda|") }) {
            val c = WidgetStore.cached(ctx, key) ?: continue
            val old = c.data.optJSONArray("overdue") ?: continue
            val o = JSONObject(c.data.toString())
            o.put("overdue", JSONArray((0 until old.length()).map { old.getJSONObject(it) }.filter { it.getInt("id") != taskId }))
            WidgetStore.saveCache(ctx, key, o, c.fetchedAt)
        }
    }

    fun setHabitToday(ctx: Context, habitId: Int, done: Boolean) {
        val c = WidgetStore.cached(ctx, "habits") ?: return
        val o = JSONObject(c.data.toString())
        val today = o.optInt("today_index")
        val arr = o.optJSONArray("items") ?: return
        for (i in 0 until arr.length()) {
            val h = arr.getJSONObject(i)
            if (h.getInt("id") != habitId) continue
            h.put("done_today", done)
            val w = h.optJSONArray("week") ?: continue
            w.put(today, if (done) "done" else "pending")
        }
        WidgetStore.saveCache(ctx, "habits", o, c.fetchedAt)
    }
}
