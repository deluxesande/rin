package com.rin.notetaker

import org.junit.Assert.*
import org.junit.Test

class ProcessingStepTest {
    @Test fun `step follows what is really happening`() {
        assertEquals(0, processingStep(LectureWork.Uploading, known = false, transcriptComplete = false))
        assertEquals(1, processingStep(LectureWork.Processing, known = true, transcriptComplete = false))
        assertEquals(2, processingStep(LectureWork.Processing, known = true, transcriptComplete = true))
    }

    @Test fun `no step is lit until the server state is known`() {
        assertNull(processingStep(LectureWork.Processing, known = false, transcriptComplete = false))
        assertEquals("Checking your recording", lectureStatusCopy(LectureWork.Processing, false, false, known = false).heading)
    }

    @Test fun `failures have no step`() {
        for (work in listOf(LectureWork.UploadFailed, LectureWork.NotesFailed, LectureWork.TranscriptFailed)) {
            assertNull(processingStep(work, known = true, transcriptComplete = true))
        }
    }

    @Test fun `announcement names the step and the total`() {
        assertEquals("Step 2 of 3", stepPosition(1))
        assertEquals("Step 3 of 3", stepPosition(2))
    }

    @Test fun `orb level stays short of full until the server accepts`() {
        assertEquals(.96f, displayedUploadFraction(1f), 0f)
        assertEquals(.4f, displayedUploadFraction(.4f), 0f)
        assertEquals(0f, displayedUploadFraction(-1f), 0f)
    }

    @Test fun `orb level uses only real signals`() {
        assertEquals(0f, orbLevel(0, null), 0f)
        assertEquals(.3f / 3f, orbLevel(0, .3f), 1e-6f)
        assertEquals(1f / 3f, orbLevel(1, .9f), 0f) // transcription reports no progress, so it only holds its level
        assertEquals(2f / 3f, orbLevel(2, null), 0f)
        assertEquals(0f, orbLevel(null, .5f), 0f)
        assertTrue(orbLevel(0, 5f) <= 1f / 3f)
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
