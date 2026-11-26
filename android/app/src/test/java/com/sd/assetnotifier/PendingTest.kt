package com.sd.assetnotifier

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PendingTest {
    private fun row(id: Int, extra: String = ""): String =
        """{"asset_number": "A-$id", "serial_number": "SN$id", "id": $id,
           "asset_type": "Laptop", "asset_model": "X1", "direction": "Out Store",
           "timestamp": "2026-10-05T09:30:00.288905", "state": "pending", "decided_at": "",
           "reason": "", "origin": "", "notes": "", "storekeeper": "Storekeeper User"$extra}"""

    private fun rows(vararg ids: Int) =
        Transaction.parseList("""{"transactions": [${ids.joinToString(",") { row(it) }}]}""")!!

    // ---- A Reject needs a reason -----------------------------------------

    @Test
    fun rejectReasonIsRequired() {
        assertFalse(Answer.reasonGiven(""))
        assertFalse(Answer.reasonGiven("   \n\t"))
        assertTrue(Answer.reasonGiven("I never received it"))
    }

    // ---- What an answer does to the list ---------------------------------

    @Test
    fun alreadyAnsweredRemovesTheRowAndSaysSo() {
        val after = Answer.after(rows(1, 2), 1, "Confirmed.", ApiError(409, "not_pending"))
        assertEquals(listOf(2), after.rows.map { it.id })
        assertTrue(after.message.contains("already answered"))
    }

    @Test
    fun notFoundRemovesTheRowSilently() {
        val after = Answer.after(rows(1, 2), 2, "Confirmed.", ApiError(404, "not_found"))
        assertEquals(listOf(1), after.rows.map { it.id })
        assertEquals("", after.message)
    }

    @Test
    fun unreachableKeepsTheRow() {
        val after = Answer.after(rows(1, 2), 1, "Confirmed.", ApiError(0, ApiError.UNREACHABLE))
        assertEquals(listOf(1, 2), after.rows.map { it.id })
        assertTrue(after.message.contains("cannot be reached"))
        assertTrue(after.message.contains("still Pending"))
    }

    @Test
    fun acceptedRemovesTheRow() {
        val after = Answer.after(rows(1, 2), 1, "Rejected.", null)
        assertEquals(listOf(2), after.rows.map { it.id })
        assertEquals("Rejected.", after.message)
    }

    // ---- Reading the pending answer --------------------------------------

    @Test
    fun transactionWithAnUnknownFieldStillRenders() {
        val unknown = row(7, """, "a_field_from_a_later_server": {"nested": [1]}""")
        val list = Transaction.parseList("""{"transactions": [$unknown], "page_hint": 3}""")
        assertNotNull(list)
        val t = list!!.single()
        assertEquals(7, t.id)
        // Asset Number and Serial Number first (rules 3 and 4).
        assertEquals("Asset No. A-7\nSerial No. SN7", t.identifiers())
        val details = t.details()
        assertTrue(details.startsWith("Type: Laptop\nDirection: Out Store\nLogged: 05 Oct 2026  09:30"))
        assertTrue(details.contains("Storekeeper: Storekeeper User"))
        assertFalse(details.contains("a_field_from_a_later_server"))
    }

    @Test
    fun aMissingFieldIsEmptyAndARowWithoutAnIdIsSkipped() {
        val list = Transaction.parseList(
            """{"transactions": [{"id": 3}, {"asset_number": "no id"}, "not an object"]}"""
        )!!
        assertEquals(listOf(3), list.map { it.id })
        assertEquals("Asset No. -\nSerial No. -", list[0].identifiers())
        assertNull(Transaction.parseList("not json"))
        assertNull(Transaction.parseList("""{"rows": []}"""))
    }
}
