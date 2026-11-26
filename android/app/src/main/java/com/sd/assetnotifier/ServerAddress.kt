package com.sd.assetnotifier

import java.net.URI

/**
 * The Asset Server address the Engineer typed, made into an origin or refused.
 *
 * A Mobile Session's sign-in carries the Engineer's Own Password, so the phone
 * refuses an `http://` address before anything is sent (ADR-0024, rule 1); the
 * server refuses it too, but by then the password has crossed the network in
 * the clear. An address typed without a scheme is taken as `https://`, which
 * is the only scheme there is.
 */
object ServerAddress {
    const val DEFAULT = "https://asset-server:8081"

    sealed class Result {
        data class Ok(val origin: String) : Result()
        data class Refused(val message: String) : Result()
    }

    fun parse(typed: String): Result {
        var text = typed.trim().trimEnd('/')
        if (text.isEmpty()) {
            return Result.Refused("Enter the server address.")
        }
        if (text.startsWith("http://", ignoreCase = true)) {
            return Result.Refused(
                "The server address must start with https://. " +
                    "This app never sends a password over http://."
            )
        }
        if (!text.contains("://")) {
            text = "https://$text"
        }
        val uri = try {
            URI(text)
        } catch (e: Exception) {
            return Result.Refused("That is not a server address.")
        }
        if (!"https".equals(uri.scheme, ignoreCase = true) || uri.host.isNullOrEmpty()) {
            return Result.Refused("That is not a server address.")
        }
        // The origin alone: a path typed after the host would be a second
        // server address nobody meant, and every route here is absolute.
        val port = if (uri.port == -1) "" else ":${uri.port}"
        return Result.Ok("https://${uri.host}$port")
    }
}
