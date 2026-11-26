package com.sd.assetnotifier

import android.content.Context
import java.io.File

/**
 * What the phone keeps between runs, all of it in the app's private storage:
 * the server address, the Mobile Session's token, the trust bundle, and what
 * the background poll needs - its interval and the Transactions it has seen.
 *
 * The Own Password is never kept (ADR-0024): a lost phone hands over a token
 * the Admin can revoke, not a password the Engineer may use elsewhere.
 * `allowBackup` is off in the manifest, so none of this leaves the phone in a
 * backup either.
 */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("mobile_session", Context.MODE_PRIVATE)
    private val bundleFile = File(context.filesDir, "trust_bundle.pem")

    /** The address of the last successful sign-in, or the default before one. */
    var server: String
        get() = prefs.getString("server", null) ?: ServerAddress.DEFAULT
        set(v) = prefs.edit().putString("server", v).apply()

    var token: String
        get() = prefs.getString("token", null) ?: ""
        set(v) = prefs.edit().putString("token", v).apply()

    var name: String
        get() = prefs.getString("name", null) ?: ""
        set(v) = prefs.edit().putString("name", v).apply()

    var mustChangePassword: Boolean
        get() = prefs.getBoolean("must_change_password", false)
        set(v) = prefs.edit().putBoolean("must_change_password", v).apply()

    /** The fingerprint the last verified connection presented, for `X-Cert-Fingerprint`. */
    var lastFingerprint: String
        get() = prefs.getString("last_fingerprint", null) ?: ""
        set(v) = prefs.edit().putString("last_fingerprint", v).apply()

    /** The origin the bundle was pinned for. Another address pairs again. */
    var pinnedFor: String
        get() = prefs.getString("pinned_for", null) ?: ""
        set(v) = prefs.edit().putString("pinned_for", v).apply()

    var bundle: String
        get() = if (bundleFile.exists()) bundleFile.readText(Charsets.US_ASCII) else ""
        set(v) {
            // Written beside and moved over, rename being atomic on Android:
            // a truncated bundle is a phone that trusts nothing and cannot
            // reach the server to be told.
            val tmp = File(bundleFile.path + ".new")
            tmp.writeText(v, Charsets.US_ASCII)
            tmp.renameTo(bundleFile)
        }

    /** Seconds between two polls, a setting on the phone, always 30 to 300. */
    var pollSeconds: Int
        get() = Poll.clamp(prefs.getInt("poll_seconds", Poll.DEFAULT_SECONDS))
        set(v) = prefs.edit().putInt("poll_seconds", Poll.clamp(v)).apply()

    /** The Pending Transactions this install has already told the Engineer about. */
    var seen: Set<Int>
        get() = prefs.getStringSet("seen", null)?.mapNotNull { it.toIntOrNull() }?.toSet() ?: emptySet()
        set(v) = prefs.edit().putStringSet("seen", v.map { it.toString() }.toSet()).apply()

    /** The two permissions are asked for once; refused, the app works without them. */
    var askedPermissions: Boolean
        get() = prefs.getBoolean("asked_permissions", false)
        set(v) = prefs.edit().putBoolean("asked_permissions", v).apply()

    fun api(origin: String = server) =
        MobileApi(origin, bundle, lastFingerprint) { lastFingerprint = it }

    /**
     * Append the staged certificate to the bundle, if there is one and it is
     * not already there (ADR-0020). Called after a request has succeeded, over
     * the connection that request verified. A failure here changes nothing:
     * the next successful request asks again.
     */
    fun refreshTrust(api: MobileApi) {
        try {
            val next = api.fetchNextCert() ?: return
            TrustBundle.append(bundle, next)?.let { bundle = it }
        } catch (e: ApiError) {
            return
        }
    }

    fun forgetSession() {
        prefs.edit().remove("token").remove("must_change_password").apply()
    }

    fun forgetBundle() {
        bundleFile.delete()
        prefs.edit().remove("pinned_for").remove("last_fingerprint").apply()
    }
}
