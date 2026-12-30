package br.com.gustavo.makima

import android.app.Activity
import android.content.ClipData
import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.util.Base64
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.result.ActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.ActivityCallback
import com.getcapacitor.annotation.CapacitorPlugin
import java.io.File
import java.util.UUID

/**
 * Fotos e arquivos (spec 099): escolher fotos sem ver a galeria inteira, salvar, compartilhar e imprimir.
 *
 * O conteúdo que sai passa primeiro por [prepare], que o escreve numa pasta temporária do app. As outras chamadas usam só
 * o número dele: guardar o arquivo inteiro na chamada derrubaria o app quando o Android o põe em segundo plano.
 */
@CapacitorPlugin(name = "Files")
class FilesPlugin : Plugin() {

    /** Arquivos salvos nesta abertura do app: só eles podem ser apagados pelo Desfazer. */
    private val saved = HashMap<String, Uri>()
    /** A impressão lê a página aos poucos: sem guardar a referência, ela sumiria no meio. */
    private var printing: WebView? = null

    private val folder get() = File(context.cacheDir, "exportar")

    override fun load() {
        val old = System.currentTimeMillis() - 24 * 60 * 60 * 1000
        Thread { folder.listFiles()?.filter { it.lastModified() < old }?.forEach { it.deleteRecursively() } }.start()
    }

    // ── entrar ──

    @PluginMethod
    fun pickImages(call: PluginCall) {
        val max = (call.getInt("max") ?: 1).coerceIn(1, 10)
        val request = PickVisualMediaRequest.Builder().setMediaType(ActivityResultContracts.PickVisualMedia.ImageOnly).build()
        // O seletor de vários não aceita o limite 1.
        val intent = if (max == 1) ActivityResultContracts.PickVisualMedia().createIntent(context, request)
        else ActivityResultContracts.PickMultipleVisualMedia(max).createIntent(context, request)
        startActivityForResult(call, intent, "picked")
    }

    @ActivityCallback
    private fun picked(call: PluginCall?, result: ActivityResult) {
        if (call == null) return
        val uris = LinkedHashSet<Uri>()
        if (result.resultCode == Activity.RESULT_OK) result.data?.let { data ->
            data.clipData?.let { for (i in 0 until it.itemCount) uris.add(it.getItemAt(i).uri) }
            data.data?.let(uris::add)
        }
        val chosen = uris.take(10)
        // O formato vem do Android: o endereço da foto não tem ".jpg" no fim para a tela adivinhar.
        call.resolve(JSObject().put("uris", JSArray(chosen.map { it.toString() })).put("types", JSArray(chosen.map { context.contentResolver.getType(it) ?: "" })))
    }

    // ── sair ──

