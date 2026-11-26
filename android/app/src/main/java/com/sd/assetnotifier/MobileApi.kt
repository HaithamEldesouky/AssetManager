package com.sd.assetnotifier

import org.json.JSONObject
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.cert.X509Certificate
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.X509TrustManager

/** What `POST /mobile/v1/login` answers. Unknown fields are ignored (ADR-0023). */
data class LoginResult(
    val token: String,
    val memberId: Int,
    val name: String,
    val mustChangePassword: Boolean,
    val expiresIn: Int,
) {
    companion object {
        /**
         * Null when there is no token: that is the one field a sign-in cannot
         * go on without. Every other field missing reads as its default, and a
         * field this build does not know is not looked at.
         */
        fun parse(body: String): LoginResult? {
            val o = try {
                JSONObject(body)
            } catch (e: Exception) {
                return null
            }
            val token = o.optString("token", "")
            if (token.isEmpty()) return null
            return LoginResult(
                token = token,
                memberId = o.optInt("member_id", 0),
                name = o.optString("name", ""),
                mustChangePassword = o.optBoolean("must_change_password", false),
                expiresIn = o.optInt("expires_in", 0),
            )
        }
    }
}

/** A refusal from the server, or a connection that never got an answer. */
class ApiError(
    val status: Int,
    val code: String,
    val retryAfter: Int = 0,
) : Exception(code) {
    /** The certificate did not verify against the bundle: the sign-in screen offers Re-pair. */
    val untrusted get() = code == UNTRUSTED

    /**
     * The Mobile Session is gone - logged out, expired, revoked. A wrong
     * password is a 401 too, on sign-in and on a password change, and is not
     * the session ending.
     */
    val sessionGone get() = status == 401 && code != "bad_password"

    /** The words the phone shows. */
    fun words(): String = when (code) {
        UNREACHABLE -> "The server cannot be reached. Check the address and that this phone is on the office network."
        UNTRUSTED -> "The server's certificate is not one this phone trusts. If the certificate was changed, Re-pair."
        "bad_password" -> "Wrong name or password."
        "no_password" -> "You have no Own Password yet, so you cannot sign in on a phone. Ask the Admin to set one in Manage Users."
        "locked" -> "Too many wrong passwords. Sign-in is locked for " + minutes(retryAfter) + "."
        "too_short" -> "The new password is too short."
        "insecure" -> "The server refused a connection that is not HTTPS."
        "reason_required" -> "Say why it is rejected."
        "no_session" -> "You have been signed out. Sign in again."
        else -> "The server refused the request ($status${if (code.isEmpty()) "" else ", $code"})."
    }

    companion object {
        const val UNREACHABLE = "unreachable"
        const val UNTRUSTED = "untrusted"

        fun minutes(seconds: Int): String {
            val m = (seconds + 59) / 60
            return if (m <= 1) "1 minute" else "$m minutes"
        }
    }
}

/**
 * The `/mobile/v1` routes, over a connection the trust bundle verifies.
 *
 * Every call here blocks: the caller runs it off the main thread. [origin] is
 * what [ServerAddress.parse] returned and [bundle] the pinned PEM.
 * [lastFingerprint] is the certificate the previous connection verified, sent
 * as `X-Cert-Fingerprint` because the header has to be written before this
 * connection's own handshake; [onVerified] hands back this one's.
 */
