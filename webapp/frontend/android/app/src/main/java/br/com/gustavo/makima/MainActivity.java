package br.com.gustavo.makima;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    public void onCreate(Bundle savedInstanceState) {
        // Plugins próprios precisam ser registrados ANTES do super.onCreate (que cria a ponte do Capacitor).
        registerPlugin(ShareIntentPlugin.class);
        registerPlugin(FilesPlugin.class);
        registerPlugin(ScannerPlugin.class);
        registerPlugin(VoiceInputPlugin.class);
        registerPlugin(SpeakerPlugin.class);
        registerPlugin(WidgetBridgePlugin.class);
        registerPlugin(BankReaderPlugin.class);
        registerPlugin(ProtectionPlugin.class);
        registerPlugin(FocusNoticePlugin.class);
        registerPlugin(ShortcutsPlugin.class);
        // O app pode ter sido aberto pelo menu Compartilhar: guarda o texto para o JavaScript ler.
        ShareIntentPlugin.capture(this, getIntent());
        super.onCreate(savedInstanceState);
        // Atalhos do ícone: fora da linha da tela, porque desenhar os ícones leva um instante.
        new Thread(() -> Shortcuts.publish(getApplicationContext())).start();
    }
}
