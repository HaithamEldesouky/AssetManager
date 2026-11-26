package com.sd.assetnotifier

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PollTest {
    private fun pending(vararg ids: Int): List<Transaction> =
        Transaction.parseList(
            """{"transactions": [${ids.joinToString(",") {
                """{"asset_number": "A-$it", "serial_number": "SN$it", "id": $it, "state": "pending"}"""
            }}]}"""
        )!!

    // ---- The seen-set -----------------------------------------------------

    @Test
    fun aNewTransactionIsRaisedOnceAcrossCycles() {
        var seen = emptySet<Int>()
        val first = Poll.check(seen, pending(1, 2))
        assertEquals(listOf(1, 2), first.fresh.map { it.id })
        seen = first.keep
        // The same two, still Pending, the next cycle and the one after.
        repeat(2) {
            val again = Poll.check(seen, pending(1, 2))
            assertTrue(again.fresh.isEmpty())
            seen = again.keep
        }
        // A third is logged: only it is raised.
        val third = Poll.check(seen, pending(1, 2, 3))
        assertEquals(listOf(3), third.fresh.map { it.id })
    }

    @Test
    fun anAnsweredTransactionLeavesTheSetAndRaisesNothing() {
        val after = Poll.check(setOf(1, 2), pending(2))
        assertTrue(after.fresh.isEmpty())
        assertEquals(setOf(2), after.keep)
    }

    @Test
    fun whatThePendingScreenShowedIsNotRaised() {
        // MainActivity adds the rows it drew to the set, so the first cycle
        // after sign-in does not repeat what the Engineer is looking at.
        val after = Poll.check(setOf(1, 2), pending(1, 2, 3))
        assertEquals(listOf(3), after.fresh.map { it.id })
    }

    // ---- The interval -----------------------------------------------------

    @Test
    fun theIntervalClampsTo30Through300() {
        assertEquals(30, Poll.clamp(0))
        assertEquals(30, Poll.clamp(29))
        assertEquals(30, Poll.clamp(30))
        assertEquals(60, Poll.clamp(Poll.DEFAULT_SECONDS))
        assertEquals(300, Poll.clamp(300))
        assertEquals(300, Poll.clamp(301))
        assertEquals(300, Poll.clamp(Int.MAX_VALUE))
        assertEquals(30, Poll.clamp(-5))
    }
}
