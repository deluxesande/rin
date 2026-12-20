package com.rin.notetaker

import org.junit.Assert.*
import org.junit.Test

class LectureStatusTest {
    @Test fun `processing distinguishes transcription from notes`() {
        assertEquals("Listening back to every word", lectureStatusCopy(LectureWork.Processing, false, false).heading)
        assertEquals("Pulling it together", lectureStatusCopy(LectureWork.Processing, true, false).heading)
    }

    @Test fun `upload failure explains the local copy and recovery`() {
        val retry = lectureStatusCopy(LectureWork.UploadFailed, false, true)
        assertTrue(retry.detail.contains("saved on this phone"))
        assertTrue(retry.detail.contains("connection"))
        assertTrue(lectureStatusCopy(LectureWork.UploadFailed, false, false).detail.contains("account and available courses"))
    }

    @Test fun `notes failure only promises an available transcript`() {
        assertTrue(lectureStatusCopy(LectureWork.NotesFailed, true, true).detail.contains("transcript is available"))
        assertFalse(lectureStatusCopy(LectureWork.NotesFailed, false, true).detail.contains("transcript"))
        assertTrue(lectureStatusCopy(LectureWork.NotesFailed, true, false).detail.contains("Sign in"))
    }

    @Test fun `terminal failure explains preservation and an actual next step`() {
        val copy = lectureStatusCopy(LectureWork.TranscriptFailed, false, false)
        assertTrue(copy.detail.contains("safe on this phone"))
        assertTrue(copy.detail.contains("can’t retry"))
        assertTrue(copy.detail.contains("make a new recording"))
        assertFalse(copy.detail.contains("share"))
    }
}
