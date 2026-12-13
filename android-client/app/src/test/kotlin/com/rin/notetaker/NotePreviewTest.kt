package com.rin.notetaker

import org.junit.Assert.assertEquals
import org.junit.Test

class NotePreviewTest {
    @Test
    fun `previews keep the text and drop formatting and link destinations`() {
        val markdown = """
            ## Cellular energy

            **ATP** powers *active transport*. <u>Remember ATP</u>.

            - [Course reading](https://example.org)
            - ~~Old detail~~ and `inline code`

            > Energy is transferred.

            | Molecule | Role |
            | --- | --- |
            | ATP | Transfer |

            ```text
            ATP → ADP
            ```
        """.trimIndent()

        assertEquals(
            "Cellular energy ATP powers active transport. Remember ATP. Course reading Old detail and inline code " +
                "Energy is transferred. Molecule Role ATP Transfer ATP → ADP",
            notePreviewText(markdown),
        )
    }

    @Test
    fun `literal punctuation and image descriptions are preserved`() {
        assertEquals("C# and x * y diagram", notePreviewText("C# and x \\* y ![diagram](https://example.org/image.png)"))
        assertEquals("", notePreviewText("\n---\n"))
    }
}
