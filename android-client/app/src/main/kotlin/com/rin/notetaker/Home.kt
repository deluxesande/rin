package com.rin.notetaker

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.pulltorefresh.rememberPullToRefreshState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import java.time.ZoneId

private val cardShape = RoundedCornerShape(20.dp)
private const val HERO_TOPICS = 3

/**
 * Home: a few calm cards. What to revise next, where you left off, the last four weeks, and four real numbers.
 * Nothing here is invented: unavailable data shows a dash or a plain empty state.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun HomeView(app: MainActivity, onActivity: () -> Unit, onSettings: () -> Unit) {
    LaunchedEffect(app.account?.id) { app.loadHome() }
    val zone = remember { ZoneId.systemDefault() }
    val today = remember(zone) { LocalDate.now(zone) }
    val lectures = remember(app.lectures, app.account) {
        app.lectures.filter(app::visible).filter { !it.recordedOn(zone).isAfter(today) }
    }
    val colors = MaterialTheme.colorScheme
    val pullState = rememberPullToRefreshState()
    PullToRefreshBox(isRefreshing = app.busy == "Refreshing", onRefresh = { app.refreshAccount() }, state = pullState, modifier = Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Spacer(Modifier.height(6.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("Home", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.SemiBold)
                RinProfileMenu(app.account?.name, { app.accountOpen = true }, onSettings)
            }
            RevisionCard(app, hasLectures = lectures.isNotEmpty())
            lectures.maxByOrNull { it.createdAt }?.let { ContinueCard(app, it) }
            ActivityStrip(app, lectures, zone, today, onActivity)
            StatBlock(app, lectures, zone, today)
            Spacer(Modifier.height(NAV_CLEARANCE))
        }
    }
}

@Composable
private fun Card(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, content: @Composable () -> Unit) {
    val base = modifier.fillMaxWidth().clip(cardShape).background(MaterialTheme.colorScheme.surfaceContainer)
    Box(if (onClick != null) base.clickable(role = Role.Button, onClick = onClick) else base) { content() }
}

@Composable
private fun CardTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
}

/** The hero, or the one guiding card an empty state calls for. */
@Composable
private fun RevisionCard(app: MainActivity, hasLectures: Boolean) {
    val colors = MaterialTheme.colorScheme
    val data = app.home
    when {
        !hasLectures -> GuideCard("Record your first lecture", "Tap the mic below. Rin turns it into notes you can revise from.") {
            RinButton("Record a lecture", app::startRecording, kind = RinButtonKind.Soft, enabled = app.busy.isBlank())
        }
        app.account == null -> GuideCard("See what to revise next", "Connect Rin to rank likely exam topics from your courses’ past papers.") {
            RinButton("Connect Rin", { app.accountOpen = true }, kind = RinButtonKind.Soft)
        }
        data == null && app.homeFailed -> GuideCard("Couldn’t load your topics", "Check your connection and try again.") {
            RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
        }
        data == null -> Card { Text("Looking at your courses…", Modifier.padding(20.dp), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant) }
        else -> {
            val ranked = remember(data) { rankTopics(data.units, HERO_TOPICS) }
            when {
                ranked.isNotEmpty() -> RevisionTopics(app, ranked, partial = data.partial)
                data.partial -> GuideCard("Some courses didn’t load", "Check your connection and try again.") {
                    RinButton("Try again", { app.loadHome(force = true) }, kind = RinButtonKind.Text)
                }
                data.papersWorking > 0 -> WorkingCard("Reading your past papers", "Topics appear here once they are ready.")
                else -> GuideCard("Add a past paper", "Past papers tell Rin which topics are likely, so it can rank what to revise.") {
                    RinButton("Add a paper", app::openAddPaper, kind = RinButtonKind.Soft)
                }
            }
        }
    }
}

@Composable
private fun GuideCard(title: String, body: String, action: @Composable () -> Unit = {}) {
    Card {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            CardTitle(title)
            Text(body, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            action()
        }
    }
}

