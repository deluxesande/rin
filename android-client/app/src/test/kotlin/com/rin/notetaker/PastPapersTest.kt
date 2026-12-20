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
        for (waiting in listOf("uploading", "queued", "", "unexpected")) assertEquals(PaperState.Waiting, paperState(waiting))
        assertEquals("Couldn’t read", PaperState.Failed.label)
    }
}
