package br.com.gustavo.makima;

import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import br.com.gustavo.makima.bank.BankSender;
import br.com.gustavo.makima.bank.BankStore;
import br.com.gustavo.makima.widgets.WidgetConfigActivity;
import br.com.gustavo.makima.widgets.WidgetQueue;
import br.com.gustavo.makima.widgets.WidgetStore;
import br.com.gustavo.makima.widgets.WidgetTap;
import br.com.gustavo.makima.widgets.WidgetUpdater;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Ponte entre o app (WebView) e os widgets da tela inicial (código nativo, fora do WebView).
 *
 * <p>O widget não tem a sessão do app, então o JavaScript entrega aqui o token próprio dos widgets
 * ({@code POST /api/widgets/token}, só vale em {@code /api/widgets/*}) e o endereço do servidor. Cada vez que o
 * app abre, ele renova o token e pede uma atualização; ao sair da conta, apaga tudo.
 */
@CapacitorPlugin(name = "WidgetBridge")
public class WidgetBridgePlugin extends Plugin {

    /** Guarda o token e o endereço do servidor e liga a atualização periódica dos widgets. */
    @PluginMethod
    public void setAuth(PluginCall call) {
        String token = call.getString("token");
        if (token == null || token.isEmpty()) {
            call.reject("Sem token.");
            return;
        }
        WidgetStore.setAuth(getContext(), token, call.getString("apiBase"));
        WidgetQueue.kick(getContext()); // toques nos widgets que esperavam a sessão voltar
        BankSender.kick(getContext()); // compras do banco que esperavam a sessão voltar
        WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }

    /** Sair da conta: apaga o token; os widgets passam a mostrar "Abra o app". */
    @PluginMethod
    public void clear(PluginCall call) {
        WidgetStore.clearAuth(getContext());
        BankStore.INSTANCE.setOn(getContext(), false); // saiu da conta: o leitor do banco para e a fila é apagada
        WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }

    // ── Galeria (spec 098, US6) ───────────────────────────────────────────────────────────────────────

    /** Os widgets que estão na tela inicial agora. */
    @PluginMethod
    public void installed(PluginCall call) {
        call.resolve(new JSObject().put("widgets", WidgetUpdater.installed(getContext())));
    }

    /** O pedido de adicionar que está aberto, a classe pedida e quantos já havia dela. */
    private PluginCall adding = null;
    private ComponentName addingWho = null;
    private int before = 0;

    /**
     * Abre a confirmação do Android para pôr um widget na tela inicial. Responde {@code added}, {@code cancelled} ou
     * {@code unsupported}.
     *
     * <p>O Android não avisa quando a pessoa cancela. Por isso contamos os widgets antes e depois: se não apareceu
     * nenhum novo quando ela voltou ao app, foi cancelado, e nada ficou para trás (FR-028).
     */
    @PluginMethod
    public void add(PluginCall call) {
        AppWidgetManager manager = AppWidgetManager.getInstance(getContext());
        ComponentName who = WidgetUpdater.receiverOf(getContext(), call.getString("model", ""));
        if (who == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.O || !manager.isRequestPinAppWidgetSupported()) {
            answer(call, "unsupported");
            return;
        }
        if (adding != null) answer(adding, "cancelled");
        before = manager.getAppWidgetIds(who).length;
        addingWho = who;
        adding = call;
        if (!manager.requestPinAppWidget(who, null, null)) {
            adding = null;
            answer(call, "unsupported");
        }
    }

    /** De volta ao app: a confirmação fechou. Espera um instante, porque o widget nasce logo depois. */
    @Override
    protected void handleOnResume() {
        super.handleOnResume();
        final PluginCall call = adding;
        if (call == null) return;
        adding = null;
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            boolean added = AppWidgetManager.getInstance(getContext()).getAppWidgetIds(addingWho).length > before;
            answer(call, added ? "added" : "cancelled");
        }, 800);
    }

    private static void answer(PluginCall call, String result) {
        call.resolve(new JSObject().put("result", result));
    }

    /** Abre a tela de ajuste de um widget: a mesma que o Android abre ao segurá-lo. */
    @PluginMethod
    public void configure(PluginCall call) {
        Intent intent = new Intent(getContext(), WidgetConfigActivity.class);
        intent.putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, call.getInt("appWidgetId", AppWidgetManager.INVALID_APPWIDGET_ID));
        getActivity().startActivity(intent);
        call.resolve();
    }

    /** Busca os dados de todos os widgets agora. */
    @PluginMethod
    public void refresh(PluginCall call) {
        WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }

    /** O que foi feito pelos widgets nos últimos 7 dias. */
    @PluginMethod
    public void actions(PluginCall call) {
        call.resolve(new JSObject().put("actions", WidgetStore.history(getContext())));
    }

    /** Desfaz uma dessas ações. */
    @PluginMethod
    public void undo(PluginCall call) {
        WidgetTap.undoFromApp(getContext(), call.getString("id", ""), call::resolve);
    }

    /** O modo de uso do app, para os widgets que a pessoa ligou a ele. Sem {@code mode}, cada um volta ao próprio ajuste. */
    @PluginMethod
    public void setMode(PluginCall call) {
        if (WidgetStore.setMode(getContext(), call.getString("mode"))) WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }

    /** O texto que a pessoa levou da janela de escrever para o app ("Mais opções"). Só pode ser lido uma vez. */
    @PluginMethod
    public void takeDraft(PluginCall call) {
        call.resolve(new JSObject().put("draft", WidgetStore.takeOver(getContext())));
    }
}