/** The processing orb belongs to real work only: it appears here while past papers are being read. */
@Composable
private fun WorkingCard(title: String, body: String) {
    Card {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            // Paper extraction reports no stage, so the orb stays still and grey instead of borrowing a lecture stage.
            ProcessingOrb(orbMotion(null, null), rinDark(), Modifier.size(CardMark), radiusDp = CardOrbRadius)
            Column(Modifier.weight(1f)) {
                CardTitle(title)
                Text(body, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun RevisionTopics(app: MainActivity, ranked: List<RankedTopic>, partial: Boolean) {
    val colors = MaterialTheme.colorScheme
    Card {
        Column {
            CardTitle("What to revise next", Modifier.padding(start = 20.dp, top = 18.dp, end = 20.dp, bottom = 6.dp))
            ranked.forEachIndexed { index, item ->
                val reason = revisionReason(item)
                if (index > 0) HorizontalDivider(Modifier.padding(horizontal = 20.dp), color = colors.outlineVariant)
                Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).clickable(role = Role.Button, onClickLabel = "Open questions") { app.showTopic(item) }
                    .padding(horizontal = 20.dp, vertical = 10.dp).semantics(mergeDescendants = true) {},
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    RowTile("topic", container = colors.surfaceContainerHigh)
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(item.topic.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(item.topic.unitId, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = colors.primary, maxLines = 1)
                            Text(reason, Modifier.weight(1f, fill = false), style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
            if (partial) Text("Some courses didn’t load, so this may be incomplete. Pull down to try again.", Modifier.padding(horizontal = 20.dp, vertical = 8.dp),
                style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
            Spacer(Modifier.height(6.dp))
        }
    }
}

@Composable
private fun ContinueCard(app: MainActivity, lecture: Lecture) {
    val colors = MaterialTheme.colorScheme
    val result = app.content[lecture.id] ?: lecture.saved ?: app.libraryContent[lecture.id]
    val work = lectureWork(app, lecture, result)
    val known = result != null || app.processingKnown(lecture.id)
    val step = work?.let { processingStep(it, known, result?.transcriptComplete == true) }
    val working = work == LectureWork.Uploading || work == LectureWork.Processing
    val excerpt = remember(result?.notes) { notePreviewText(result?.notes.orEmpty()) }
    Card(onClick = { app.openLecture(lecture) }) {
        Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Continue", style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
                Text(title(lecture, result), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text("${date(lecture)} · ${lectureFolderName(app, lecture)}", style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
                when {
                    working -> Text(processingLine(step, false), Modifier.padding(top = 2.dp), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
                    work != null -> Text(lectureStatusCopy(work, false, false).heading, Modifier.padding(top = 2.dp), style = MaterialTheme.typography.bodyMedium, color = colors.error)
                    excerpt.isNotBlank() -> Text(excerpt, Modifier.padding(top = 2.dp), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
            if (working) ProcessingOrb(orbMotion(step, null), rinDark(), Modifier.size(CardMark), radiusDp = CardOrbRadius)
        }
    }
}

/** The last four weeks of the existing heatmap, Monday first, one row per week. Opens the Activity tab. */
@Composable
private fun ActivityStrip(app: MainActivity, lectures: List<Lecture>, zone: ZoneId, today: LocalDate, onOpen: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val days = remember(today) { stripDays(today) }
    val first = days.first().first()
    val recent = remember(lectures, first) { lectures.filter { !it.recordedOn(zone).isBefore(first) } }
    val durations by produceState<Map<String, Long?>?>(null, recent) { value = null; value = app.activityDurations(recent) }
    val palette = if (rinDark()) darkActivity else lightActivity
    val timeByDay = remember(recent, durations) { recent.groupBy { it.recordedOn(zone) }.mapValues { (_, items) -> items.sumOf { durations?.get(it.id) ?: 0L } } }
    val total = timeByDay.values.sum()
    Card(onClick = onOpen) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CardTitle("Last 4 weeks", Modifier.weight(1f))
                Text(if (durations == null) "" else activityDuration(total), style = MaterialTheme.typography.labelLarge, color = colors.onSurfaceVariant)
            }
            Column(Modifier.clearAndSetSemantics { contentDescription = "Recording activity for the last four weeks, ${activityDuration(total)} in total. Opens Activity." },
                verticalArrangement = Arrangement.spacedBy(4.dp)) {
                days.forEach { week ->
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        week.forEach { day ->
                            val level = if (day.isAfter(today)) 0 else activityLevel(timeByDay[day] ?: 0L)
                            Box(Modifier.weight(1f).height(14.dp).clip(RoundedCornerShape(4.dp)).background(palette[level.coerceIn(0, palette.lastIndex)]))
                        }
                    }
                }
            }
        }
    }
}

/** Four real numbers. A dash means the server hasn't been read yet, never a guess. */
@Composable
private fun StatBlock(app: MainActivity, lectures: List<Lecture>, zone: ZoneId, today: LocalDate) {
    val first = remember(today) { weekStart(today) }
    val thisWeek = remember(lectures, first) { lectures.filter { !it.recordedOn(zone).isBefore(first) } }
    val durations by produceState<Map<String, Long?>?>(null, thisWeek) { value = null; value = app.activityDurations(thisWeek) }
    val data = app.home
    val stats = listOf(
        "Recorded this week" to (durations?.let { activityDuration(recordingMsThisWeek(lectures, it, zone, today)) } ?: "–"),
        "Lectures this month" to lecturesThisMonth(lectures, zone, today).toString(),
        // A partial load would undercount these, so they show a dash until every course has loaded.
        "Papers processed" to (data?.takeIf { !it.partial }?.papersDone?.toString() ?: "–"),
        "Questions available" to (data?.takeIf { !it.partial }?.questions?.toString() ?: "–"),
    )
    Card {
        Column(Modifier.padding(vertical = 8.dp)) {
            stats.chunked(2).forEachIndexed { row, pair ->
                if (row > 0) HorizontalDivider(Modifier.padding(horizontal = 20.dp), color = MaterialTheme.colorScheme.outlineVariant)
                Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp)) {
                    pair.forEach { (label, value) ->
                        Column(Modifier.weight(1f).semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(value, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                            Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
        }
    }
}

/** Questions for one topic, newest year first as the server returns them. Plain text only: it comes from uploaded PDFs. */
@Composable
internal fun TopicQuestionsView(app: MainActivity) {
    val ranked = app.openTopic ?: return
    QuestionsView(ranked.topic.name, "${ranked.topic.unitId} · ${revisionReason(ranked)}", app.topicDetail?.questions,
        app.topicFailed, "No questions for this topic yet.") { app.showTopic(ranked) }
}

@Composable
internal fun PaperQuestionsView(app: MainActivity) {
    val paper = app.openPaper ?: return
    var previewOpen by remember(paper.id) { mutableStateOf(false) }
    var sourceQuestion by remember(paper.id) { mutableStateOf<TopicQuestion?>(null) }
    QuestionsView(paper.title.ifBlank { "Past paper" }, paper.year.takeIf { it > 0 }?.toString().orEmpty(),
        app.paperQuestions, app.paperQuestionsFailed, "No questions were extracted for this paper.",
        sourceAction = { RinButton("Source page preview", { sourceQuestion = null; previewOpen = true }, kind = RinButtonKind.Text) },
        questionSourceAction = { question ->
            RinButton("Find original page", { sourceQuestion = question; previewOpen = true }, kind = RinButtonKind.Text)
        }) { app.showPaper(paper) }
    if (previewOpen) key(paper.id, sourceQuestion?.id) { PaperSourceView(app, paper, sourceQuestion) { previewOpen = false } }
}

@Composable
private fun QuestionsView(title: String, subtitle: String, questions: List<TopicQuestion>?, failed: Boolean,
                          empty: String, sourceAction: @Composable () -> Unit = {},
                          questionSourceAction: @Composable (TopicQuestion) -> Unit = {}, onRetry: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
        if (subtitle.isNotBlank()) Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
        sourceAction()
        when {
            failed -> GuideCard("Couldn’t load the questions", "Check your connection and try again.") {
                RinButton("Try again", onRetry, kind = RinButtonKind.Text)
            }
            questions == null -> Text("Loading questions…", style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            questions.isEmpty() -> Text(empty, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            else -> questions.forEach { question ->
                Card {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(questionLabel(question), style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, color = colors.primary)
                        Text(question.content, style = MaterialTheme.typography.bodyMedium)
                        questionSourceAction(question)
                    }
                }
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}

internal fun questionLabel(question: TopicQuestion): String = listOfNotNull(
    question.year.takeIf { it > 0 }?.toString(),
    question.number.takeIf(String::isNotBlank)?.let { "Q$it" },
    question.marks.takeIf { it > 0 }?.let { "$it marks" },
).joinToString(" · ")
