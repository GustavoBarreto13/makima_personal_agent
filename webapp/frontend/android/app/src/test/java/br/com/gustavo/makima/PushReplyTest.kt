package br.com.gustavo.makima

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** "Ainda não" dado sem internet precisa chegar depois, sem insistir quando o servidor recusa de verdade. */
class PushReplyTest {
    @Test
    fun soInsisteQuandoAFalhaPassa() {
        for (c in listOf(null, 408, 429, 500, 503)) assertTrue("$c", replyShouldRetry(c))
        for (c in listOf(200, 400, 401, 403, 404, 409)) assertFalse("$c", replyShouldRetry(c))
    }
}
