package com.rin.notetaker

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.ZoneId

/** A likely exam topic of one course. The score is a ranking heuristic from the server, not a probability. */
internal class Topic(
    val id: String, val name: String, val unitId: String, val frequency: Int,
    val likelyScore: Double, val lecturerHints: Int, val questions: Int,
)

internal class PaperRow(val id: String, val year: Int, val title: String, val status: String, val preview: String = "", val canRetry: Boolean = false)

/** One course's topics plus its papers; the processed ones are the denominator of "in 4 of 5 papers". */
internal class UnitRevision(val unitId: String, val topics: List<Topic>, val papers: List<PaperRow>)

internal class RankedTopic(val topic: Topic, val papersInUnit: Int)

internal class TopicQuestion(val id: String, val year: Int, val number: String, val marks: Int, val kind: String, val content: String)
internal class TopicDetail(val name: String, val unitId: String, val description: String, val questions: List<TopicQuestion>)

/** Everything Home needs from the server, fetched per course because there is no cross-course endpoint. */
internal class HomeData(val units: List<UnitRevision>, val loadedAt: Long, val partial: Boolean) {
    private val papers get() = units.flatMap { it.papers }
    val papersDone get() = papers.count { it.status == "done" }
    val papersWorking get() = papers.count { it.status in WORKING_PAPER }
    val papersTotal get() = papers.size
    /** Each question links to one topic, so summing per-topic counts does not double count. */
    val questions get() = units.sumOf { unit -> unit.topics.sumOf { it.questions } }
    val topics get() = units.flatMap { it.topics }

    private companion object {
        // "uploading" is not work: an upload that never got confirmed stays there for a day, so it is shown as unfinished instead.
        val WORKING_PAPER = setOf("queued", "processing")
    }
}

private fun JSONObject.text(key: String): String = if (isNull(key)) "" else optString(key)

internal fun parseTopics(rows: JSONArray, unitId: String): List<Topic> = List(rows.length()) { i ->
    val row = rows.getJSONObject(i)
    Topic(row.getString("id"), row.text("name"), unitId, row.optInt("frequency"), row.optDouble("likely_score", 0.0),
        row.optInt("lecturer_hint_count"), row.optInt("question_count"))
}.filter { it.name.isNotBlank() }

internal fun parsePapers(rows: JSONArray): List<PaperRow> = List(rows.length()) { i ->
    val row = rows.getJSONObject(i)
    PaperRow(row.getString("id"), row.optInt("year"), row.text("title"), row.text("status"), row.text("preview").take(280), row.optBoolean("can_retry"))
}

internal fun parseTopicDetail(body: JSONObject): TopicDetail = TopicDetail(
    body.text("name"), body.text("unit_id"), body.text("description"), parseQuestions(body.optJSONArray("questions") ?: JSONArray()),
)

internal fun parseQuestions(rows: JSONArray, paperId: String? = null): List<TopicQuestion> = List(rows.length()) { i ->
    val row = rows.getJSONObject(i)
    require(paperId == null || row.getString("paper_id") == paperId)
    TopicQuestion(row.getString("id"), row.optInt("year"), row.text("number"), row.optInt("marks"), row.text("question_type"), row.text("content"))
}

/** The best topics across every course: score first, then how many papers asked it, then name. */
internal fun rankTopics(units: List<UnitRevision>, limit: Int): List<RankedTopic> = units
    // Only processed papers can contain a topic, so they are both sides of "in 4 of 5 papers".
    .flatMap { unit -> unit.topics.map { RankedTopic(it, unit.papers.count { paper -> paper.status == "done" }) } }
    .sortedWith(compareByDescending<RankedTopic> { it.topic.likelyScore }.thenByDescending { it.topic.frequency }.thenBy { it.topic.name.lowercase() })
    .take(limit)

/** Plain reason under a topic, from real counts only. */
internal fun revisionReason(ranked: RankedTopic): String {
    val topic = ranked.topic
    val parts = buildList {
        if (topic.frequency > 0 && ranked.papersInUnit >= topic.frequency) {
            add("in ${topic.frequency} of ${ranked.papersInUnit} ${if (ranked.papersInUnit == 1) "paper" else "papers"}")
        }
        if (topic.lecturerHints > 0) add("${topic.lecturerHints} lecturer ${if (topic.lecturerHints == 1) "hint" else "hints"}")
    }
    return parts.joinToString(" · ").ifBlank { "Likely to come up" }
}

internal fun weekStart(today: LocalDate): LocalDate = today.minusDays((today.dayOfWeek.value - 1).toLong())

/** Recording time since Monday, from measured audio durations only; lectures with no measurement add nothing. */
internal fun recordingMsThisWeek(lectures: List<Lecture>, durations: Map<String, Long?>, zone: ZoneId, today: LocalDate): Long {
    val start = weekStart(today)
    return lectures.filter { val day = it.recordedOn(zone); !day.isBefore(start) && !day.isAfter(today) }
        .sumOf { durations[it.id] ?: 0L }
}

