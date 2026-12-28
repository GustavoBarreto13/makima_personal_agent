package br.com.gustavo.makima

import android.app.Activity
import android.graphics.BitmapFactory
import android.os.Environment
import android.util.Base64
import androidx.activity.result.ActivityResult
import androidx.activity.result.IntentSenderRequest
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import java.io.File

/**
 * Câmera que lê (spec 099): código de barras, texto de um recibo e páginas de um documento.
 *
 * A leitura acontece no aparelho. O ML Kit manda ao Google só medidas de uso (modelo do aparelho, tempo gasto), nunca a
 * imagem nem o texto. Mesmo assim, o que é de saúde não passa por aqui: a tela usa a câmera comum.
 */
@CapacitorPlugin(name = "Scanner")
class ScannerPlugin : Plugin() {

    /** Quem pediu as páginas. O digitalizador devolve pela janela dele, fora do caminho comum dos plugins. */
    private var waiting: PluginCall? = null
    private lateinit var pages: androidx.activity.result.ActivityResultLauncher<IntentSenderRequest>

    override fun load() {
        pages = bridge.registerForActivityResult(androidx.activity.result.contract.ActivityResultContracts.StartIntentSenderForResult(), ::scanned)
        Thread { erase(System.currentTimeMillis() - 24 * 60 * 60 * 1000, older = true) }.start()
    }

    /** Lê o código de um livro. O leitor é do Google Play e não pede permissão de câmera ao app. */
    @PluginMethod
    fun scanCode(call: PluginCall) {
        val options = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_EAN_13, Barcode.FORMAT_UPC_A).enableAutoZoom().build()
        GmsBarcodeScanning.getClient(context, options).startScan()
            .addOnSuccessListener { call.resolve(JSObject().put("code", it.rawValue ?: "")) }
            .addOnCanceledListener { call.resolve(JSObject().put("code", "")) }
            .addOnFailureListener { call.reject("O leitor ainda não está pronto. Digite os números, ou tente daqui a pouco.") }
    }

    /** Lê o texto de uma foto, linha por linha, de cima para baixo. */
    @PluginMethod
    fun readText(call: PluginCall) {
        val image = try {
            val bytes = Base64.decode(call.getString("data") ?: "", Base64.DEFAULT)
            InputImage.fromBitmap(BitmapFactory.decodeByteArray(bytes, 0, bytes.size), 0)
        } catch (e: Exception) { return call.reject("Não consegui abrir a foto.") }
        val reader = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        reader.process(image)
            .addOnSuccessListener { found -> call.resolve(JSObject().put("text", rows(found.textBlocks.flatMap { it.lines }.mapNotNull { l -> l.boundingBox?.let { Row(it.top, it.bottom, it.left, l.text) } }))) }
            .addOnFailureListener { call.reject("Não consegui ler o texto desta foto.") }
            .addOnCompleteListener { reader.close() }
    }

    /** Abre o digitalizador de documentos: bordas, ordem e repetição já fazem parte dele. */
    @PluginMethod
    fun scanPages(call: PluginCall) {
        val options = GmsDocumentScannerOptions.Builder()
            .setGalleryImportAllowed(true).setPageLimit((call.getInt("max") ?: 10).coerceIn(1, 20))
            .setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_JPEG).setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_FULL).build()
        GmsDocumentScanning.getClient(options).getStartScanIntent(activity)
            .addOnSuccessListener {
                waiting?.resolve(JSObject().put("uris", JSArray()))
                waiting = call
                pages.launch(IntentSenderRequest.Builder(it).build())
            }
            // Aparelho com pouca memória ou sem o Google Play: a tela oferece a câmera comum.
            .addOnFailureListener { call.reject("O digitalizador não funciona neste aparelho. Use a câmera.") }
    }

    private fun scanned(result: ActivityResult) {
        val call = waiting ?: return
        waiting = null
        val found = if (result.resultCode == Activity.RESULT_OK) GmsDocumentScanningResult.fromActivityResultIntent(result.data)?.pages.orEmpty() else emptyList()
        call.resolve(JSObject().put("uris", JSArray(found.map { it.imageUri.toString() })))
    }

    /** Apaga as fotos temporárias da câmera tiradas desde `since`. As da galeria nunca são tocadas. */
    @PluginMethod
    fun clean(call: PluginCall) {
        val since = call.getDouble("since")?.toLong() ?: return call.reject("Desde quando?")
        erase(since, older = false)
        call.resolve()
    }

    private fun erase(limit: Long, older: Boolean) {
        // Onde o Capacitor põe a foto da câmera, e onde o digitalizador põe as páginas.
        val camera = context.getExternalFilesDir(Environment.DIRECTORY_PICTURES)?.listFiles { f -> f.name.startsWith("JPEG_") }.orEmpty()
        val scanned = File(context.cacheDir, "mlkit_docscan_ui_client").walkBottomUp().filter { it.isFile }.toList()
        (camera.toList() + scanned).filter { if (older) it.lastModified() < limit else it.lastModified() >= limit }.forEach { it.delete() }
    }

    internal data class Row(val top: Int, val bottom: Int, val left: Int, val text: String)

    companion object {
        /**
         * Junta na mesma linha o que está na mesma altura do papel. O leitor devolve a coluna de nomes e a de preços em
         * blocos separados; sem isto, "TOTAL" e "80,00" ficariam longe um do outro.
         */
        internal fun rows(found: List<Row>): String {
            val out = mutableListOf<MutableList<Row>>()
            for (r in found.sortedBy { it.top + it.bottom }) {
                val last = out.lastOrNull()?.last()
                val middle = (r.top + r.bottom) / 2
                if (last != null && middle in last.top..last.bottom) out.last().add(r) else out.add(mutableListOf(r))
            }
            return out.joinToString("\n") { line -> line.sortedBy { it.left }.joinToString(" ") { it.text } }
        }
    }
}
