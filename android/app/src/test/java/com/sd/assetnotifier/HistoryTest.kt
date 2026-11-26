package com.sd.assetnotifier

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HistoryTest {
    private fun row(id: Int, state: String = "confirmed", origin: String = "", reason: String = ""): String =
        """{"asset_number": "A-$id", "serial_number": "SN$id", "id": $id,
           "asset_type": "Laptop", "asset_model": "X1", "direction": "Out Store",
           "timestamp": "2026-10-05T09:30:00", "state": "$state", "decided_at": "",
           "reason": "$reason", "origin": "$origin", "notes": "", "storekeeper": "Storekeeper User"}"""

    private fun page(ids: List<Int>, page: Int, total: Int, hasMore: Boolean) =
        HistoryPage.parse(
            """{"transactions": [${ids.joinToString(",") { row(it) }}],
               "page": $page, "per_page": 50, "total": $total, "has_more": $hasMore}"""
        )!!

    private fun one(state: String, origin: String = "", reason: String = "") =
        Transaction.parseList("""{"transactions": [${row(1, state, origin, reason)}]}""")!!.single()

    // ---- Paging ----------------------------------------------------------

    @Test
    fun loadMoreAppendsTheNextPageUnderTheFirst() {
        val first = page((120 downTo 71).toList(), 1, 120, true)
        assertEquals(50, first.rows.size)
        assertTrue(first.hasMore)
        assertEquals(120, first.total)
        // Two Transactions were logged since page 1 was read, so 72 and 71
        // come round again at the top of page 2.
        val second = page((72 downTo 23).toList(), 2, 122, true)
        val shown = History.append(first.rows, second.rows)
        assertEquals((120 downTo 23).toList(), shown.map { it.id })
        assertEquals(shown.size, shown.map { it.id }.toSet().size)
        val last = page((22 downTo 1).toList(), 3, 122, false)
        assertFalse(last.hasMore)
        assertEquals((120 downTo 1).toList(), History.append(shown, last.rows).map { it.id })
    }

    @Test
    fun aHistoryPageMissingItsCountsReadsAsWhatItHolds() {
        val p = HistoryPage.parse("""{"transactions": [${row(4)}, ${row(3)}]}""")!!
        assertEquals(listOf(4, 3), p.rows.map { it.id })
        assertEquals(Triple(1, 2, false), Triple(p.page, p.total, p.hasMore))
        assertNull(HistoryPage.parse("not json"))
        assertNull(HistoryPage.parse("""{"page": 1}"""))
    }

    // ---- The state and its Origin ----------------------------------------

    @Test
    fun anUnknownStateRendersRaw() {
        val t = one("on_hold", origin = "mobile", reason = "waiting on IT")
        assertEquals("on_hold", t.stateWords())
        val details = t.historyDetails()
        assertTrue(details.contains("State: on_hold"))
        // Asset Number and Serial Number still lead (rules 3 and 4).
        assertEquals("Asset No. A-1\nSerial No. SN1", t.identifiers())
        // A reason is shown only for the two states that carry one.
        assertFalse(details.contains("waiting on IT"))
    }

    @Test
    fun aDecidedStateCarriesItsOriginAsTheDesktopWordsIt() {
        assertEquals("Confirmed (mobile)", one("confirmed", "mobile").stateWords())
        assertEquals("Rejected (auto)", one("rejected", "auto").stateWords())
        assertEquals("Confirmed", one("confirmed", "desktop").stateWords())
        assertEquals("Confirmed", one("confirmed").stateWords())
        assertEquals("Pending", one("pending").stateWords())
        // Origin is where a Confirm or Reject was given, not where a cancel was.
        assertEquals("Cancelled", one("cancelled", "mobile").stateWords())
    }

    @Test
    fun aRejectedOrCancelledRowShowsItsReason() {
        val rejected = one("rejected", "mobile", "wrong laptop").historyDetails()
        assertTrue(rejected.endsWith("State: Rejected (mobile)\nReason: wrong laptop"))
        val cancelled = one("cancelled", reason = "never left the store").historyDetails()
        assertTrue(cancelled.endsWith("State: Cancelled\nReason: never left the store"))
        assertTrue(one("confirmed", "desktop").historyDetails().endsWith("State: Confirmed"))
        val details = one("confirmed").historyDetails()
        assertTrue(details.startsWith("Type: Laptop\nDirection: Out Store\nLogged: 05 Oct 2026  09:30"))
    }
}
