package com.rin.notetaker

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

/** A folder is a server course only when it has a real unit; local folders and the Inbox have no topics or papers. */
internal fun unitOf(app: MainActivity, folder: Course): String? =
    folder.id.takeIf { !app.isLocalFolder(folder) && it != INBOX }

internal val folderSegments = listOf("Lectures", "Topics", "Papers")

/** Quiet text segments, not pills: the chosen one is darker and underlined. Each is a 48 dp target. */
@Composable
internal fun RinSegments(labels: List<String>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    Row(modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(22.dp)) {
        labels.forEachIndexed { index, label ->
            val on = index == selected
            val ink by animateColorAsState(if (on) colors.onSurface else colors.onSurfaceVariant, tween(200, easing = CubicBezierEasing(.23f, 1f, .32f, 1f)), label = "Segment ink")
            val line by animateColorAsState(if (on) colors.onSurface else androidx.compose.ui.graphics.Color.Transparent, tween(200, easing = CubicBezierEasing(.23f, 1f, .32f, 1f)), label = "Segment line")
            Column(Modifier.heightIn(min = 48.dp).selectable(on, role = Role.Tab) { onSelect(index) }, horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center) {
                Text(label, style = MaterialTheme.typography.titleSmall, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal, color = ink)
                Spacer(Modifier.height(4.dp))
                Box(Modifier.height(2.dp).width(24.dp).background(line))
            }
        }
    }
}

@Composable
private fun QuietNote(text: String, modifier: Modifier = Modifier, action: @Composable () -> Unit = {}) {
    Column(modifier.fillMaxWidth().padding(top = 8.dp, bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        action()
    }
}

/** What one course folder holds, or the plain reason it holds nothing. Shared by the Topics and Papers segments. */
@Composable
private fun FolderCourse(app: MainActivity, folder: Course, what: String, content: @Composable (UnitRevision) -> Unit) {
    LaunchedEffect(folder.id, app.account?.id) { app.loadHome() }
    val unit = unitOf(app, folder)
    val data = app.home
    when {
        unit == null -> QuietNote("This folder isn’t linked to a course, so Rin has no past-paper $what for it.")
        app.account == null -> QuietNote("Sign in to see $what for this course.") {
            RinButton("Connect Rin", { app.accountOpen = true }, kind = RinButtonKind.Text)
        }
        data == null && app.homeFailed -> QuietNote("Couldn’t load $what for this course.") {
            RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
        }
        data == null -> QuietNote("Looking at this course…")
        else -> {
            val revision = data.units.firstOrNull { it.unitId == unit }
            if (revision == null) QuietNote("Couldn’t load $what for this course.") {
                RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
            } else content(revision)
        }
    }
}

/** This course's likely topics, ranked by the server's score. A row opens that topic's questions. */
@Composable
internal fun FolderTopics(app: MainActivity, folder: Course) {
    val colors = MaterialTheme.colorScheme
    FolderCourse(app, folder, "topics") { revision ->
        val papers = revision.papers.count { it.status == "done" }
        val ranked = revision.topics.sortedWith(compareByDescending<Topic> { it.likelyScore }.thenBy { it.name.lowercase() }).map { RankedTopic(it, papers) }
        if (ranked.isEmpty()) QuietNote("No topics yet. They appear once a past paper for this course has been read.")
        else Column {
            ranked.forEachIndexed { index, item ->
                if (index > 0) HorizontalDivider(color = colors.outlineVariant)
                Column(Modifier.fillMaxWidth().heightIn(min = 64.dp).clickable(role = Role.Button, onClickLabel = "Open questions") { app.showTopic(item) }
                    .padding(vertical = 12.dp).semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(item.topic.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    val questions = item.topic.questions.takeIf { it > 0 }?.let { "$it ${if (it == 1) "question" else "questions"}" }
                    Text(listOfNotNull(revisionReason(item), questions).joinToString(" · "), style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
                }
            }
        }
    }
}

/**
 * This course's past papers by year with their state. They are read-only for now: opening a paper needs a questions-by-paper
 * endpoint the server doesn't have yet. A paper being read shows the processing orb; a failed one says so plainly.
 */
@Composable
internal fun FolderPapers(app: MainActivity, folder: Course) {
    val colors = MaterialTheme.colorScheme
    FolderCourse(app, folder, "papers") { revision ->
        if (revision.papers.isEmpty()) QuietNote("No past papers yet for this course.")
        else Column {
            revision.papers.forEachIndexed { index, paper ->
                if (index > 0) HorizontalDivider(color = colors.outlineVariant)
                val state = paperState(paper.status)
                Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(vertical = 10.dp).semantics(mergeDescendants = true) {},
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(if (paper.year > 0) paper.year.toString() else "Past paper", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold)
                        if (paper.title.isNotBlank()) Text(paper.title, style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    if (state == PaperState.Reading) ProcessingOrb(orbMotion(null, null), rinDark(), Modifier.size(40.dp), radiusDp = 8f)
                    Text(state.label, style = MaterialTheme.typography.labelMedium, color = if (state == PaperState.Failed) colors.error else colors.onSurfaceVariant)
                }
            }
        }
    }
}

internal enum class PaperState(val label: String) { Ready("Ready"), Reading("Reading"), Waiting("Waiting"), Failed("Couldn’t read") }

internal fun paperState(status: String): PaperState = when (status) {
    "done" -> PaperState.Ready
    "processing" -> PaperState.Reading
    "failed" -> PaperState.Failed
    else -> PaperState.Waiting
}
