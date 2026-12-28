package br.com.gustavo.makima;

import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Entrega ao JavaScript o que outro app compartilhou com a Makima: texto, link, trecho selecionado e arquivos.
 *
 * <p>O conteúdo chega por uma Intent, ao abrir o app (MainActivity.onCreate) ou com ele já aberto (onNewIntent). Os
 * arquivos são copiados na hora para a pasta particular do app, porque a permissão do outro app vale pouco tempo. Cada
 * item espera em {@code items} até o JavaScript chamar {@code discard()}; o evento {@code shareReceived} só avisa.
 */
@CapacitorPlugin(name = "ShareIntent")
public class ShareIntentPlugin extends Plugin {

    /** Mesmo limite do servidor. */
    private static final long MAX_BYTES = 20L * 1024 * 1024;
    private static final int MAX_FILES = 10;
    /** Cópia esquecida some depois de um dia. */
    private static final long KEEP_MS = 24L * 60 * 60 * 1000;

    /** Estático: a MainActivity guarda o conteúdo ANTES de a ponte do Capacitor existir. */
    private static final Map<String, JSObject> items = new LinkedHashMap<>();
    /** Copiar 20 MB não pode travar a tela. Uma cópia por vez, na ordem em que chegaram. */
    private static final ExecutorService copier = Executors.newSingleThreadExecutor();
    private static ShareIntentPlugin live = null;

    @Override
    public void load() {
        live = this;
        Context context = getContext();
        copier.execute(() -> sweep(folder(context)));
    }

    @Override
    protected void handleOnDestroy() {
        if (live == this) live = null;
    }

    /** Guarda o conteúdo de uma Intent de compartilhamento (ignora qualquer outra). */
    static void capture(Context context, Intent intent) {
        if (intent == null || intent.getAction() == null) return;
        String action = intent.getAction();
        if (Intent.ACTION_PROCESS_TEXT.equals(action)) {
            CharSequence picked = intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT);
            addText(picked == null ? null : picked.toString(), null, true);
        } else if (Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            List<Uri> files = streams(intent, Intent.ACTION_SEND_MULTIPLE.equals(action));
            if (files.isEmpty()) addText(intent.getStringExtra(Intent.EXTRA_TEXT), intent.getStringExtra(Intent.EXTRA_SUBJECT), false);
            Context app = context.getApplicationContext();
            for (Uri uri : files.subList(0, Math.min(files.size(), MAX_FILES))) copier.execute(() -> addFile(app, uri));
            if (files.size() > MAX_FILES) add(error("Recebo até 10 arquivos por vez. Os outros ficaram de fora."));
        } else {
            return;
        }
        // Evita tratar o mesmo compartilhamento de novo se a Activity for recriada com a mesma Intent.
        intent.setAction(Intent.ACTION_MAIN);
    }

    @SuppressWarnings("deprecation") // a forma nova só existe a partir do Android 13
    private static List<Uri> streams(Intent intent, boolean many) {
        List<Uri> found = new ArrayList<>();
        if (many) {
            ArrayList<Uri> list = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (list != null) for (Uri uri : list) if (uri != null) found.add(uri);
        } else {
            Uri uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri != null) found.add(uri);
        }
        return found;
    }

    private static void addText(String text, String subject, boolean selected) {
        if (text == null || text.trim().isEmpty()) return;
        JSObject item = new JSObject();
        // O bastante para um texto longo; mais que isso travaria a passagem para a tela.
        item.put("text", text.length() > 100_000 ? text.substring(0, 100_000) : text);
        if (subject != null) item.put("subject", subject);
        item.put("selected", selected);
        add(item);
    }

    private static JSObject error(String message) {
        JSObject item = new JSObject();
        item.put("error", message);
        return item;
    }

    private static void add(JSObject item) {
        String id = UUID.randomUUID().toString();
        item.put("id", id);
        synchronized (items) {
            items.put(id, item);
        }
        ShareIntentPlugin plugin = live;
        if (plugin != null) plugin.notifyListeners("shareReceived", new JSObject());
    }

    /** Copia um arquivo para a pasta do app. O tipo é conferido depois, pelo conteúdo. */
    private static void addFile(Context context, Uri uri) {
        // Só conteúdo de outro app: um endereço direto (file://) ou deste app poderia apontar para dados internos.
        boolean own = uri.getAuthority() != null && uri.getAuthority().startsWith(context.getPackageName());
        if (!ContentResolver.SCHEME_CONTENT.equals(uri.getScheme()) || own) {
            add(error("Não posso abrir este arquivo."));
            return;
        }
        File folder = new File(folder(context), UUID.randomUUID().toString());
        File target = new File(folder, "arquivo");
        try {
            String name = displayName(context, uri);
            if (!folder.mkdirs()) throw new java.io.IOException("pasta");
            long size = 0;
            try (InputStream in = context.getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(target)) {
                if (in == null) throw new java.io.IOException("vazio");
                byte[] buffer = new byte[64 * 1024];
                for (int n; (n = in.read(buffer)) > 0; ) {
                    size += n;
                    if (size > MAX_BYTES) break;
                    out.write(buffer, 0, n);
                }
            }
            if (size > MAX_BYTES) {
                erase(folder);
                add(error("“" + name + "” passa do limite de 20 MB."));
                return;
            }
            JSObject item = new JSObject();
            item.put("name", name);
            item.put("path", target.getAbsolutePath());
            add(item);
        } catch (Exception e) {
            erase(folder);
            add(error("Não consegui abrir o arquivo. Tente compartilhar de novo."));
        }
    }

    /** Nome do arquivo, com a extensão certa quando o outro app não a manda. */
    private static String displayName(Context context, Uri uri) {
        String name = null;
        try (Cursor c = context.getContentResolver().query(uri, new String[] { OpenableColumns.DISPLAY_NAME }, null, null, null)) {
            if (c != null && c.moveToFirst()) name = c.getString(0);
        } catch (Exception ignored) { /* sem nome: usa o padrão */ }
        if (name == null || name.trim().isEmpty()) name = "Arquivo";
        name = name.replaceAll("[\\\\/\\p{Cntrl}]", "-");
        if (name.lastIndexOf('.') <= 0) {
            String ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(context.getContentResolver().getType(uri));
            if (ext != null) name = name + "." + ext;
        }
        return name;
    }

    private static File folder(Context context) {
        return new File(context.getFilesDir(), "recebidos");
    }

    private static void erase(File folder) {
        File[] files = folder.listFiles();
        if (files != null) for (File f : files) f.delete();
        folder.delete();
    }

    private static void sweep(File root) {
        File[] folders = root.listFiles();
        if (folders == null) return;
        for (File f : folders) if (System.currentTimeMillis() - f.lastModified() > KEEP_MS) erase(f);
    }

    @Override
    protected void handleOnNewIntent(Intent intent) {
        super.handleOnNewIntent(intent);
        capture(getContext(), intent);
    }

    @PluginMethod
    public void pending(PluginCall call) {
        JSArray list = new JSArray();
        synchronized (items) {
            for (JSObject item : items.values()) list.put(item);
        }
        JSObject res = new JSObject();
        res.put("items", list);
        call.resolve(res);
    }

    @PluginMethod
    public void discard(PluginCall call) {
        JSArray ids = call.getArray("ids", new JSArray());
        for (int i = 0; i < ids.length(); i++) {
            JSObject gone;
            synchronized (items) {
                gone = items.remove(ids.optString(i));
            }
            String path = gone == null ? null : gone.getString("path");
            if (path != null) erase(new File(path).getParentFile());
        }
        call.resolve();
    }
}
