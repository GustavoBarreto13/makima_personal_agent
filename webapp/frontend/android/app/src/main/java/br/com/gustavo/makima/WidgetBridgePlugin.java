package br.com.gustavo.makima;

import br.com.gustavo.makima.widgets.WidgetStore;
import br.com.gustavo.makima.widgets.WidgetUpdater;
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
        WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }

    /** Sair da conta: apaga o token; os widgets passam a mostrar "Abra o app". */
    @PluginMethod
    public void clear(PluginCall call) {
        WidgetStore.clearAuth(getContext());
        WidgetUpdater.refreshSoon(getContext());
        call.resolve();
    }
}
