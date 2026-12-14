package com.rin.notetaker

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import java.time.LocalDate

private val papersSegments = listOf("Topics", "Papers")

/** A course folder that can hold papers: a server unit, not the Inbox or a local folder. */
private fun paperCourses(app: MainActivity): List<Course> = app.account?.courses.orEmpty().filter { it.id != INBOX }

/**
 * Papers, led by topics. Topics (ranked, across every course folder) and Papers (by year, with state) are two segments;
 * the course chips are a filter on both, not a switch. A row opens a topic's questions; papers themselves are read-only
 * until the server can return a paper's questions.
 */
@Composable
internal fun PapersView(app: MainActivity, onSettings: () -> Unit) {
    LaunchedEffect(app.account?.id) { app.loadHome() }
    var segment by rememberSaveable { mutableIntStateOf(0) }
    var filter by rememberSaveable { mutableStateOf<String?>(null) }
    val data = app.home
    val reading = (data?.papersWorking ?: 0) > 0
    // While a paper is being read, look again every few seconds; this stops when none is left or the tab is left.
    LaunchedEffect(reading) {
        // Look again every 15 s while a paper is being read, re-reading the latest data each pass, and give up after 10 minutes.
        val until = android.os.SystemClock.elapsedRealtime() + PAPER_POLL_LIMIT_MS
        while ((app.home?.papersWorking ?: 0) > 0 && android.os.SystemClock.elapsedRealtime() < until) { delay(PAPER_POLL_MS); app.loadHome(force = true) }
    }
    val courses = paperCourses(app)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Papers", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.SemiBold)
            if (app.account != null) RinIconButton("add", "Add paper", app::openAddPaper, size = 48.dp)
            RinProfileMenu(app.account?.name, { app.accountOpen = true }, onSettings)
        }
        when {
            app.account == null -> PapersNote("Connect Rin", "Sign in to see likely exam topics and your courses’ past papers.") {
                RinButton("Connect Rin", { app.accountOpen = true }, kind = RinButtonKind.Soft)
            }
            data == null && app.homeFailed -> PapersNote("Couldn’t load your papers", "Check your connection and try again.") {
                RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
            }
            data == null -> PapersNote(null, "Looking at your courses…")
            courses.isEmpty() -> PapersNote("No courses yet", "Add a past paper and choose or create its course.") {
                RinButton("Add a paper", app::openAddPaper, kind = RinButtonKind.Soft)
            }
            else -> {
                if (courses.size > 1) CourseChips(courses, filter) { filter = it }
                RinSegments(papersSegments, segment, { segment = it })
                if (data.partial) Text("Some courses didn’t load, so this may be incomplete.", style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (segment == 0) TopicList(app, data, filter, courses.size > 1) else PaperList(app, data, filter, courses.size > 1)
            }
        }
        Spacer(Modifier.height(NAV_CLEARANCE))
    }
}

