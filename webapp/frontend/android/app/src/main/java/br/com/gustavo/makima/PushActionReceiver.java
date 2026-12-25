package br.com.gustavo.makima;

import android.annotation.SuppressLint;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Trata o toque nos botões da notificação (tarefas da Kaguya, compras e contas da Nami).
 *
 * <p>Chama {@code POST /api/push/action} com o token assinado que veio no push. Esse token vale só
 * para aquele item, então o receptor não precisa da sessão do usuário (que gira a cada uso).
 *
 * <ul>
 *   <li>Tarefa: deu certo, fecha a notificação; deu errado, troca por um aviso "toque para abrir".
 *   <li>Compra: a mesma notificação vira "Lançado" ou "Ignorado" com "Desfazer". Sem rede, ela fica como estava,
 *       com os botões, e diz que não deu.
 *   <li>Conta vencendo: "Paguei" vira "Lançado" com "Desfazer" e "Corrigir"; "Ainda não"
 *       fecha o aviso na hora e conta ao servidor quando houver internet.
 * </ul>
 */
public class PushActionReceiver extends BroadcastReceiver {

    /** Resposta do servidor: código HTTP e o JSON que veio junto (vazio se não era JSON). */
    static final class Resposta {
        final int status;
        final JSONObject corpo;

        Resposta(int status, JSONObject corpo) {
            this.status = status;
            this.corpo = corpo;
        }

        boolean ok() {
            return status >= 200 && status < 300;
        }
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        final String acao = intent.getStringExtra(MakimaMessagingService.EXTRA_ACTION);
        final Bundle dados = intent.getBundleExtra(MakimaMessagingService.EXTRA_DADOS);
        if (acao == null || dados == null || dados.getString("token") == null) return;

        if ("nami_not_yet".equals(acao)) {
            NotificationManagerCompat.from(ctx).cancel(MakimaMessagingService.numero(dados));
            // O servidor precisa saber, para não perguntar de novo. Sem internet, a resposta vai quando ela voltar.
            PushReplyWorker.enqueue(ctx.getApplicationContext(), dados.getString("token"), acao);
            return;
        }

        // goAsync: a rede não pode rodar na thread principal, mas o Android só deixa o receptor
        // "vivo" por alguns segundos — a thread avisa que terminou com finish().
        final PendingResult pendente = goAsync();
        final Context app = ctx.getApplicationContext();
        new Thread(() -> {
            try {
                Resposta r;
                try {
                    r = enviar(dados.getString("token"), acao);
                } catch (Exception e) {
                    r = null; // sem rede, ou a resposta se perdeu no caminho
                }
                if (acao.startsWith("nami_")) {
                    MakimaMessagingService.desenhar(app, proximaCompra(dados, r), true);
                } else {
                    terminarTarefa(app, dados, r);
                }
            } finally {
                pendente.finish();
            }
        }).start();
    }

    /**
     * Decide como a notificação de uma compra fica depois do toque.
     *
     * @param dados O que está na tela agora.
     * @param r Resposta do servidor, ou {@code null} se ele não respondeu.
     * @return Os dados para desenhar de novo a mesma notificação.
     */
    static Bundle proximaCompra(Bundle dados, Resposta r) {
        Bundle novo = new Bundle(dados);
        novo.remove("aviso"); // a mensagem de uma falha anterior não vale mais

        // Sem resposta ou com o servidor em apuros: os botões ficam. Tocar de novo é seguro, o servidor não lança duas vezes.
        if (r == null) {
            novo.putString("aviso", "Sem conexão. Toque no botão para tentar de novo.");
            return novo;
        }
        if (!r.ok()) {
            novo.putString("aviso", r.corpo.optString("detail", "Não deu agora. Toque para abrir."));
            // 408, 429 e 5xx passam sozinhos. Nos outros casos a resposta está no app: tocar no botão de novo não ajudaria.
            boolean passageiro = r.status == 408 || r.status == 429 || r.status >= 500;
            if (!passageiro) novo.putString("actions", "");
            return novo;
        }

        // "Paguei" devolve o endereço do lançamento criado, para corrigir o valor com um toque.
        String link = r.corpo.isNull("link") ? "" : r.corpo.optString("link", "");
        String desfazer = r.corpo.isNull("undo_token") ? "" : r.corpo.optString("undo_token", "");
        if (desfazer.isEmpty()) {
            // Foi um "Desfazer": volta a notificação original, com "Tá certo" e "Ignorar".
            Bundle antes = dados.getBundle("antes");
            if (antes != null) return antes;
            // Já estava pago pelo app: diz isso e tira os botões. Não há o que desfazer por aqui.
            novo.putString("title", r.corpo.optString("message", "Feito"));
            novo.putString("actions", link.isEmpty() ? "" : "nami_fix");
            if (!link.isEmpty()) novo.putString("link", link);
            return novo;
        }
        // "Lançado" ou "Ignorado": guarda como era antes, para o Desfazer trazer de volta.
        Bundle antes = new Bundle(novo);
        novo.putBundle("antes", antes);
        novo.putString("title", r.corpo.optString("message", "Feito"));
        novo.putString("token", desfazer);
        novo.putString("actions", link.isEmpty() ? "nami_undo" : "nami_undo,nami_fix");
        if (!link.isEmpty()) novo.putString("link", link);
        return novo;
    }

