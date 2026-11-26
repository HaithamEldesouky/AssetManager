package com.sd.assetnotifier

/** What one poll found: the Transactions to raise, and the seen-set to keep. */
data class Checked(val fresh: List<Transaction>, val keep: Set<Int>)

/**
 * The decisions of the background poll, with no Android in them so the unit
 * tests run them on the JVM. [PollService] performs what they answer.
 */
object Poll {
    const val DEFAULT_SECONDS = 60
    const val MIN_SECONDS = 30
    const val MAX_SECONDS = 300

    /** The interval as the setting allows it, whatever was typed or stored. */
    fun clamp(seconds: Int): Int = seconds.coerceIn(MIN_SECONDS, MAX_SECONDS)

    /**
     * The Pending Transactions this install has not seen, and the ids to
     * remember: every one Pending now. Ids that left Pending are dropped, so
     * the set stays as small as the list - a Transaction never comes back to
     * Pending, and ids are never reused.
     */
    fun check(seen: Set<Int>, pending: List<Transaction>): Checked =
        Checked(pending.filter { it.id !in seen }, pending.map { it.id }.toSet())
}