internal fun lecturesThisMonth(lectures: List<Lecture>, zone: ZoneId, today: LocalDate): Int =
    lectures.count { val day = it.recordedOn(zone); day.year == today.year && day.month == today.month && !day.isAfter(today) }

/** The last [weeks] full-week rows ending with the current week, Monday first: row 0 is the oldest week. */
internal fun stripDays(today: LocalDate, weeks: Int = 4): List<List<LocalDate>> {
    val first = weekStart(today).minusWeeks((weeks - 1).toLong())
    return List(weeks) { w -> List(7) { d -> first.plusDays((w * 7 + d).toLong()) } }
}

// ---- Adding a past paper ----

internal const val MAX_PAPER_BYTES = 20L * 1024 * 1024
private const val FIRST_PAPER_YEAR = 1990

/** Why adding a paper stopped. Each reads differently to the student and offers a different next step. */
internal enum class PaperProblem { NotPdf, TooLarge, Register, Upload }

internal class PaperException(val problem: PaperProblem, cause: Throwable? = null) : Exception(cause)

/** The server accepts years 1990 through next year. Null means valid. */
internal fun paperYearProblem(year: Int?, thisYear: Int): String? = when {
    year == null -> "Enter the year of the paper."
    year < FIRST_PAPER_YEAR || year > thisYear + 1 -> "Use a year from $FIRST_PAPER_YEAR to ${thisYear + 1}."
    else -> null
}

/** The server needs a .pdf filename of 1 to 255 characters. */
internal fun isPdfName(name: String): Boolean = name.length in 1..255 && name.endsWith(".pdf", ignoreCase = true) && '\u0000' !in name

/** A PDF starts with its signature; the worker checks it too, so failing early saves a doomed upload. */
internal fun hasPdfSignature(head: ByteArray): Boolean = head.size >= 5 && String(head, 0, 5, Charsets.ISO_8859_1) == "%PDF-"

/** A chosen course code: trimmed, 1 to 100 characters, and a name that is not blank. */
internal fun newCourseProblem(code: String, name: String): String? = when {
    code.trim().isEmpty() -> "Enter the course code, like CSC 2101."
    code.trim().length > 100 -> "Keep the course code under 100 characters."
    name.trim().isEmpty() -> "Enter the course name."
    else -> null
}

internal class PaperEntry(val unitId: String, val paper: PaperRow)

internal enum class PapersPage(val title: String) {
    Overview("Papers"), Topics("Topics"), PastPapers("Past papers"),
}

internal class PapersPageContent(val topics: List<RankedTopic>, val papers: List<PaperEntry>)

internal fun papersPageContent(units: List<UnitRevision>, page: PapersPage, course: String?): PapersPageContent {
    val topics = when (page) {
        PapersPage.PastPapers -> emptyList()
        PapersPage.Overview -> topicsFor(units, course, limit = 2)
        PapersPage.Topics -> topicsFor(units, course)
    }
    val papers = when (page) {
        PapersPage.Topics -> emptyList()
        PapersPage.Overview -> papersByYear(units, course).asSequence().flatMap { it.second }.take(2).toList()
        PapersPage.PastPapers -> papersByYear(units, course).flatMap { it.second }
    }
    return PapersPageContent(topics, papers)
}

internal fun paperCount(papers: List<PaperRow>?): String = when (papers?.size) {
    null -> "Paper count unavailable"
    1 -> "1 paper"
    else -> "${papers.size} papers"
}

/** Papers of the chosen courses (all when [unitId] is null), grouped by year, newest year first. */
internal fun papersByYear(units: List<UnitRevision>, unitId: String?): List<Pair<Int, List<PaperEntry>>> = units
    .filter { unitId == null || it.unitId == unitId }
    .flatMap { unit -> unit.papers.map { PaperEntry(unit.unitId, it) } }
    .groupBy { it.paper.year }
    .toSortedMap(compareByDescending { it })
    .map { (year, rows) -> year to rows.sortedBy { it.unitId } }

/** Topics of the chosen courses (all when [unitId] is null), ranked as on Home. */
internal fun topicsFor(units: List<UnitRevision>, unitId: String?, limit: Int = 100): List<RankedTopic> =
    rankTopics(units.filter { unitId == null || it.unitId == unitId }, limit)

/** A signed upload form lasts 30 minutes; reuse a ticket only while it is comfortably inside that. */
internal fun offersPaperRetry(paper: PaperRow): Boolean = paper.canRetry && paper.status in setOf("failed", "uploading")

/** How long and how often Papers looks again while a paper is being read. */
internal const val PAPER_POLL_MS = 15_000L
internal const val PAPER_POLL_LIMIT_MS = 10 * 60_000L
