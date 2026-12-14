package com.rin.notetaker

import org.junit.Assert.*
import org.junit.Test

class ProcessingStepTest {
    @Test fun `step follows what is really happening`() {
        assertEquals(0, processingStep(LectureWork.Uploading, false))
        assertEquals(1, processingStep(LectureWork.Processing, false))
        assertEquals(2, processingStep(LectureWork.Processing, true))
    }

    @Test fun `failures have no step`() {
        for (work in listOf(LectureWork.UploadFailed, LectureWork.NotesFailed, LectureWork.TranscriptFailed)) {
            assertNull(processingStep(work, true))
        }
    }

    @Test fun `announcement names the step and the total`() {
        assertEquals("Step 2 of 3, Transcribing", stepAnnouncement(1))
        assertEquals("Step 3 of 3, Writing notes", stepAnnouncement(2))
    }

    @Test fun `upload meter reports each whole percent once and never past 100`() {
        val seen = mutableListOf<Float>()
        val meter = UploadMeter(1000) { seen += it }
        repeat(30) { meter.add(40) } // 1200 bytes offered for 1000 total
        assertEquals(seen.sorted(), seen)
        assertEquals(seen.distinct(), seen)
        assertEquals(1f, seen.last(), 0f)
        assertEquals(1f, seen.max(), 0f)
    }

    @Test fun `upload meter stays quiet for an empty file`() {
        val seen = mutableListOf<Float>()
        UploadMeter(0) { seen += it }.add(10)
        assertTrue(seen.isEmpty())
    }
}