@Composable
private fun PapersNote(title: String?, body: String, action: @Composable () -> Unit = {}) {
    Column(Modifier.fillMaxWidth().padding(top = 12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (title != null) Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Text(body, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        action()
    }
}

/** A filter on what is listed, not a place to go: All, then each course folder. */
@Composable
private fun CourseChips(courses: List<Course>, selected: String?, onSelect: (String?) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Chip("All", selected == null) { onSelect(null) }
        courses.forEach { Chip(it.id, selected == it.id) { onSelect(it.id) } }
    }
}

@Composable
private fun Chip(label: String, on: Boolean, onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val ease = CubicBezierEasing(.23f, 1f, .32f, 1f)
    val fill by animateColorAsState(if (on) colors.onSurface else colors.surfaceContainer, tween(200, easing = ease), label = "Chip fill")
    val ink by animateColorAsState(if (on) colors.surface else colors.onSurface, tween(200, easing = ease), label = "Chip ink")
    // The visible chip is 36 dp; the touch target around it is 48 dp.
    Box(Modifier.heightIn(min = 48.dp).selectable(on, role = Role.RadioButton, onClick = onClick), contentAlignment = Alignment.Center) {
        Text(label, Modifier.clip(CircleShape).background(fill).padding(horizontal = 16.dp, vertical = 8.dp),
            style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, color = ink, maxLines = 1)
    }
}

@Composable
private fun TopicList(app: MainActivity, data: HomeData, filter: String?, showCourse: Boolean) {
    val colors = MaterialTheme.colorScheme
    val ranked = remember(data, filter) { topicsFor(data.units, filter) }
    if (ranked.isEmpty()) {
        PapersNote(null, "No topics yet. They appear once a past paper has been read.")
        return
    }
    Column {
        ranked.forEachIndexed { index, item ->
            if (index > 0) HorizontalDivider(color = colors.outlineVariant)
            TopicRow(item, showCourse) { app.showTopic(item) }
        }
    }
}

@Composable
private fun PaperList(app: MainActivity, data: HomeData, filter: String?, showCourse: Boolean) {
    val colors = MaterialTheme.colorScheme
    val years = remember(data, filter) { papersByYear(data.units, filter) }
    if (years.isEmpty()) {
        PapersNote(null, "No past papers yet. Use Add paper to send one.")
        return
    }
    years.forEach { (year, rows) ->
        Text(if (year > 0) year.toString() else "Undated", Modifier.padding(top = 14.dp, bottom = 2.dp).semantics { heading() },
            style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, color = colors.onSurfaceVariant)
        rows.forEachIndexed { index, entry ->
            if (index > 0) HorizontalDivider(color = colors.outlineVariant)
            PaperRow(entry.paper, entry.unitId.takeIf { showCourse }, app::openAddPaper)
        }
    }
}

/** A topic: a quiet tile, its name, and a plain reason line. Opens that topic's questions. */
@Composable
internal fun TopicRow(item: RankedTopic, showCourse: Boolean, onOpen: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).clickable(role = Role.Button, onClickLabel = "Open questions", onClick = onOpen)
        .padding(vertical = 10.dp).semantics(mergeDescendants = true) {}, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        RowTile("topic")
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(item.topic.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
            val questions = item.topic.questions.takeIf { it > 0 }?.let { "$it ${if (it == 1) "question" else "questions"}" }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (showCourse) Text(item.topic.unitId, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = colors.primary, maxLines = 1)
                Text(listOfNotNull(revisionReason(item), questions).joinToString(" · "), Modifier.weight(1f, fill = false),
                    style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/**
 * A past paper: a quiet tile, its title, and its state inline. A paper being read shows a small still orb in its tile
 * (extraction reports no stage); a failed one keeps its glyph tinted as an error. Ready papers say nothing extra.
 */
@Composable
internal fun PaperRow(paper: PaperRow, course: String?, onAddAgain: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val state = paperState(paper.status)
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(vertical = 10.dp).semantics(mergeDescendants = true) {},
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        if (state == PaperState.Reading) RowTile("paper") { ProcessingOrb(orbMotion(null, null), rinDark(), Modifier.size(CardMark), radiusDp = 7f) }
        else RowTile(if (state == PaperState.Failed) "documentError" else "paper") {
            Glyph(if (state == PaperState.Failed) "documentError" else "paper", tint = if (state == PaperState.Failed) colors.error else colors.onSurfaceVariant, size = 20.dp)
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(paper.title.ifBlank { "Past paper" }, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (course != null || state != PaperState.Ready) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (course != null) Text(course, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = colors.primary, maxLines = 1)
                if (state != PaperState.Ready) Text(state.label, style = MaterialTheme.typography.labelMedium, color = if (state == PaperState.Failed) colors.error else colors.onSurfaceVariant)
            }
        }
        // An upload that never finished can only be started again; that is the one action on its row.
        if (state == PaperState.Unfinished) RinButton("Add again", onAddAgain, kind = RinButtonKind.Text)
    }
}

// ---- Add paper ----

private const val NEW_COURSE = "\u0000new"

/** One page, four states: choose course and year, sending, sent, or a failure with its one next step. */
@Composable
internal fun AddPaperView(app: MainActivity) {
    val colors = MaterialTheme.colorScheme
    val state = app.paperAdd
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        when (state) {
            is MainActivity.PaperAdd.Form -> AddPaperForm(app)
            is MainActivity.PaperAdd.Sending -> Column(Modifier.fillMaxWidth().padding(top = 64.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                // Sending is a real upload, so the orb uses the upload stage's motion and the line follows real bytes.
                ProcessingOrb(orbMotion(0, state.fraction), rinDark(), Modifier.size(StatusMark), radiusDp = StatusOrbRadius)
                Spacer(Modifier.height(2.dp))
                RinProcessingLine(0, state.fraction)
                Spacer(Modifier.height(10.dp))
                Text("${state.name} for ${state.unit}", style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            is MainActivity.PaperAdd.Sent -> Column(Modifier.fillMaxWidth().padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Glyph("check", tint = colors.onSurface, size = 32.dp)
                Text("Sent to ${state.unit}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
                Text("Rin is reading it now. It shows up in Papers, and its topics appear once it’s ready.", style = MaterialTheme.typography.bodyMedium,
                    color = colors.onSurfaceVariant, textAlign = TextAlign.Center)
                Spacer(Modifier.height(8.dp))
                RinButton("Done", app::closeAddPaper)
            }
            is MainActivity.PaperAdd.Failed -> PaperFailure(app, state)
        }
    }
}

@Composable
private fun PaperFailure(app: MainActivity, failed: MainActivity.PaperAdd.Failed) {
    val copy = paperFailureCopy(failed.problem)
    Column(Modifier.fillMaxWidth().padding(top = 36.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        RinFailureDisc(copy.icon)
        Column(Modifier.clearAndSetSemantics { contentDescription = "${copy.heading}. ${copy.detail}" },
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(copy.heading, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
            Text(copy.detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        }
        Spacer(Modifier.height(12.dp))
        val retryable = failed.problem == PaperProblem.Upload
        RinButton(if (retryable) "Try again" else if (failed.problem == PaperProblem.Register) "Back to the form" else "Choose another file",
            { if (retryable) app.retryPaper() else app.backToPaperForm() }, kind = RinButtonKind.Text)
    }
}

internal class PaperFailureCopy(val icon: String, val heading: String, val detail: String)

/** Each way adding can stop says what happened, what is safe and the one thing to do. */
internal fun paperFailureCopy(problem: PaperProblem) = when (problem) {
    PaperProblem.Upload -> PaperFailureCopy("cloudError", "Couldn’t send your paper", "Your PDF is unchanged on this phone. Check your connection, then try again.")
    PaperProblem.Register -> PaperFailureCopy("documentError", "Couldn’t add your paper", "Rin couldn’t register it for that course and year. Check them, then try again.")
    PaperProblem.NotPdf -> PaperFailureCopy("documentError", "That isn’t a PDF", "Past papers need to be PDF files. Nothing was sent.")
    PaperProblem.TooLarge -> PaperFailureCopy("documentError", "That file is too big", "Past papers can be up to 20 MB. Nothing was sent.")
}

@Composable
private fun AddPaperForm(app: MainActivity) {
    val colors = MaterialTheme.colorScheme
    val courses = paperCourses(app)
    val thisYear = remember { LocalDate.now().year }
    var chosen by rememberSaveable { mutableStateOf(courses.firstOrNull()?.id ?: NEW_COURSE) }
    var code by rememberSaveable { mutableStateOf("") }
    var courseName by rememberSaveable { mutableStateOf("") }
    var year by rememberSaveable { mutableStateOf(thisYear.toString()) }
    val newCourse = chosen == NEW_COURSE
    val yearProblem = paperYearProblem(year.toIntOrNull(), thisYear)
    val courseProblem = if (newCourse) newCourseProblem(code, courseName) else null
    val ready = yearProblem == null && courseProblem == null && app.busy.isBlank()
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("Add a past paper", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
        Text("Choose its course first. Past papers are shared with other students of the same course.", style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
        Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            courses.forEach { RinChoiceRow("${it.name} · ${it.id}".takeIf { _ -> it.name != it.id } ?: it.id, chosen == it.id, true) { chosen = it.id } }
            RinChoiceRow("New course", newCourse, true) { chosen = NEW_COURSE }
        }
        if (newCourse) {
            RinField("Course code", code, { code = it })
            RinField("Course name", courseName, { courseName = it })
        }
        RinField("Year of the paper", year, { year = it.filter(Char::isDigit).take(4) }, keyboardType = KeyboardType.Number)
        (courseProblem?.takeIf { code.isNotBlank() || courseName.isNotBlank() } ?: yearProblem)?.let {
            Text(it, style = MaterialTheme.typography.labelMedium, color = colors.error)
        }
        Spacer(Modifier.height(4.dp))
        RinButton(if (newCourse) "Create course and choose PDF" else "Choose PDF", {
            val picked = year.toInt()
            if (newCourse) app.addCourse(code, courseName) { unit -> app.choosePaper(unit, picked) } else app.choosePaper(chosen, picked)
        }, Modifier.fillMaxWidth(), enabled = ready)
        Spacer(Modifier.height(NAV_CLEARANCE))
    }
}
