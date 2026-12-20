package com.rin.notetaker

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.graphics.graphicsLayer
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

/** A course folder that can hold papers: a server unit, not the Inbox or a local folder. */
private fun paperCourses(app: MainActivity): List<Course> = app.account?.courses.orEmpty().filter { it.id != INBOX }

@Composable
internal fun PapersView(
    app: MainActivity,
    page: PapersPage,
    courseId: String?,
    activeFolder: Course?,
    onCourse: (String?) -> Unit,
    onPage: (PapersPage) -> Unit,
    onOpenFolder: (String) -> Unit,
    onSettings: () -> Unit,
) {
    LaunchedEffect(app.account?.id) { app.loadHome() }
    val courses = paperCourses(app)
    val filter = courseId?.takeIf { id -> courses.any { it.id == id } }
    val data = app.home
    val reading = (data?.papersWorking ?: 0) > 0
    LaunchedEffect(reading) {
        // Look again every 15 s while a paper is being read, re-reading the latest data each pass, and give up after 10 minutes.
        val until = android.os.SystemClock.elapsedRealtime() + PAPER_POLL_LIMIT_MS
        while ((app.home?.papersWorking ?: 0) > 0 && android.os.SystemClock.elapsedRealtime() < until) { delay(PAPER_POLL_MS); app.loadHome(force = true) }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (page == PapersPage.Overview) Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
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
                if (courses.size > 1 && activeFolder == null) CourseChips(courses, filter, onCourse)
                if (data.partial) Text("Some courses didn’t load, so this may be incomplete.", style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (page != PapersPage.PastPapers && filter != null && data.units.none { it.unitId == filter }) {
                    PapersNote(null, "This course didn’t load.") { RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text) }
                } else {
                    val showCourse = filter == null && courses.size > 1
                    val visible = remember(data, page, filter) { papersPageContent(data.units, page, filter) }
                    if (page != PapersPage.PastPapers) {
                        if (page == PapersPage.Overview) PapersPreviewHeading(PapersPage.Topics, onPage)
                        TopicList(app, visible.topics, showCourse)
                    }
                    if (page == PapersPage.Overview) {
                        PapersPreviewHeading(PapersPage.PastPapers, onPage)
                        PaperList(app, visible.papers, showCourse, showRetry = false)
                    } else if (page == PapersPage.PastPapers) {
                        PastPapersBrowser(app, courses, data, activeFolder, filter, onOpenFolder)
                    }
                }
            }
        }
        Spacer(Modifier.height(NAV_CLEARANCE))
    }
}

@Composable
private fun PapersPreviewHeading(page: PapersPage, onOpen: (PapersPage) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(page.title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge,
            fontWeight = FontWeight.SemiBold)
        RinButton("See all", { onOpen(page) }, Modifier.semantics { contentDescription = "See all ${page.title.lowercase()}" },
            kind = RinButtonKind.Text)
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
private fun TopicList(app: MainActivity, ranked: List<RankedTopic>, showCourse: Boolean) {
    val colors = MaterialTheme.colorScheme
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
internal fun Modifier.folderPressScale(source: MutableInteractionSource): Modifier {
    val pressed by source.collectIsPressedAsState()
    val reduced = rememberCoroutineScope().coroutineContext[MotionDurationScale]?.scaleFactor == 0f
    val scale by animateFloatAsState(if (pressed && !reduced) .97f else 1f, tween(120), label = "Folder press")
    return graphicsLayer { scaleX = scale; scaleY = scale }
}

@Composable
private fun Modifier.paperArrival(index: Int): Modifier {
    val reduced = rememberCoroutineScope().coroutineContext[MotionDurationScale]?.scaleFactor == 0f
    val progress = remember { Animatable(if (reduced) 1f else 0f) }
    LaunchedEffect(reduced) {
        if (reduced) progress.snapTo(1f)
        else progress.animateTo(1f, tween(220, delayMillis = index.coerceAtMost(5) * 45))
    }
    return graphicsLayer { alpha = progress.value; translationY = 8.dp.toPx() * (1f - progress.value) }
}

@Composable
private fun PastPapersBrowser(
    app: MainActivity,
    courses: List<Course>,
    data: HomeData,
    activeFolder: Course?,
    filter: String?,
    onOpenFolder: (String) -> Unit,
) {
    val selectedCourse = activeFolder ?: filter?.let { id -> courses.firstOrNull { it.id == id } }
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (activeFolder != null) {
                Text(activeFolder.id, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                Text(selectedCourse?.name ?: "Folders", Modifier.weight(1f).semantics { heading() },
                    style = MaterialTheme.typography.titleMedium)
            }
            RinViewToggle(app.papersListView, app::setPapersLayout)
        }
        if (selectedCourse == null) PaperFolders(app, courses, data) { onOpenFolder(it.id) }
        else FolderPaperList(app, data, selectedCourse.id)
    }
}

@Composable
private fun PaperFolders(app: MainActivity, courses: List<Course>, data: HomeData, onOpen: (Course) -> Unit) {
    val units = remember(data) { data.units.associateBy { it.unitId } }
    if (app.papersListView) courses.forEach { course ->
        val papers = units[course.id]?.papers
        RinListRow("folder", course.name, paperCount(papers)) { onOpen(course) }
    } else PaperGrid(courses) { course, cell ->
        val papers = units[course.id]?.papers
        val top = papers?.firstOrNull()
        FolderCard(course.name, paperCount(papers), cell, app.folderTint(course), hasPages = top != null,
            pressScale = true, open = { onOpen(course) }) { page ->
            if (top != null) ExamPage(top, page, compact = true)
        }
    }
}

@Composable
private fun <T> PaperGrid(items: List<T>, content: @Composable (T, Modifier) -> Unit) {
    items.chunked(2).forEachIndexed { rowIndex, row ->
        Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            row.forEachIndexed { column, item -> content(item, Modifier.weight(1f).paperArrival(rowIndex * 2 + column)) }
            if (row.size == 1) Spacer(Modifier.weight(1f))
        }
    }
}

