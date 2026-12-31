package br.com.gustavo.makima;

import android.os.Bundle;
import android.view.MotionEvent;
import br.com.gustavo.makima.focus.FocusLock;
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

    // Trava do foco (spec 112): ela precisa saber quando a Makima entra e sai da frente, e de cada toque na tela.
    @Override
    public void onStart() { super.onStart(); FocusLock.started(this); }

    @Override
    public void onResume() { super.onResume(); FocusLock.resumed(this); }

    @Override
    public void onPause() { FocusLock.paused(); super.onPause(); }

    @Override
    public void onStop() { super.onStop(); FocusLock.stopped(this); }

    @Override
    public boolean dispatchTouchEvent(MotionEvent toque) { return FocusLock.touched(toque) || super.dispatchTouchEvent(toque); }
}
