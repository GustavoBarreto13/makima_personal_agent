package br.com.gustavo.makima;

import android.content.Intent;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import br.com.gustavo.makima.bank.BankNotificationListener;
import br.com.gustavo.makima.bank.BankSender;
import br.com.gustavo.makima.bank.BankStore;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Ponte da tela "Avisos do celular" com o leitor de notificações do banco: mostra o estado real, liga e desliga. */
@CapacitorPlugin(name = "BankReader")
public class BankReaderPlugin extends Plugin {

    /** Estado de verdade: a permissão é lida do Android a cada chamada. */
    @PluginMethod
    public void status(PluginCall call) {
        JSObject r = new JSObject();
        r.put("on", BankStore.INSTANCE.isOn(getContext()));
        r.put("permission", BankStore.INSTANCE.hasPermission(getContext()));
        r.put("pending", BankStore.INSTANCE.pending(getContext()));
        r.put("refused", new JSArray(BankStore.INSTANCE.refused(getContext())));
        r.put("lastSentAt", BankStore.INSTANCE.lastSentAt(getContext()));
        call.resolve(r);
    }

    /** Liga ou desliga dentro da Makima. Desligado, nada é lido, mesmo com a permissão dada. */
    @PluginMethod
    public void setOn(PluginCall call) {
        boolean on = Boolean.TRUE.equals(call.getBoolean("on", false));
        BankStore.INSTANCE.setOn(getContext(), on);
        if (on && BankStore.INSTANCE.hasPermission(getContext())) {
            // Pede ao Android para reconectar o serviço, que então confere o que está na tela agora.
            NotificationListenerService.requestRebind(BankNotificationListener.Companion.component(getContext()));
        }
        status(call);
    }

    /** A pessoa já viu o que não foi aceito: apaga do aparelho. */
    @PluginMethod
    public void clearRefused(PluginCall call) {
        BankStore.INSTANCE.clearRefused(getContext());
        status(call);
    }

    /** Abre a tela do Android em que a permissão é dada ou tirada. */
    @PluginMethod
    public void openSettings(PluginCall call) {
        Intent i = new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    /** O app abriu ou voltou para a frente: tenta mandar o que ficou esperando. */
    @Override
    protected void handleOnResume() {
        super.handleOnResume();
        BankSender.kick(getContext());
    }
}
