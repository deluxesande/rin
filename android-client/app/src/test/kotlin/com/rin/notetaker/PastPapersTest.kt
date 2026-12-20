package com.rin.notetaker

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId

class PastPapersTest {
    private fun topic(id: String, unit: String, score: Double, freq: Int, hints: Int = 0, questions: Int = 0, name: String = id) =
        Topic(id, name, unit, freq, score, hints, questions)

    private fun paper(status: String = "done") = PaperRow("p", 2024, "exam", status)

    @Test fun `topics rank across every course by score, then frequency, then name`() {
        val a = UnitRevision("CSC 2101", listOf(topic("t1", "CSC 2101", .7, 3), topic("t2", "CSC 2101", .9, 2)), List(5) { paper() })
        val b = UnitRevision("MAT 1100", listOf(topic("t3", "MAT 1100", .9, 4, name = "Zeta"), topic("t4", "MAT 1100", .9, 4, name = "Alpha")), List(4) { paper() })
        assertEquals(listOf("t4", "t3", "t2"), rankTopics(listOf(a, b), 3).map { it.topic.id })
        assertEquals(4, rankTopics(listOf(a, b), 3).first().papersInUnit)
    }

    @Test fun `overview previews both lists and a dedicated page uses the same course scope`() {
        val units = listOf(
            UnitRevision("A", List(3) { topic("a$it", "A", .5, 1) },
                List(3) { PaperRow("a$it", 2025 - it, "Paper $it", if (it == 0) "failed" else "done") }),
            UnitRevision("B", listOf(topic("b", "B", .9, 1)), listOf(PaperRow("b", 2026, "Newer", "done"))),
        )
        val preview = papersPageContent(units, PapersPage.Overview, "A")
        val topics = papersPageContent(units, PapersPage.Topics, "A")
        val papers = papersPageContent(units, PapersPage.PastPapers, "A")
        assertEquals(listOf("a0", "a1"), preview.topics.map { it.topic.id })
        assertEquals(listOf("a0", "a1"), preview.papers.map { it.paper.id })
        assertEquals(listOf("a0", "a1", "a2"), topics.topics.map { it.topic.id })
        assertEquals(listOf("a0", "a1", "a2"), papers.papers.map { it.paper.id })
        assertEquals("failed", papers.papers.first().paper.status)
        assertTrue(topics.papers.isEmpty() && papers.topics.isEmpty())
        assertEquals("b", papersPageContent(units, PapersPage.Overview, null).papers.first().paper.id)
    }

    @Test fun `paper count handles missing, singular and plural counts`() {
        assertEquals("Paper count unavailable", paperCount(null))
        assertEquals("0 papers", paperCount(emptyList()))
        assertEquals("1 paper", paperCount(listOf(paper())))
        assertEquals("2 papers", paperCount(listOf(paper(), paper("failed"))))
    }

    @Test fun `reason line uses only real counts`() {
        assertEquals("in 4 of 5 papers · 2 lecturer hints", revisionReason(RankedTopic(topic("t", "U", .8, 4, hints = 2), 5)))
        assertEquals("in 1 of 1 paper · 1 lecturer hint", revisionReason(RankedTopic(topic("t", "U", .8, 1, hints = 1), 1)))
        assertEquals("2 lecturer hints", revisionReason(RankedTopic(topic("t", "U", .8, 0, hints = 2), 3)))
        assertEquals("Likely to come up", revisionReason(RankedTopic(topic("t", "U", .8, 0), 3)))
        // A frequency above the paper count would be a wrong denominator, so it is not shown.
        assertEquals("Likely to come up", revisionReason(RankedTopic(topic("t", "U", .8, 6), 5)))
    }

    @Test fun `only processed papers are the denominator`() {
        val unit = UnitRevision("U", listOf(topic("t", "U", .8, 3)), listOf(paper("done"), paper("done"), paper("done"), paper("processing"), paper("failed")))
        val ranked = rankTopics(listOf(unit), 1).single()
        assertEquals(3, ranked.papersInUnit)
        assertEquals("in 3 of 3 papers", revisionReason(ranked))
    }

