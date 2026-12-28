package br.com.gustavo.makima;

import br.com.gustavo.makima.focus.FocusNotice;
import br.com.gustavo.makima.lock.LockStore;
import br.com.gustavo.makima.widgets.WidgetUpdater;
import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.service.notification.StatusBarNotification;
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
 * notificação: lembretes de tarefa, compras e contas da Nami e os avisos comuns (Abrir / Depois). De um agente protegido
 * (spec 100), o aviso diz só que existe algo novo.
 * Qualquer outra mensagem segue para o plugin do Capacitor, exatamente como antes.
 */
public class MakimaMessagingService extends MessagingService {

    /** Chaves usadas entre o serviço e o receptor dos botões. */
    static final String EXTRA_ACTION = "action";
    /** Tudo o que é preciso para desenhar a notificação de novo depois do toque. */
    static final String EXTRA_DADOS = "dados";
    /** De que item o aviso fala, e se ele já mostra o resultado de um toque. */
    static final String EXTRA_ASSUNTO = "makima.assunto";
    static final String EXTRA_FEITO = "makima.feito";

    @Override
    public void onMessageReceived(@NonNull RemoteMessage message) {
        Map<String, String> dados = message.getData();
        // Aviso silencioso para os widgets: algo mudou pelo site. Não aparece nada na tela.
        if ("widgets_changed".equals(dados.get("kind"))) {
            WidgetUpdater.refreshFromPush(getApplicationContext(), dados.get("sources"));
            return;
        }
        // O foco começou, parou ou acabou em outro lugar: o aviso fixo e o alarme do fim se corrigem.
        if ("focus_changed".equals(dados.get("kind"))) {
            FocusNotice.changed(getApplicationContext(), dados.get("state"), dados.get("session_id"), dados.get("ends_at"));
            return;
        }
        // Resolvido em outro aparelho: o aviso daquele item sai daqui também.
        if ("notice_done".equals(dados.get("kind"))) {
            retirar(getApplicationContext(), dados.get("subject"));
            return;
        }
        // Algo enviado de outro aparelho. Com o app na tela, ele só confere na hora e pergunta; fechado, sai um aviso sem dizer o quê.
        if ("handoff".equals(dados.get("kind")) && naTela()) {
            super.onMessageReceived(message);
            return;
        }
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

    /** O app está na frente da pessoa agora? */
    private static boolean naTela() {
        android.app.ActivityManager.RunningAppProcessInfo eu = new android.app.ActivityManager.RunningAppProcessInfo();
        android.app.ActivityManager.getMyMemoryState(eu);
        return eu.importance == android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND;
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
        String titulo = dados.getString("title", "Makima");
        boolean protegido = LockStore.isProtected(ctx, canal);
        if (protegido) {
            titulo = "Makima";
            completo = aviso.isEmpty() ? "Há um aviso novo. Toque para abrir." : aviso;
        }
        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, canal)
            .setSmallIcon(R.drawable.ic_stat_makima)
            .setContentTitle(titulo)
            .setContentText(completo)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(completo)) // mostra as duas linhas ao abrir o aviso
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setSilent(silencioso)
            .setAutoCancel(true)
            .setContentIntent(aoTocar);
        if (dados.getString("subject") != null) {
            // Guardado no próprio aviso: é por aqui que ele é achado quando o item é resolvido em outro lugar.
            Bundle assunto = new Bundle();
            assunto.putString(EXTRA_ASSUNTO, dados.getString("subject"));
            assunto.putBoolean(EXTRA_FEITO, dados.getBundle("antes") != null);
            b.addExtras(assunto);
        }
        // "Feito" de uma tarefa some sozinho depois de um minuto, que é quando o Desfazer já não faz falta.
        if (dados.getBoolean("passageiro")) b.setTimeoutAfter(60_000);
        // Vale também para "Lançado" e para os avisos de falha: o valor da compra continua escondido na tela bloqueada.
        if ("1".equals(dados.getString("private"))) {
            b.setVisibility(NotificationCompat.VISIBILITY_PRIVATE);
        }

        int botoes = 0;
        for (String acao : dados.getString("actions", "").split(",")) {
            String rotulo = "open".equals(acao) ? dados.getString("open_label", "Abrir") : rotulo(acao);
            if (rotulo == null || token.isEmpty() || botoes == 3) continue; // o Android só mostra três
            // Protegido: agir sem ver no que se está mexendo seria um risco. Só dá para abrir, e o app pede a trava.
            if (protegido && !acao.endsWith("_undo") && !"open".equals(acao)) continue;
            botoes++;
            if ("nami_fix".equals(acao) || "open".equals(acao)) {
                // "Corrigir" e "Abrir" abrem uma tela: precisa ser o próprio botão a abrir (o Android 12+ não deixa um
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

    /** Tira os avisos de um item, menos o que está mostrando "Feito · Desfazer" neste aparelho. */
    private static void retirar(Context ctx, String assunto) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        if (nm == null || assunto == null) return;
        for (StatusBarNotification s : nm.getActiveNotifications()) {
            Notification n = s.getNotification();
            boolean feito = Build.VERSION.SDK_INT >= 26 && n.getTimeoutAfter() > 0;
            if (assunto.equals(n.extras.getString(EXTRA_ASSUNTO)) && !feito && !n.extras.getBoolean(EXTRA_FEITO)) nm.cancel(s.getTag(), s.getId());
        }
    }

    /** Texto do botão; {@code null} para ação desconhecida (o app ignora). */
    private static String rotulo(String acao) {
        switch (acao) {
            case "complete": return "Concluir";
            case "focus": return "Focar";
            case "snooze_notice": return "Depois";
            case "task_undo":
            case "focus_undo":
            case "notice_undo": return "Desfazer";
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
