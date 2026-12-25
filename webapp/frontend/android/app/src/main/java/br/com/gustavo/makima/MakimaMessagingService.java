package br.com.gustavo.makima;

import android.annotation.SuppressLint;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import com.capacitorjs.plugins.pushnotifications.MessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.util.Map;

/**
 * Recebe os pushes do Firebase.
 *
 * <p>Avisos com botões chegam como "só dados": o Android NÃO desenha nada sozinho, então este serviço monta a
 * notificação. São os lembretes de tarefa (Concluir / Adiar 1h / Amanhã) e as compras da Nami (Tá certo / Ignorar).
 * Qualquer outra mensagem segue para o plugin do Capacitor, exatamente como antes.
 */
public class MakimaMessagingService extends MessagingService {

    /** Chaves usadas entre o serviço e o receptor dos botões. */
    static final String EXTRA_ACTION = "action";
    /** Tudo o que é preciso para desenhar a notificação de novo depois do toque. */
    static final String EXTRA_DADOS = "dados";

    @Override
    public void onMessageReceived(@NonNull RemoteMessage message) {
        Map<String, String> dados = message.getData();
        // Sem o bloco "notification", ninguém mais desenha este aviso. Não olhamos o tipo (kind) de propósito: assim um
        // tipo criado no futuro aparece mesmo em um app antigo, só que sem os botões que ele não conhece.
        if (message.getNotification() == null && dados.get("title") != null) {
            Bundle b = new Bundle();
            for (Map.Entry<String, String> e : dados.entrySet()) b.putString(e.getKey(), e.getValue());
            desenhar(getApplicationContext(), b, false);
            return;
        }
        super.onMessageReceived(message);
    }

    /**
     * Desenha a notificação com os botões pedidos em {@code actions}.
     *
     * @param ctx Contexto do app.
     * @param dados Dados do push: {@code title, body, link, channel_id, private, task_id, token, actions} e, se algo deu
     *     errado no toque anterior, {@code aviso}.
     * @param silencioso {@code true} ao trocar uma notificação que já está na tela (não toca nem vibra de novo).
     */
    @SuppressLint("MissingPermission") // sem a permissão (Android 13+) o aviso é simplesmente ignorado
    static void desenhar(Context ctx, Bundle dados, boolean silencioso) {
        String canal = dados.getString("channel_id", "kaguya");
        String texto = dados.getString("body", "");
        String aviso = dados.getString("aviso", "");
        String token = dados.getString("token", "");
        String link = dados.getString("link", "makima://kaguya");
        int id = numero(dados);

        garantirCanal(ctx, canal);

        // Tocar no corpo da notificação abre a tela certa (deep link tratado pelo NativeBridge).
        Intent abrir = new Intent(Intent.ACTION_VIEW, Uri.parse(link));
        abrir.setPackage(ctx.getPackageName());
        abrir.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent aoTocar = PendingIntent.getActivity(
            ctx, id, abrir, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        String completo = aviso.isEmpty() ? texto : aviso + "\n" + texto;
        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, canal)
            .setSmallIcon(R.drawable.ic_stat_makima)
            .setContentTitle(dados.getString("title", "Makima"))
            .setContentText(completo)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(completo)) // mostra as duas linhas ao abrir o aviso
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setSilent(silencioso)
            .setAutoCancel(true)
            .setContentIntent(aoTocar);
        // Vale também para "Lançado" e para os avisos de falha: o valor da compra continua escondido na tela bloqueada.
        if ("1".equals(dados.getString("private"))) {
            b.setVisibility(NotificationCompat.VISIBILITY_PRIVATE);
        }

        for (String acao : dados.getString("actions", "").split(",")) {
            String rotulo = rotulo(acao);
            if (rotulo == null || token.isEmpty()) continue;
            if ("nami_fix".equals(acao)) {
                // "Corrigir" abre a tela do lançamento: precisa ser o próprio botão a abrir (o Android 12+ não deixa um
                // receptor abrir telas).
                b.addAction(0, rotulo, aoTocar);
                continue;
            }
            Intent it = new Intent(ctx, PushActionReceiver.class);
            // Endereço único por notificação e botão: senão o Android reaproveitaria o PendingIntent de outra.
            it.setData(Uri.parse("makima-push://" + id + "/" + acao));
            it.putExtra(EXTRA_ACTION, acao);
            it.putExtra(EXTRA_DADOS, dados);
            b.addAction(0, rotulo, PendingIntent.getBroadcast(
                ctx, id, it, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        }

        NotificationManagerCompat.from(ctx).notify(id, b.build());
    }

    /** Texto do botão; {@code null} para ação desconhecida (o app ignora). */
    private static String rotulo(String acao) {
        switch (acao) {
            case "complete": return "Concluir";
            case "snooze_1h": return "Adiar 1h";
            case "tomorrow": return "Amanhã";
            case "nami_accept": return "Tá certo";
            case "nami_ignore": return "Ignorar";
            case "nami_undo": return "Desfazer";
            case "nami_paid": return "Paguei";
            case "nami_not_yet": return "Ainda não";
            case "nami_fix": return "Corrigir";
            default: return null;
        }
    }

    /** Número estável por tarefa ou compra: um novo aviso do mesmo item substitui o anterior em vez de empilhar. */
    static int numero(Bundle dados) {
        try {
            return Integer.parseInt(dados.getString("task_id", "0"));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    /** O JS cria os canais ao iniciar o push; se o aparelho recebeu antes disso, cria o canal aqui. */
    static void garantirCanal(Context ctx, String canal) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        if (nm != null && nm.getNotificationChannel(canal) == null) {
            nm.createNotificationChannel(
                new NotificationChannel(canal, canal, NotificationManager.IMPORTANCE_HIGH));
        }
    }
}
