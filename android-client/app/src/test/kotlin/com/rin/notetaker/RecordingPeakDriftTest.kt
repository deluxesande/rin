package com.rin.notetaker

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RecordingPeakDriftTest {
    @Test
    fun `silence and quiet input leave a fresh meter centered`() {
        val drift = RecordingPeakDrift()
        repeat(60) {
            assertEquals(0f, drift.update(0), 0f)
            assertEquals(0f, drift.update(200), 0f)
        }
    }

    @Test
    fun `a rising peak lifts and a falling peak dips before returning to center`() {
        val drift = RecordingPeakDrift()
        assertTrue(drift.update(12000) > .1f)
        repeat(80) { drift.update(12000) }
        assertEquals(0f, drift.update(12000), 0f)
        assertTrue(drift.update(0) < -.1f)
        repeat(30) { drift.update(0) }
        assertEquals(0f, drift.update(0), 0f)
    }

    @Test
    fun `a stronger onset moves more than a quieter one`() {
        val quiet = RecordingPeakDrift().update(1500)
        val loud = RecordingPeakDrift().update(12000)
        assertTrue(quiet > 0f)
        assertTrue(loud > quiet)
    }

    @Test
    fun `offset stays bounded even with out of range peaks`() {
        val drift = RecordingPeakDrift()
        for (peak in listOf(Int.MIN_VALUE, 0, 200, 1500, 12000, 32767, Int.MAX_VALUE, 0)) {
            repeat(30) { assertTrue(drift.update(peak) in -1f..1f) }
        }
    }
}