    @Test fun `home totals count papers and questions across courses`() {
        val data = HomeData(listOf(
            UnitRevision("A", listOf(topic("t1", "A", .5, 1, questions = 4), topic("t2", "A", .4, 1, questions = 3)), listOf(paper("done"), paper("processing"))),
            UnitRevision("B", listOf(topic("t3", "B", .6, 2, questions = 5)), listOf(paper("done"), paper("failed"), paper("queued"))),
        ), 0L, partial = false)
        assertEquals(2, data.papersDone)
        assertEquals(2, data.papersWorking)
        assertEquals(5, data.papersTotal)
        // Abandoned uploads are not work: they must not keep Home or the poll busy.
        val stuck = HomeData(listOf(UnitRevision("A", emptyList(), listOf(paper("uploading"), paper("done")))), 0L, partial = false)
        assertEquals(0, stuck.papersWorking)
        assertEquals(12, data.questions)
    }

    @Test fun `parsing tolerates null descriptions and missing numbers`() {
        val topics = parseTopics(JSONArray("""[{"id":"1","name":"Sorting","description":null,"frequency":3,"likely_score":0.72,"lecturer_hint_count":2,"question_count":9},{"id":"2","name":"","frequency":1}]"""), "CSC 2101")
        assertEquals(1, topics.size)
        assertEquals("CSC 2101", topics[0].unitId)
        assertEquals(0.72, topics[0].likelyScore, 1e-9)
        val detail = parseTopicDetail(JSONObject("""{"id":"1","unit_id":"CSC 2101","name":"Sorting","description":null,"questions":[{"id":"q","paper_id":"p","year":2024,"number":null,"marks":10,"question_type":"essay","content":"<b>Explain</b> quicksort"}]}"""))
        assertEquals("<b>Explain</b> quicksort", detail.questions[0].content) // kept verbatim; the UI draws it as plain text
        assertEquals("2024 · 10 marks", questionLabel(detail.questions[0]))
        assertEquals("2023 · Q2b · 5 marks", questionLabel(TopicQuestion("q", 2023, "2b", 5, "short", "x")))
    }

    @Test fun `paper questions reject a question from a different paper`() {
        val questions = JSONArray("""[{"id":"q1","paper_id":"p1","number":"2b","content":"Explain."}]""")
        assertEquals("2b", parseQuestions(questions, "p1").single().number)
        assertThrows(IllegalArgumentException::class.java) { parseQuestions(questions, "p2") }
    }

    @Test fun `week and month stats come from real recordings`() {
        val zone = ZoneId.of("UTC")
        val today = LocalDate.of(2026, 12, 16) // a Wednesday
        fun lecture(id: String, day: LocalDate) = Lecture(id, day.atStartOfDay(zone).toInstant().toEpochMilli() + 3_600_000)
        val lectures = listOf(lecture("mon", LocalDate.of(2026, 12, 14)), lecture("wed", today), lecture("last", LocalDate.of(2026, 12, 13)), lecture("nov", LocalDate.of(2026, 11, 30)))
        assertEquals(LocalDate.of(2026, 12, 14), weekStart(today))
        val durations = mapOf<String, Long?>("mon" to 600_000L, "wed" to 300_000L, "last" to 900_000L, "nov" to null)
        assertEquals(900_000L, recordingMsThisWeek(lectures, durations, zone, today))
        assertEquals(3, lecturesThisMonth(lectures, zone, today))
    }

    @Test fun `the strip covers four Monday-first weeks ending this week`() {
        val rows = stripDays(LocalDate.of(2026, 12, 16))
        assertEquals(4, rows.size)
        assertTrue(rows.all { it.size == 7 })
        assertEquals(LocalDate.of(2026, 11, 23), rows.first().first())
        assertEquals(LocalDate.of(2026, 12, 20), rows.last().last())
    }

    @Test fun `paper state maps the server status to plain words`() {
        assertEquals(PaperState.Ready, paperState("done"))
        assertEquals(PaperState.Reading, paperState("processing"))
        assertEquals(PaperState.Failed, paperState("failed"))
        assertEquals(PaperState.Waiting, paperState("queued"))
        // An upload that was never confirmed is unfinished, not work in progress.
        for (unfinished in listOf("uploading", "")) assertEquals(PaperState.Unfinished, paperState(unfinished))
        assertEquals(PaperState.Waiting, paperState("unexpected"))
        assertEquals("Couldn’t read", PaperState.Failed.label)
    }

