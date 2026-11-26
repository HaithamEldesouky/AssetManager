package com.sd.assetnotifier

import java.io.ByteArrayInputStream
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.util.Base64
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory

/**
 * The certificates this phone trusts, as one PEM bundle, and nothing else.
 *
 * The bundle starts as the one certificate the Engineer accepted at pairing
 * (ADR-0010) and grows only by what `GET /mobile/v1/cert/next` hands back over
 * a connection the bundle already verified (ADR-0020, ADR-0023). Every request
 * after pairing verifies against [sslContext], built from these certificates
 * alone: no system CA, no trust-all manager, and hostname verification left as
 * Android has it (rule 1).
 *
 * Plain Kotlin and `java.security`, so the unit tests run it on the JVM.
 */
object TrustBundle {
    private const val HEAD = "-----BEGIN CERTIFICATE-----"
    private const val TAIL = "-----END CERTIFICATE-----"

    /** Every PEM certificate block in [pem], in order. Anything else is left behind. */
    fun blocks(pem: String): List<String> {
        val out = mutableListOf<String>()
        var at = 0
        while (true) {
            val start = pem.indexOf(HEAD, at)
            if (start < 0) return out
            val end = pem.indexOf(TAIL, start + 1)
            if (end < 0) return out
            at = end + TAIL.length
            out.add(pem.substring(start, at))
        }
    }

    /**
     * The SHA-256 fingerprint of one PEM block, or null if its base64 does not
     * decode. Colon-separated uppercase hex over the DER bytes, the shape the
     * Server GUI and the desktop Notifier print, so the two can be read
     * against each other.
     */
    fun fingerprint(block: String): String? {
        val body = block.substringAfter(HEAD).substringBefore(TAIL).filterNot { it.isWhitespace() }
        val der = try {
            Base64.getDecoder().decode(body)
        } catch (e: IllegalArgumentException) {
            return null
        }
        if (der.isEmpty()) return null
        return fingerprintOf(der)
    }

    fun fingerprintOf(der: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(der)
            .joinToString(":") { "%02X".format(it) }

    /**
     * [held] with the first certificate of [incoming] appended, or null when
     * there is nothing to add: [incoming] holds no certificate, its base64
     * does not decode, [held] is not a bundle at all, or the certificate is
     * already in it. Null means "write nothing", so a second fetch of the
     * same staged certificate changes nothing.
     */
    fun append(held: String, incoming: String): String? {
        val next = blocks(incoming).firstOrNull() ?: return null
        val fp = fingerprint(next) ?: return null
        val have = blocks(held)
        if (have.isEmpty()) return null
        if (have.any { fingerprint(it) == fp }) return null
        return (have + next).joinToString("\n") + "\n"
    }

    /** A TLS context that trusts the certificates in [pem] and nothing else. */
    fun sslContext(pem: String): SSLContext {
        val factory = CertificateFactory.getInstance("X.509")
        val store = KeyStore.getInstance(KeyStore.getDefaultType())
        store.load(null, null)
        blocks(pem).forEachIndexed { i, block ->
            store.setCertificateEntry(
                "pinned-$i",
                factory.generateCertificate(ByteArrayInputStream(block.toByteArray(Charsets.US_ASCII)))
            )
        }
        val tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        tmf.init(store)
        val context = SSLContext.getInstance("TLS")
        context.init(null, tmf.trustManagers, null)
        return context
    }
}
