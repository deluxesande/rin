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
        assertEquals("Checking in on it", lectureStatusCopy(LectureWork.Processing, false, false, known = false).heading)
    }

    @Test fun `failures have no step`() {
        for (work in listOf(LectureWork.UploadFailed, LectureWork.NotesFailed, LectureWork.TranscriptFailed)) {
            assertNull(processingStep(work, known = true, transcriptComplete = true))
        }
    }

    @Test fun `the line follows the real stage in plain words`() {
        assertEquals("Getting it safely over", processingLine(0, false))
        assertEquals("Listening back to every word", processingLine(1, false))
        assertEquals("Pulling it together", processingLine(2, false))
        assertEquals("Checking in on it", processingLine(null, false))
        for (step in listOf(0, 1, 2, null)) for (stalled in listOf(false, true)) {
            val line = processingLine(step, stalled)
            assertTrue("one short line: $line", line.length <= 40)
            assertFalse(line.contains("Step", ignoreCase = true))
        }
    }

    @Test fun `the spoken announcement names the stage while the visible line does not`() {
        assertEquals("Uploading. Getting it safely over", processingAnnouncement(0, false))
        assertEquals("Transcribing. Still going, this one’s long", processingAnnouncement(1, true))
        assertEquals("Writing notes. Pulling it together", processingAnnouncement(2, false))
        assertEquals("Checking. Checking in on it", processingAnnouncement(null, false))
    }

    @Test fun `a stalled known stage reassures instead of implying progress`() {
        for (step in 0..2) {
            assertNotEquals(processingLine(step, false), processingLine(step, true))
            assertNotNull(stallAfterMs(step))
        }
        assertNull("no stall copy without a known stage", stallAfterMs(null))
        assertTrue(stallAfterMs(0)!! < stallAfterMs(2)!! && stallAfterMs(2)!! < stallAfterMs(1)!!)
        assertEquals("Still going, this one’s long", processingLine(1, true))
    }

    @Test fun `upload progress stays short of full until the server accepts`() {
        assertEquals(.96f, displayedUploadFraction(1f), 0f)
        assertEquals(.4f, displayedUploadFraction(.4f), 0f)
        assertEquals(0f, displayedUploadFraction(-1f), 0f)
    }

    @Test fun `orb motion follows the stage and uses only real signals`() {
        val upload = orbMotion(0, null)
        val transcribing = orbMotion(1, .9f) // transcription reports no progress, so upload bytes must not matter here
        val notes = orbMotion(2, null)
        assertTrue(transcribing.energy > upload.energy && transcribing.energy > notes.energy)
        assertTrue(transcribing.tempo > upload.tempo && transcribing.tempo > notes.tempo)
        assertTrue(upload.warmth < transcribing.warmth && transcribing.warmth < notes.warmth)
        assertEquals(1f, notes.warmth, 0f)
        assertEquals(orbMotion(1, null).energy, transcribing.energy, 0f)
    }

    @Test fun `upload bytes nudge energy but stay calmer than transcribing`() {
        val none = orbMotion(0, null)
        val half = orbMotion(0, .5f)
        val all = orbMotion(0, 5f)
        assertTrue(half.energy > none.energy && all.energy >= half.energy)
        assertTrue(all.energy < orbMotion(1, null).energy)
        assertTrue(all.warmth < orbMotion(1, null).warmth)
    }

    @Test fun `unknown state is calm and grey`() {
        val unknown = orbMotion(null, .8f)
        assertEquals(0f, unknown.warmth, 0f)
        assertFalse("an unknown stage must not move", unknown.alive)
        assertTrue(orbMotion(0, null).alive && orbMotion(1, null).alive && orbMotion(2, null).alive)
        assertTrue(unknown.energy <= orbMotion(0, null).energy)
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
