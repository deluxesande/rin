package com.rin.notetaker

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PaperSourceTest {
    @Test fun `preview navigation stays within the server count and absolute cap`() {
        assertTrue(validPaperSourcePage(1, 1))
        assertTrue(validPaperSourcePage(100, 100))
        assertFalse(validPaperSourcePage(0, 8))
        assertFalse(validPaperSourcePage(9, 8))
        assertFalse(validPaperSourcePage(1, 101))
    }

    @Test fun `preview stream rejects a PDF response and an oversized image`() {
        val pngHeader = byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10, 1)
        assertArrayEquals(pngHeader, readPaperSourceImage(pngHeader.inputStream()))
        assertThrows(IllegalArgumentException::class.java) { readPaperSourceImage("%PDF-1.7".byteInputStream()) }
        val tooLarge = pngHeader.copyOf(MAX_PAPER_SOURCE_BYTES + 1)
        assertThrows(IllegalArgumentException::class.java) { readPaperSourceImage(tooLarge.inputStream()) }
    }
}