class MobileApi(
    private val origin: String,
    bundle: String,
    private val lastFingerprint: String,
    private val onVerified: (String) -> Unit,
) {
    private val tls: SSLContext = TrustBundle.sslContext(bundle)

    fun login(name: String, password: String, phoneModel: String): LoginResult {
        val body = JSONObject()
            .put("name", name)
            .put("password", password)
            .put("phone_model", phoneModel)
            .put("cert_fingerprint", lastFingerprint)
        val text = request("POST", "/mobile/v1/login", null, body)
        return LoginResult.parse(text) ?: throw ApiError(200, "bad_response")
    }

    fun changePassword(token: String, current: String, new: String) {
        val body = JSONObject().put("current_password", current).put("new_password", new)
        request("POST", "/mobile/v1/password", token, body)
    }

    fun logout(token: String) {
        request("POST", "/mobile/v1/logout", token, null)
    }

    /** The Engineer's own Pending Transactions, oldest first. */
    fun pending(token: String): List<Transaction> =
        Transaction.parseList(request("GET", "/mobile/v1/pending", token, null))
            ?: throw ApiError(200, "bad_response")

    /** One page of the Engineer's own history, newest first; [state] "" is every state. */
    fun history(token: String, state: String, page: Int): HistoryPage {
        val query = "?page=$page" + if (state.isEmpty()) "" else "&state=$state"
        return HistoryPage.parse(request("GET", "/mobile/v1/history$query", token, null))
            ?: throw ApiError(200, "bad_response")
    }

    fun confirm(token: String, id: Int) {
        request("POST", "/mobile/v1/confirm/$id", token, null)
    }

    fun reject(token: String, id: Int, reason: String) {
        request("POST", "/mobile/v1/reject/$id", token, JSONObject().put("reason", reason))
    }

    /**
     * The staged certificate, or null in the ordinary state (404). Called after
     * a request has succeeded, so a phone learns a rotation's next certificate
     * while the current one is still being served (ADR-0020).
     */
    fun fetchNextCert(): String? = try {
        request("GET", "/mobile/v1/cert/next", null, null)
    } catch (e: ApiError) {
        if (e.status == 404) null else throw e
    }

    private fun request(method: String, path: String, token: String?, body: JSONObject?): String {
        val conn = URL(origin + path).openConnection() as HttpsURLConnection
        conn.sslSocketFactory = tls.socketFactory
        conn.connectTimeout = 8000
        conn.readTimeout = 15000
        conn.requestMethod = method
        conn.setRequestProperty("Accept", "application/json")
        if (token != null) conn.setRequestProperty("Authorization", "Bearer $token")
        if (lastFingerprint.isNotEmpty()) conn.setRequestProperty("X-Cert-Fingerprint", lastFingerprint)
        try {
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = conn.responseCode
            (conn.serverCertificates.firstOrNull() as? X509Certificate)?.let {
                onVerified(TrustBundle.fingerprintOf(it.encoded))
            }
            val text = readCapped(if (status in 200..299) conn.inputStream else conn.errorStream)
            if (status !in 200..299) {
                val o = try { JSONObject(text) } catch (e: Exception) { JSONObject() }
                throw ApiError(status, o.optString("code", ""), o.optInt("retry_after", 0))
            }
            return text
        } catch (e: SSLHandshakeException) {
            throw ApiError(0, ApiError.UNTRUSTED)
        } catch (e: SSLPeerUnverifiedException) {
            throw ApiError(0, ApiError.UNTRUSTED)
        } catch (e: IOException) {
            throw ApiError(0, ApiError.UNREACHABLE)
        } finally {
            conn.disconnect()
        }
    }

    companion object {
        /**
         * `GET /mobile/v1/cert` over a connection that verifies nothing: the
         * one request in this app that does, because a self-signed server
         * cannot be verified before its certificate is in hand (ADR-0010).
         * What crosses it is a public file - no credential, no token - and
         * what comes back is not trusted either: it is measured and shown to
         * the Engineer, who compares the fingerprint and decides.
         *
         * The relaxed manager and verifier are set on this one connection
         * only and are never seen by [MobileApi]. The body is capped at
         * 64 KiB, nothing having vouched for what is at the other end.
         * Returns the PEM, or null for anything that is not a certificate.
         */
        fun fetchOfferedCert(origin: String): String? {
            val context = SSLContext.getInstance("TLS")
            context.init(null, arrayOf(PairingOnly), null)
            val conn = URL("$origin/mobile/v1/cert").openConnection() as HttpsURLConnection
            conn.sslSocketFactory = context.socketFactory
            conn.hostnameVerifier = HostnameVerifier { _, _ -> true }
            conn.connectTimeout = 8000
            conn.readTimeout = 15000
            try {
                if (conn.responseCode != HttpURLConnection.HTTP_OK) return null
                val pem = readCapped(conn.inputStream)
                // A server answering /cert with a private key is not a
                // server to pin, whatever else it sent.
                if (pem.contains("PRIVATE KEY")) return null
                val blocks = TrustBundle.blocks(pem)
                if (blocks.isEmpty() || TrustBundle.fingerprint(blocks[0]) == null) return null
                return blocks.joinToString("\n") + "\n"
            } catch (e: IOException) {
                throw ApiError(0, ApiError.UNREACHABLE)
            } finally {
                conn.disconnect()
            }
        }

        private fun readCapped(stream: InputStream?): String {
            if (stream == null) return ""
            return stream.use {
                val buf = ByteArray(65536)
                var n = 0
                while (n < buf.size) {
                    val got = it.read(buf, n, buf.size - n)
                    if (got < 0) break
                    n += got
                }
                String(buf, 0, n, Charsets.UTF_8)
            }
        }
    }

    /**
     * Accepts whatever the server presents, for [fetchOfferedCert] and
     * nothing else. Private to this class so no other connection can be
     * handed it.
     */
    private object PairingOnly : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }
}