    /** Escreve o conteúdo na pasta temporária e devolve o número dele. */
    @PluginMethod
    fun prepare(call: PluginCall) {
        val data = call.getString("data") ?: return call.reject("Arquivo vazio.")
        val name = (call.getString("name") ?: "Arquivo").replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "-").take(120)
        try {
            val id = UUID.randomUUID().toString()
            val dir = File(folder, id).apply { mkdirs() }
            File(dir, name).writeBytes(Base64.decode(data, Base64.DEFAULT))
            call.resolve(JSObject().put("id", id))
        } catch (e: Exception) {
            call.reject("Sem espaço para preparar o arquivo.")
        }
    }

    private fun prepared(id: String?): File? =
        id?.takeIf { it.matches(Regex("[0-9a-f-]{36}")) }?.let { File(folder, it).listFiles()?.firstOrNull() }

    private fun mimeOf(file: File) =
        android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "application/octet-stream"

    /** Foto vai para a galeria, no álbum Makima. O resto pergunta onde salvar. */
    @PluginMethod
    fun save(call: PluginCall) {
        val file = prepared(call.getString("id")) ?: return call.reject("O arquivo não está mais aqui.")
        val mime = mimeOf(file)
        if (!mime.startsWith("image/") || Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE, file.name)
            return try { startActivityForResult(call, intent, "created") } catch (e: Exception) { call.reject("Não encontrei onde salvar neste aparelho.") }
        }
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, file.name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "Pictures/Makima")
        }
        val uri = context.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
        finish(call, file, uri)
    }

    @ActivityCallback
    private fun created(call: PluginCall?, result: ActivityResult) {
        if (call == null) return
        val uri = result.data?.data
        if (result.resultCode != Activity.RESULT_OK || uri == null) return call.resolve(JSObject().put("cancelled", true))
        val file = prepared(call.getString("id")) ?: return call.reject("O arquivo não está mais aqui.")
        finish(call, file, uri)
    }

    private fun finish(call: PluginCall, file: File, uri: Uri?) {
        try {
            context.contentResolver.openOutputStream(uri!!)!!.use { out -> file.inputStream().use { it.copyTo(out) } }
            val id = UUID.randomUUID().toString()
            saved[id] = uri
            file.parentFile?.deleteRecursively()
            call.resolve(JSObject().put("saved", id))
        } catch (e: Exception) {
            uri?.let(::erase)
            call.reject("Não consegui salvar. Confira o espaço do aparelho.")
        }
    }

    private fun erase(uri: Uri): Boolean = try {
        if (DocumentsContract.isDocumentUri(context, uri)) DocumentsContract.deleteDocument(context.contentResolver, uri)
        else context.contentResolver.delete(uri, null, null) > 0
    } catch (e: Exception) { false }

    /** Desfazer: apaga um arquivo que a própria Makima acabou de salvar. */
    @PluginMethod
    fun remove(call: PluginCall) {
        val uri = saved[call.getString("saved")]
        if (uri == null || !erase(uri)) return call.reject("Não consegui apagar. Apague pelo app Arquivos ou pela galeria.")
        saved.remove(call.getString("saved"))
        call.resolve()
    }

    @PluginMethod
    fun share(call: PluginCall) {
        val files = call.getArray("ids", JSArray())!!.toList<String>().mapNotNull(::prepared)
        if (files.isEmpty()) return call.reject("O arquivo não está mais aqui.")
        val uris = ArrayList(files.map { FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", it) })
        val mimes = files.map(::mimeOf).distinct()
        val intent = Intent(if (uris.size == 1) Intent.ACTION_SEND else Intent.ACTION_SEND_MULTIPLE).apply {
            type = mimes.singleOrNull() ?: if (mimes.all { it.startsWith("image/") }) "image/*" else "*/*"
            if (uris.size == 1) putExtra(Intent.EXTRA_STREAM, uris[0]) else putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
            // Sem isto alguns apps abrem sem permissão para ler o arquivo.
            clipData = ClipData.newUri(context.contentResolver, files[0].name, uris[0]).apply { uris.drop(1).forEach { addItem(ClipData.Item(it)) } }
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        activity.startActivity(Intent.createChooser(intent, null))
        call.resolve()
    }

    /** Abre a impressão do Android, que também salva em PDF. */
    @PluginMethod
    fun print(call: PluginCall) {
        val html = call.getString("html") ?: return call.reject("Nada para imprimir.")
        val title = call.getString("title") ?: "Makima"
        activity.runOnUiThread {
            // Página sem programação e sem rede: só o texto e as imagens que vieram dentro dela.
            printing = WebView(activity).apply {
                settings.javaScriptEnabled = false
                settings.blockNetworkLoads = true
                webViewClient = object : WebViewClient() {
                    override fun onPageFinished(view: WebView, url: String?) {
                        val manager = activity.getSystemService(Activity.PRINT_SERVICE) as PrintManager
                        manager.print(title, view.createPrintDocumentAdapter(title), PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build())
                        call.resolve()
                    }
                }
                loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
            }
        }
    }
}
