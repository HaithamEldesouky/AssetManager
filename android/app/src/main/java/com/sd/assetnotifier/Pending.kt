package com.sd.assetnotifier

import org.json.JSONObject
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * One row of `GET /mobile/v1/pending` or `GET /mobile/v1/history`, as much of
 * it as the two screens show. Read tolerantly (ADR-0023): a field this build
 * does not know is not looked at, and one that is missing reads as empty.
 *
 * Asset Number and Serial Number are the only identifiers and come first
 * (rules 3 and 4); there is no Asset Name to show.
 */
data class Transaction(
    val assetNumber: String,
    val serialNumber: String,
    val id: Int,
    val assetType: String,
    val direction: String,
    val timestamp: String,
    val storekeeper: String,
    val notes: String,
    val state: String,
    val reason: String,
    val origin: String,
) {
    fun identifiers(): String =
        "Asset No. ${assetNumber.ifEmpty { "-" }}\nSerial No. ${serialNumber.ifEmpty { "-" }}"

    /** Type, Direction, time, Storekeeper, then the notes if there are any. */
    fun details(): String {
        val lines = mutableListOf(
            "Type: ${assetType.ifEmpty { "-" }}",
            "Direction: ${direction.ifEmpty { "-" }}",
            "Logged: ${logged().ifEmpty { "-" }}",
            "Storekeeper: ${storekeeper.ifEmpty { "-" }}",
        )
        if (notes.isNotEmpty()) lines.add("Notes: $notes")
        return lines.joinToString("\n")
    }

    /** Type, Direction, time, the state with its Origin, and the reason a Rejected or Cancelled row carries. */
    fun historyDetails(): String {
        val lines = mutableListOf(
            "Type: ${assetType.ifEmpty { "-" }}",
            "Direction: ${direction.ifEmpty { "-" }}",
            "Logged: ${logged().ifEmpty { "-" }}",
            "State: ${stateWords().ifEmpty { "-" }}",
        )
        if (state in REASONED && reason.isNotEmpty()) lines.add("Reason: $reason")
        return lines.joinToString("\n")
    }

    /**
     * `Confirmed (mobile)`, as the desktop words it (common.origin_suffix):
     * Origin is where a Confirm or Reject was given, so only those two carry
     * it. A state this build does not know is shown raw (ADR-0023).
     */
    fun stateWords(): String {
        val word = STATE_WORDS[state] ?: return state
        return if (state in DECIDED && origin in SHOWN_ORIGINS) "$word ($origin)" else word
    }

    /**
     * The timestamp as the desktop Notifier shows it, `05 Oct 2026  17:27`.
     * One that does not parse is shown as sent rather than hidden.
     */
    fun logged(): String = try {
        LocalDateTime.parse(timestamp.replace(' ', 'T')).format(SHOWN)
    } catch (e: Exception) {
        timestamp
    }

    companion object {
        private val SHOWN = DateTimeFormatter.ofPattern("dd MMM yyyy  HH:mm", Locale.US)
        private val STATE_WORDS = mapOf(
            "pending" to "Pending",
            "confirmed" to "Confirmed",
            "rejected" to "Rejected",
            "cancelled" to "Cancelled",
        )
        private val DECIDED = setOf("confirmed", "rejected")
        private val REASONED = setOf("rejected", "cancelled")
        // A desktop answer is the ordinary one and goes unmarked, as on the desktop.
        private val SHOWN_ORIGINS = setOf("mobile", "auto")

        /**
         * Null when the body is not a pending answer at all. A row without an
         * id is skipped rather than shown: it could be neither Confirmed nor
         * Rejected.
         */
        fun parseList(body: String): List<Transaction>? {
            val list = try {
                JSONObject(body).optJSONArray("transactions")
            } catch (e: Exception) {
                return null
            } ?: return null
            return (0 until list.length()).mapNotNull { i ->
                list.optJSONObject(i)?.let { parse(it) }
            }
        }

        private fun parse(o: JSONObject): Transaction? {
            val id = o.optInt("id", 0)
            if (id <= 0) return null
            return Transaction(
                assetNumber = o.optString("asset_number", ""),
                serialNumber = o.optString("serial_number", ""),
                id = id,
                assetType = o.optString("asset_type", ""),
                direction = o.optString("direction", ""),
                timestamp = o.optString("timestamp", ""),
                storekeeper = o.optString("storekeeper", ""),
                notes = o.optString("notes", ""),
                state = o.optString("state", ""),
                reason = o.optString("reason", ""),
                origin = o.optString("origin", ""),
            )
        }
    }
}

/** The Pending list after a Confirm or a Reject came back, and what to say. */
data class Answered(val rows: List<Transaction>, val message: String)

object Answer {
    /** A Reject carries a reason (CONTEXT.md **Rejected**); its button waits for one. */
    fun reasonGiven(reason: String): Boolean = reason.isNotBlank()

    /**
     * [error] null is the answer accepted, and [done] is what to say. A 401
     * that ends the Mobile Session is the caller's to handle before this.
     *
     * The phone is online only and has no offline hold, unlike the desktop
     * Notifier: a request that never reached the server keeps its row Pending
     * and says so, and the Engineer answers it again once the server answers.
     */
    fun after(rows: List<Transaction>, id: Int, done: String, error: ApiError?): Answered {
        val without = rows.filter { it.id != id }
        return when {
            error == null -> Answered(without, done)
            // Answered already - from the desktop, or by an auto-confirm.
            error.status == 409 && error.code == "not_pending" ->
                Answered(without, "That Transaction was already answered.")
            // Gone, or no longer this Engineer's: nothing to tell them about it.
            error.status == 404 -> Answered(without, "")
            error.code == ApiError.UNREACHABLE ->
                Answered(rows, error.words() + " The Transaction is still Pending.")
            else -> Answered(rows, error.words())
        }
    }
}