    /** Tarefa: fecha a notificação se deu certo, ou mostra o motivo. */
    private static void terminarTarefa(Context app, Bundle dados, Resposta r) {
        int id = MakimaMessagingService.numero(dados);
        if (r != null && r.ok()) {
            NotificationManagerCompat.from(app).cancel(id);
        } else {
            // 409 (subtarefas abertas), 401 (botão vencido)...: o servidor manda o motivo em "detail".
            mostrarFalha(app, id, dados.getString("title"), r == null
                ? "Sem conexão — toque para abrir."
                : r.corpo.optString("detail", "Não consegui — toque para abrir."));
        }
    }

    /** Faz o POST e devolve a resposta, com sucesso ou com erro. */
    static Resposta enviar(String token, String acao) throws Exception {
        URL url = new URL(BuildConfig.API_BASE_URL + "/api/push/action");
        HttpURLConnection c = (HttpURLConnection) url.openConnection();
        try {
            c.setRequestMethod("POST");
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            JSONObject corpo = new JSONObject();
            corpo.put("token", token);
            corpo.put("action", acao);
            try (OutputStream os = c.getOutputStream()) {
                os.write(corpo.toString().getBytes(StandardCharsets.UTF_8));
            }
            int status = c.getResponseCode();
            String texto = ler(status >= 400 ? c.getErrorStream() : c.getInputStream());
            try {
                return new Resposta(status, new JSONObject(texto));
            } catch (JSONException e) {
                return new Resposta(status, new JSONObject()); // ex.: página de erro do servidor de entrada, em HTML
            }
        } finally {
            c.disconnect();
        }
    }

    /** Lê o corpo inteiro. readAllBytes só existe a partir do Android 13: leitura manual para valer em qualquer versão. */
    private static String ler(InputStream entrada) throws Exception {
        if (entrada == null) return "";
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        byte[] bloco = new byte[1024];
        int n;
        while ((n = entrada.read(bloco)) != -1) buf.write(bloco, 0, n);
        return new String(buf.toByteArray(), StandardCharsets.UTF_8);
    }

    /** Troca a notificação de uma tarefa por um aviso de falha; tocar nele abre o app. */
    @SuppressLint("MissingPermission")
    private static void mostrarFalha(Context ctx, int id, String titulo, String texto) {
        Intent abrir = ctx.getPackageManager().getLaunchIntentForPackage(ctx.getPackageName());
        PendingIntent aoTocar = PendingIntent.getActivity(
            ctx, id, abrir, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        MakimaMessagingService.garantirCanal(ctx, "kaguya");
        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, "kaguya")
            .setSmallIcon(R.drawable.ic_stat_makima)
            .setContentTitle(titulo == null ? "Makima" : titulo)
            .setContentText(texto)
            .setAutoCancel(true)
            .setContentIntent(aoTocar);
        NotificationManagerCompat.from(ctx).notify(id, b.build());
    }
}
