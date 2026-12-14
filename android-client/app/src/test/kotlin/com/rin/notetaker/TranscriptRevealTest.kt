package com.rin.notetaker

import org.junit.Assert.*
import org.junit.Test

class TranscriptRevealTest {
    private fun chars(items: List<String>) = items.joinToString("").filterNot(Char::isWhitespace)
    private fun words(items: List<String>) = items.joinToString(" ").split(Regex("\\s+"))

    @Test fun `keeps every real word in order`() {
        val text = "ATP stores energy. Cells spend it quickly!\n\nNew paragraph here? Yes."
        assertEquals(text.split(Regex("\\s+")), words(transcriptItems(text)))
        assertEquals(2, transcriptItems(text).size)
    }

    @Test fun `long transcripts stay within the entrance budget`() {
        val text = (1..80).joinToString(" ") { "Sentence number $it is spoken here today." }
        val items = transcriptItems(text)
        assertTrue(items.size <= 6)
        assertEquals(text.split(" "), words(items))
    }

    @Test fun `text without sentence ends is one block`() {
        assertEquals(listOf("no punctuation at all"), transcriptItems("no punctuation at all"))
    }

    @Test fun `keeps ellipses and stray punctuation`() {
        for (text in listOf("Done. ... Next.", "... and then", "Wait... what? ... Yes!\n\n— okay", "He said \"stop.\" Then left.")) {
            assertEquals(text, text.filterNot(Char::isWhitespace), chars(transcriptItems(text)))
        }
    }

    @Test fun `blank text has nothing to reveal`() {
        assertTrue(transcriptItems("  \n ").isEmpty())
    }
}
