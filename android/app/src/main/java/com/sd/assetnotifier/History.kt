package com.sd.assetnotifier

import org.json.JSONObject

/**
 * One page of `GET /mobile/v1/history`: the Engineer's own Transactions of the
 * last 90 days, newest first, 50 to a page. Read tolerantly (ADR-0023), a
 * missing count reading as what the page itself holds.
 */
data class HistoryPage(
    val rows: List<Transaction>,
    val page: Int,
    val total: Int,
    val hasMore: Boolean,
) {
    companion object {
        /** Null when the body is not a history answer at all. */
        fun parse(body: String): HistoryPage? {
            val rows = Transaction.parseList(body) ?: return null
            val o = JSONObject(body)
            return HistoryPage(
                rows = rows,
                page = o.optInt("page", 1),
                total = o.optInt("total", rows.size),
                hasMore = o.optBoolean("has_more", false),
            )
        }
    }
}

object History {
    /** The filter's choices: the wire value `state=` takes, and its caption. "" is every state. */
    val FILTERS = listOf(
        "" to "All",
        "pending" to "Pending",
        "confirmed" to "Confirmed",
        "rejected" to "Rejected",
        "cancelled" to "Cancelled",
    )

    /**
     * "Load more" puts the next page under what is shown. A Transaction
     * logged since the first page was read pushes a row already shown onto
     * the next one; it is skipped by id rather than shown twice.
     */
    fun append(shown: List<Transaction>, next: List<Transaction>): List<Transaction> {
        val ids = shown.mapTo(HashSet()) { it.id }
        return shown + next.filter { it.id !in ids }
    }

    /** What sits above the list: how many of the filter's rows are shown. */
    fun count(shown: Int, total: Int): String = when {
        total == 0 -> "No Transactions in the last 90 days."
        else -> "Showing $shown of $total, the last 90 days."
    }
}
