package com.rin.notetaker

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class ActivityHistoryTest {
    @Test
    fun `twelve weeks are aligned to Monday across a year boundary`() {
        assertEquals(LocalDate.of(2025, 10, 20), activityStart(LocalDate.of(2026, 1, 8)))
    }

    @Test
    fun `calendar ranges stop at today or the end of a previous year`() {
        val today = LocalDate.of(2026, 1, 8)
        val current = activityRange(today, 2026)
        assertEquals(LocalDate.of(2026, 1, 1), current.firstDay)
        assertEquals(LocalDate.of(2025, 12, 29), current.gridStart)
        assertEquals(today, current.lastDay)
        assertEquals(2, current.weeks)
        val previous = activityRange(today, 2024)
        assertEquals(LocalDate.of(2024, 12, 31), previous.lastDay)
        assertEquals(53, previous.weeks)
        assertEquals(12, activityRange(today, null).weeks)
    }

    @Test
    fun `year graph covers January through December without splitting the weeks`() {
        val year = activityYearRange(2024)
        assertEquals(LocalDate.of(2024, 1, 1), year.firstDay)
        assertEquals(LocalDate.of(2024, 12, 31), year.lastDay)
        assertEquals(53, year.weeks)
        assertEquals(54, activityYearRange(2012).weeks)
    }

    @Test
    fun `recordings belong to the local calendar day`() {
        val lecture = Lecture("sample", Instant.parse("2026-01-01T00:10:00Z").toEpochMilli())
        assertEquals(LocalDate.of(2025, 12, 31), lecture.recordedOn(ZoneId.of("America/Los_Angeles")))
        assertEquals(LocalDate.of(2026, 1, 1), lecture.recordedOn(ZoneId.of("Africa/Nairobi")))
    }

    @Test
    fun `duration levels and labels use real milliseconds`() {
        assertEquals(listOf(0, 1, 1, 2, 3, 4), listOf(0L, 1, 299_999, 300_000, 900_000, 1_800_000).map(::activityLevel))
        assertEquals("<1m", activityDuration(59_999))
        assertEquals("1h 1m", activityDuration(3_660_000))
    }

    @Test
    fun `word count handles transcript punctuation and Unicode`() {
        assertEquals(5, transcriptWordCount("It’s 2026. Café—style, ATP; energía!"))
        assertEquals(0, transcriptWordCount(" … "))
    }
}
