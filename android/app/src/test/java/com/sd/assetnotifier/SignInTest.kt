package com.sd.assetnotifier

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

class SignInTest {
    private fun block(seed: String): String =
        "-----BEGIN CERTIFICATE-----\n" +
            Base64.getMimeEncoder().encodeToString(seed.repeat(40).toByteArray()) +
            "\n-----END CERTIFICATE-----"

    // ---- Refusing http:// ------------------------------------------------

    @Test
    fun httpAddressIsRefusedBeforeAnythingIsSent() {
        for (typed in listOf("http://asset-server:8081", "HTTP://192.0.2.100:8081", "  http://x  ")) {
            val r = ServerAddress.parse(typed)
            assertTrue(typed, r is ServerAddress.Result.Refused)
            assertTrue((r as ServerAddress.Result.Refused).message.contains("https://"))
        }
    }

    @Test
    fun httpsAddressIsKeptAsAnOrigin() {
        assertEquals(
            ServerAddress.Result.Ok("https://asset-server:8081"),
            ServerAddress.parse(" https://asset-server:8081/ ")
        )
        assertEquals(ServerAddress.Result.Ok("https://192.0.2.100:8081"), ServerAddress.parse("192.0.2.100:8081"))
    }

    // ---- The bundle append -----------------------------------------------

    @Test
    fun appendAddsANewCertificateOnce() {
        val a = block("first")
        val b = block("second")
        val once = TrustBundle.append(a + "\n", b + "\n")
        assertNotNull(once)
        assertEquals(listOf(a, b), TrustBundle.blocks(once!!))
        // The same staged certificate handed back again writes nothing.
        assertNull(TrustBundle.append(once, b + "\n"))
        // Nor does the one already pinned.
        assertNull(TrustBundle.append(once, a))
    }

    @Test
    fun appendRefusesWhatIsNotACertificate() {
        val a = block("first")
        assertNull(TrustBundle.append(a, "no certificate here"))
        assertNull(TrustBundle.append(a, "-----BEGIN CERTIFICATE-----\n!!!\n-----END CERTIFICATE-----"))
        assertNull(TrustBundle.append("not a bundle", block("second")))
    }

    @Test
    fun fingerprintIsTheServerGuiShape() {
        val fp = TrustBundle.fingerprint(block("first"))!!
        assertEquals(32, fp.split(":").size)
        assertTrue(fp.matches(Regex("[0-9A-F]{2}(:[0-9A-F]{2}){31}")))
    }

    // ---- The login response ----------------------------------------------

    @Test
    fun loginResponseWithAnUnknownFieldParses() {
        val r = LoginResult.parse(
            """{"token": "abc", "member_id": 3, "name": "Brian Dawson",
               "must_change_password": true, "expires_in": 86400,
               "a_field_from_a_later_server": {"nested": [1, 2]}}"""
        )
        assertEquals(LoginResult("abc", 3, "Brian Dawson", true, 86400), r)
    }

    @Test
    fun loginResponseMissingAnOptionalFieldIsNotACrash() {
        assertEquals(LoginResult("abc", 0, "", false, 0), LoginResult.parse("""{"token": "abc"}"""))
        assertNull(LoginResult.parse("""{"name": "Brian Dawson"}"""))
        assertNull(LoginResult.parse("not json"))
    }
}
