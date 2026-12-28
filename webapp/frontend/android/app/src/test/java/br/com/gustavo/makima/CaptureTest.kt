package br.com.gustavo.makima

import org.junit.Assert.assertEquals
import org.junit.Test

/** Regras puras da câmera e da voz (spec 099). */
class CaptureTest {
    @Test fun nomeEPrecoNaMesmaAlturaViramUmaLinha() {
        val r = ScannerPlugin.Companion
        val lidas = listOf(ScannerPlugin.Row(0, 20, 0, "PADARIA"), ScannerPlugin.Row(100, 120, 0, "TOTAL"), ScannerPlugin.Row(40, 60, 0, "CAFE"), ScannerPlugin.Row(103, 123, 300, "80,00"), ScannerPlugin.Row(41, 61, 300, "6,50"))
        assertEquals("PADARIA\nCAFE 6,50\nTOTAL 80,00", r.rows(lidas))
    }

    @Test fun textoLongoSaiEmPedacosSemPerderNada() {
        assertEquals(listOf("Uma frase.", "Outra frase."), SpeakerPlugin.pieces("Uma frase. Outra frase.", 15))
        assertEquals(listOf("aaaaa", "aaaaa", "aa"), SpeakerPlugin.pieces("a".repeat(12), 5))
        assertEquals(emptyList<String>(), SpeakerPlugin.pieces("  ", 5))
    }
}
