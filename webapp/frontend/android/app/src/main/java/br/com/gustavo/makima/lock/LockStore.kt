package br.com.gustavo.makima.lock

import android.content.Context
import android.content.SharedPreferences
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONObject

/**
 * O que a proteção guarda neste aparelho (spec 100, data-model): agentes protegidos, a conferência do código e os erros.
 *
 * O código em si nunca é guardado. A conferência dele fica lacrada com uma chave que mora no cofre do Android
 * (Keystore) e não sai de lá: copiar o arquivo não permite testar códigos em outro computador.
 */
object LockStore {
    private const val FILE = "makima_lock"
    private const val SEAL_KEY = "makima-lock-seal"

    private fun prefs(ctx: Context): SharedPreferences = ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    // ── Agentes protegidos ────────────────────────────────────────────────────────────────────────────

    fun agents(ctx: Context): Set<String> = prefs(ctx).getStringSet("agents", emptySet()).orEmpty().toSet()
    fun setAgents(ctx: Context, agents: Set<String>) = prefs(ctx).edit().putStringSet("agents", agents).commit()

    /** Este agente está protegido? Aviso, widget e atalho perguntam aqui antes de mostrar conteúdo. */
    @JvmStatic
    fun isProtected(ctx: Context, agent: String?): Boolean = agent != null && agent in agents(ctx)

    // ── Código ────────────────────────────────────────────────────────────────────────────────────────

    /** `{kind, check, recovery, biometry}` ou nulo se não há código. */
    @Synchronized
    fun code(ctx: Context): JSONObject? = prefs(ctx).getString("own_lock", null)?.let { JSONObject(open(it)) }

    /** Existe um código guardado, mesmo que ele não possa ser lido agora? Na dúvida, a porta fica fechada. */
    fun hasCode(ctx: Context): Boolean = prefs(ctx).contains("own_lock")

    @Synchronized
    fun saveCode(ctx: Context, code: JSONObject?) {
        prefs(ctx).edit().apply { if (code == null) remove("own_lock") else putString("own_lock", seal(code.toString())) }.commit()
    }

    /** Sair da conta apaga a proteção daquela conta. */
    fun clear(ctx: Context) { prefs(ctx).edit().clear().commit() }

    // ── Erros e último uso ────────────────────────────────────────────────────────────────────────────

    fun errors(ctx: Context): Int = prefs(ctx).getInt("errors", 0)

    fun waitLeft(ctx: Context): Long {
        val p = prefs(ctx)
        val same = p.getInt("error_boot", -1) == boot(ctx)
        val up = SystemClock.elapsedRealtime()
        // Depois de reiniciar, a contagem recomeça a partir da primeira pergunta.
        if (!same && errors(ctx) >= CodeRules.FREE_ERRORS) p.edit().putInt("error_boot", boot(ctx)).putLong("error_at", up).commit()
        return CodeRules.waitLeft(errors(ctx), if (same) p.getLong("error_at", 0) else null, up)
    }

    /** Conta a tentativa ANTES de conferir: fechar o app no meio não devolve a chance. */
    fun countTry(ctx: Context) {
        prefs(ctx).edit().putInt("errors", errors(ctx) + 1).putInt("error_boot", boot(ctx)).putLong("error_at", SystemClock.elapsedRealtime()).commit()
    }

    fun codeUsed(ctx: Context) {
        prefs(ctx).edit().putInt("errors", 0).putInt("code_boot", boot(ctx)).putLong("code_at", System.currentTimeMillis()).commit()
    }

    /** Por que a digital não basta agora (`fingers`, `reboot`, `days`), ou nulo. */
    fun codeNeeded(ctx: Context, fingersChanged: Boolean): String? = prefs(ctx).let {
        CodeRules.codeNeeded(it.getInt("code_boot", -2) == boot(ctx), it.getLong("code_at", 0), System.currentTimeMillis(), fingersChanged)
    }

    /** Quantas vezes o celular já ligou: muda a cada reinício. */
    private fun boot(ctx: Context): Int = Settings.Global.getInt(ctx.contentResolver, Settings.Global.BOOT_COUNT, 0)

    // ── Lacre ─────────────────────────────────────────────────────────────────────────────────────────

    private fun sealKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(SEAL_KEY, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(SEAL_KEY, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }

    private fun seal(text: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, sealKey()) }
        return Base64.encodeToString(c.iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(c.doFinal(text.toByteArray()), Base64.NO_WRAP)
    }

    private fun open(sealed: String): String {
        val (iv, body) = sealed.split(":").map { Base64.decode(it, Base64.NO_WRAP) }
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, sealKey(), GCMParameterSpec(128, iv)) }
        return String(c.doFinal(body))
    }

    fun list(agents: Set<String>) = JSONArray(agents.sorted())
}

/**
 * A chave presa às digitais do celular. O Android a destrói quando alguém cadastra outra digital, e é assim que a Makima
 * sabe que precisa pedir o código.
 */
object FingerKey {
    private const val NAME = "makima-lock-finger"

    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    /** Cria a chave de novo, para as digitais de agora. */
    fun renew() {
        runCatching {
            store().deleteEntry(NAME)
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(NAME, KeyProperties.PURPOSE_ENCRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setUserAuthenticationRequired(true).setInvalidatedByBiometricEnrollment(true)
                    .apply { if (Build.VERSION.SDK_INT >= 30) setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG) }.build())
            }.generateKey()
        } // sem digital forte cadastrada, o Android recusa: a digital fica indisponível e o código continua valendo
    }

    fun remove() { runCatching { store().deleteEntry(NAME) } }

    /** O cadeado que só abre com a digital, ou nulo se as digitais mudaram ou não há chave. */
    fun cipher(): Cipher? = runCatching {
        val key = store().getKey(NAME, null) as SecretKey
        Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key) }
    }.getOrNull()
}