@Composable
private fun FolderPaperList(app: MainActivity, data: HomeData, unit: String) {
    val papers = remember(data, unit) { papersByYear(data.units, unit).flatMap { it.second } }
    if (papers.isEmpty()) {
        if (data.units.none { it.unitId == unit }) {
            PapersNote(null, "This course’s papers didn’t load.") {
                RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
            }
        } else {
            PapersNote(null, "No past papers yet. Use Add paper to send one.")
        }
        return
    }
    if (app.papersListView) {
        PaperList(app, papers, showCourse = false, showRetry = true)
    } else PaperGrid(papers) { entry, cell ->
        Column(cell) {
            ExamPage(entry.paper, Modifier.fillMaxWidth().paperQuestionsLink(entry.paper, app))
            PaperRetryButton(entry.paper, app)
        }
    }
}

@Composable
private fun PaperList(app: MainActivity, papers: List<PaperEntry>, showCourse: Boolean, showRetry: Boolean) {
    if (papers.isEmpty()) {
        PapersNote(null, "No past papers yet. Use Add paper to send one.")
        return
    }
    papers.forEachIndexed { index, entry ->
        if (index > 0) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        val subtitle = listOfNotNull(entry.unitId.takeIf { showCourse }, entry.paper.year.takeIf { it > 0 }?.toString())
            .joinToString(" · ").ifBlank { null }
        PaperRow(entry.paper, subtitle, app, showRetry)
    }
}

private fun Modifier.paperQuestionsLink(paper: PaperRow, app: MainActivity): Modifier =
    if (paperState(paper.status) == PaperState.Ready) clickable(role = Role.Button, onClickLabel = "Open paper questions") { app.showPaper(paper) }
    else this

@Composable
private fun ExamPage(paper: PaperRow, modifier: Modifier, compact: Boolean = false) {
    val state = paperState(paper.status)
    val caption = listOfNotNull(paper.year.takeIf { it > 0 }?.toString(), state.label.takeUnless { state == PaperState.Ready }).joinToString(" · ")
    PaperPreview(paper.title.ifBlank { "Past paper" }, paper.preview.takeIf { state == PaperState.Ready }.orEmpty(), caption,
        if (compact) modifier else modifier.heightIn(min = 152.dp), compact = compact, plain = true) {
        if (state == PaperState.Reading || paper.status == "queued") {
            ProcessingOrb(orbMotion(null, null), rinDark(), Modifier.size(24.dp), radiusDp = 5f)
        } else {
            val failed = state == PaperState.Failed || state == PaperState.Unfinished
            Glyph(if (failed) "documentError" else "paper", tint = if (failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant, size = 16.dp)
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
internal fun PaperRow(paper: PaperRow, subtitle: String?, app: MainActivity, showRetry: Boolean = true) {
    val colors = MaterialTheme.colorScheme
    val state = paperState(paper.status)
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).paperQuestionsLink(paper, app).padding(vertical = 10.dp).semantics(mergeDescendants = true) {},
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        if (state == PaperState.Reading) RowTile("paper") { ProcessingOrb(orbMotion(null, null), rinDark(), Modifier.size(CardMark), radiusDp = 7f) }
        else RowTile(if (state == PaperState.Failed) "documentError" else "paper") {
            Glyph(if (state == PaperState.Failed) "documentError" else "paper", tint = if (state == PaperState.Failed) colors.error else colors.onSurfaceVariant, size = 20.dp)
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(paper.title.ifBlank { "Past paper" }, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (subtitle != null) Text(subtitle, style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
            if (state != PaperState.Ready) Text(state.label, style = MaterialTheme.typography.labelMedium,
                color = if (state == PaperState.Failed) colors.error else colors.onSurfaceVariant)
        }
        if (showRetry) PaperRetryButton(paper, app)
    }
}

@Composable
private fun PaperRetryButton(paper: PaperRow, app: MainActivity) {
    if (!offersPaperRetry(paper)) return
    RinButton(if (app.recoveringPaperId == paper.id) "Retrying…" else "Retry", { app.recoverPaper(paper) },
        enabled = app.recoveringPaperId == null, kind = RinButtonKind.Text)
}

@Composable
internal fun PaperReselectDialog(app: MainActivity) {
    val paper = app.paperToReselect ?: return
    androidx.compose.material3.AlertDialog(
        onDismissRequest = app::dismissPaperReselect,
        title = { Text("Choose the PDF again") },
        text = { Text("Rin no longer has a usable file for ${paper.title.ifBlank { "this paper" }}. Choose the original PDF to retry the same paper.") },
        confirmButton = { RinButton("Choose PDF", app::chooseReplacementPdf, kind = RinButtonKind.Text) },
        dismissButton = { RinButton("Cancel", app::dismissPaperReselect, kind = RinButtonKind.Text) },
    )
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
                var failed by remember(state) { mutableStateOf(false) }
                LaunchedEffect(state) { failed = app.followPaper(state) == "failed" }
                Text(if (failed) "Rin couldn’t read this file. Find the paper in Papers to try again."
                    else "Rin is reading it now. You can leave and open its questions from Papers later.",
                    style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant, textAlign = TextAlign.Center)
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
