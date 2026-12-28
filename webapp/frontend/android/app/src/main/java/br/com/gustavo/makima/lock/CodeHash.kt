package br.com.gustavo.makima.lock

import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import org.json.JSONObject

/**
 * Transforma um código em uma conferência: dá para saber se o que foi digitado é igual, mas não dá para ler o código.
 *
 * O cálculo é lento de propósito (milhares de voltas), para que testar muitos códigos custe caro. O "sal" é um número
 * sorteado que faz dois códigos iguais terem conferências diferentes.
 */
object CodeHash {
    /** Android 8 ou mais novo. Os anteriores só têm a versão antiga, compensada com mais voltas. */
    private const val STRONG = "PBKDF2WithHmacSHA256"
    private const val OLD = "PBKDF2WithHmacSHA1"
    private const val LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789" // sem 0/O, 1/I e L, que se confundem no papel

    fun make(code: String, rounds: Int? = null): JSONObject {
        val name = if (runCatching { SecretKeyFactory.getInstance(STRONG) }.isSuccess) STRONG else OLD
        val times = rounds ?: if (name == STRONG) 210_000 else 400_000
        val salt = ByteArray(16).also { SecureRandom().nextBytes(it) }
        return JSONObject().put("name", name).put("rounds", times).put("salt", hex(salt)).put("hash", hex(derive(code, name, salt, times)))
    }

    fun matches(saved: JSONObject, code: String): Boolean =
        // `isEqual` leva sempre o mesmo tempo: a demora não conta quantas letras estavam certas.
        MessageDigest.isEqual(bytes(saved.getString("hash")), derive(code, saved.getString("name"), bytes(saved.getString("salt")), saved.getInt("rounds")))

    /** Código de recuperação, para anotar em papel: 16 letras e números em quatro grupos. */
    fun recovery(): String = SecureRandom().let { r -> (1..16).map { LETTERS[r.nextInt(LETTERS.length)] }.joinToString("").chunked(4).joinToString("-") }

    /** O que a pessoa digitou, sem se importar com hífen, espaço ou maiúscula. */
    fun cleanRecovery(typed: String): String = typed.uppercase().filter { it.isLetterOrDigit() }

    private fun derive(code: String, name: String, salt: ByteArray, rounds: Int): ByteArray {
        val spec = PBEKeySpec(code.toCharArray(), salt, rounds, 256)
        try { return SecretKeyFactory.getInstance(name).generateSecret(spec).encoded } finally { spec.clearPassword() }
    }

    private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
    private fun bytes(s: String) = s.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
}