    @Test fun `paper year follows the server's range`() {
        assertNull(paperYearProblem(2025, 2026))
        assertNull(paperYearProblem(1990, 2026))
        assertNull(paperYearProblem(2027, 2026)) // next year is allowed
        assertNotNull(paperYearProblem(1989, 2026))
        assertNotNull(paperYearProblem(2028, 2026))
        assertNotNull(paperYearProblem(null, 2026))
    }

    @Test fun `only real pdf names and signatures pass`() {
        assertTrue(isPdfName("exam.pdf")); assertTrue(isPdfName("EXAM.PDF"))
        assertFalse(isPdfName("exam.docx")); assertFalse(isPdfName(".pdfx")); assertFalse(isPdfName("")); assertFalse(isPdfName("a".repeat(252) + ".pdf"))
        assertFalse(isPdfName("bad\u0000.pdf"))
        assertTrue(hasPdfSignature("%PDF-1.7".toByteArray()))
        assertFalse(hasPdfSignature("PK\u0003\u0004zip".toByteArray()))
        assertFalse(hasPdfSignature("%PD".toByteArray()))
        assertEquals(20L * 1024 * 1024, MAX_PAPER_BYTES)
    }

    @Test fun `a new course needs a code and a name`() {
        assertNull(newCourseProblem("CSC 2101", "Data Structures"))
        assertNotNull(newCourseProblem("  ", "Data Structures"))
        assertNotNull(newCourseProblem("CSC 2101", " "))
        assertNotNull(newCourseProblem("x".repeat(101), "Name"))
    }

    @Test fun `papers group by year newest first and filter by course`() {
        val a = UnitRevision("CSC 2101", emptyList(), listOf(PaperRow("1", 2024, "A24", "done"), PaperRow("2", 2022, "A22", "done")))
        val b = UnitRevision("MAT 1100", emptyList(), listOf(PaperRow("3", 2024, "B24", "processing"), PaperRow("4", 2023, "B23", "failed")))
        val all = papersByYear(listOf(a, b), null)
        assertEquals(listOf(2024, 2023, 2022), all.map { it.first })
        assertEquals(listOf("CSC 2101", "MAT 1100"), all.first().second.map { it.unitId })
        assertEquals(listOf(2024, 2022), papersByYear(listOf(a, b), "CSC 2101").map { it.first })
        assertTrue(papersByYear(listOf(a, b), "PHY 1200").isEmpty())
    }

    @Test fun `topics filter by course and keep the global ranking`() {
        val a = UnitRevision("A", listOf(topic("t1", "A", .5, 1), topic("t2", "A", .9, 1)), listOf(paper()))
        val b = UnitRevision("B", listOf(topic("t3", "B", .7, 1)), listOf(paper()))
        assertEquals(listOf("t2", "t3", "t1"), topicsFor(listOf(a, b), null).map { it.topic.id })
        assertEquals(listOf("t2", "t1"), topicsFor(listOf(a, b), "A").map { it.topic.id })
    }

    @Test fun `every paper failure names what happened and the next step`() {
        for (problem in PaperProblem.values()) {
            val copy = paperFailureCopy(problem)
            assertTrue(copy.heading.isNotBlank() && copy.detail.isNotBlank())
            assertTrue(copy.icon == "cloudError" || copy.icon == "documentError")
        }
        assertEquals("cloudError", paperFailureCopy(PaperProblem.Upload).icon)
        assertTrue(paperFailureCopy(PaperProblem.Upload).detail.contains("unchanged"))
        assertTrue(paperFailureCopy(PaperProblem.TooLarge).detail.contains("20 MB"))
    }

    @Test fun `retry is shown only for a recoverable paper the server allows`() {
        val rows = parsePapers(JSONArray("""[
            {"id":"failed","status":"failed","can_retry":true},
            {"id":"unfinished","status":"uploading","can_retry":true},
            {"id":"foreign","status":"failed","can_retry":false},
            {"id":"legacy","status":"uploading"},
            {"id":"ready","status":"done","can_retry":true}
        ]"""))
        assertEquals(listOf("failed", "unfinished"), rows.filter(::offersPaperRetry).map { it.id })
    }

    @Test fun `polling is slow and bounded`() {
        assertTrue(PAPER_POLL_MS >= 15_000L)
        assertEquals(10 * 60_000L, PAPER_POLL_LIMIT_MS)
    }
}
