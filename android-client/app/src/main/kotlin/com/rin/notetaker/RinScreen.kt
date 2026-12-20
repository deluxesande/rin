package com.rin.notetaker

import androidx.activity.compose.BackHandler
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.pulltorefresh.rememberPullToRefreshState
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.layout
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.paneTitle
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.unit.IntOffset
import kotlin.math.roundToInt
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.graphics.lerp
import androidx.compose.runtime.produceState
import kotlinx.coroutines.delay
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import java.text.DateFormat
import java.util.Date

private val light = lightColorScheme(
    primary = Color(0xFF344C65), onPrimary = Color.White, primaryContainer = Color(0xFFE2EBF4),
    onPrimaryContainer = Color(0xFF23384E), secondaryContainer = Color(0xFFE2EBF4),
    onSecondaryContainer = Color(0xFF23384E),
    surface = Color(0xFFFBFAF8), surfaceContainer = Color(0xFFF1EFEC), surfaceContainerHigh = Color(0xFFE7E5E1),
    onSurface = Color(0xFF212529), onSurfaceVariant = Color(0xFF545960), outlineVariant = Color(0xFFD1D1CF),
)
private val dark = darkColorScheme(
    primary = Color(0xFFAFCBE6), onPrimary = Color(0xFF183149), primaryContainer = Color(0xFF324A61),
    onPrimaryContainer = Color(0xFFE2EBF4), secondaryContainer = Color(0xFF324A61),
    onSecondaryContainer = Color(0xFFE2EBF4), surface = Color(0xFF181A1C),
    surfaceContainer = Color(0xFF232629), surfaceContainerHigh = Color(0xFF313439),
    onSurface = Color(0xFFF2F0EE), onSurfaceVariant = Color(0xFFBFC3CA), outlineVariant = Color(0xFF565B61),
)
private val pageShape = RoundedCornerShape(12.dp)

internal sealed interface RinMenu {
    data class ForLecture(val lecture: Lecture) : RinMenu
    data class SendLecture(val lecture: Lecture) : RinMenu
    data class ForFolder(val course: Course) : RinMenu
    data class MoveLecture(val lecture: Lecture) : RinMenu
    data class ConfirmDeleteFolder(val course: Course) : RinMenu
    data class ConfirmDeleteLecture(val lecture: Lecture) : RinMenu
    data class RenameLecture(val lecture: Lecture) : RinMenu
    data class RenameFolder(val course: Course) : RinMenu
    data object NewFolder : RinMenu
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun RinScreen(app: MainActivity) {
    val systemDark = isSystemInDarkTheme()
    val useDark = when (app.themeMode) { 1 -> false; 2 -> true; else -> systemDark }
    val view = androidx.compose.ui.platform.LocalView.current
    androidx.compose.runtime.SideEffect {
        val window = (view.context as android.app.Activity).window
        val bars = androidx.core.view.WindowCompat.getInsetsController(window, view)
        bars.isAppearanceLightStatusBars = !useDark
        bars.isAppearanceLightNavigationBars = !useDark
    }
    androidx.compose.runtime.CompositionLocalProvider(LocalRinDark provides useDark, LocalRinHaptics provides app.haptics) {
    MaterialTheme(colorScheme = if (useDark) dark else light) {
      Box(Modifier.fillMaxSize()) {
        val selected = app.lectures.firstOrNull { it.id == app.selected && app.visible(it) }
        val recording = app.recordingSince
        val newNote = app.newNote
        val newLecture = (newNote as? NewNoteSession.Saved)?.let { note -> app.lectures.firstOrNull { it.id == note.lectureId } }
        var listView by rememberSaveable { mutableStateOf(false) }
        var tab by rememberSaveable { mutableIntStateOf(0) }
        var papersPage by rememberSaveable(app.account?.id) { mutableStateOf(PapersPage.Overview) }
        var papersCourse by rememberSaveable(app.account?.id) { mutableStateOf<String?>(null) }
        var papersFolderId by rememberSaveable(app.account?.id) { mutableStateOf<String?>(null) }
        val papersListOpen = tab == NAV_PAPERS && papersPage != PapersPage.Overview
        val activePaperFolder = if (papersListOpen && papersPage == PapersPage.PastPapers && papersCourse == null) {
            app.account?.courses.orEmpty().firstOrNull { it.id != INBOX && it.id == papersFolderId }
        } else null
        var activityDay by rememberSaveable { mutableStateOf<Long?>(null) }
        var activityYear by rememberSaveable { mutableStateOf<Int?>(null) }
        val openActivity = { tab = NAV_ACTIVITY; activityDay = null; activityYear = null }
        val openSettings = { app.settingsOpen = true }
        var menu by remember { mutableStateOf<RinMenu?>(null) }
        val moving = (menu as? RinMenu.MoveLecture)?.lecture
        val destinations = if (moving != null) app.libraryCourses else emptyList()
        val currentFolder = moving?.let { it.folder.ifBlank { it.unit } }
        var pickedFolder by remember(moving?.id) { mutableStateOf(currentFolder) }
        val destination = destinations.firstOrNull { it.id == pickedFolder && it.id != currentFolder }
        val originState = rememberSaveableStateHolder()
        val back: () -> Unit = {
            app.message = ""
            when {
                newNote != null -> app.closeNewNote()
                moving != null -> menu = null
                app.accountOpen -> app.accountOpen = false
                app.selected != null -> app.selected = null
                app.openTopic != null -> app.closeTopic()
                app.openPaper != null -> app.closePaper()
                app.paperAddOpen -> app.closeAddPaper()
                app.settingsOpen -> app.settingsOpen = false
                app.currentCourse != null -> app.currentCourse = null
                activePaperFolder != null -> papersFolderId = null
                papersListOpen -> { papersPage = PapersPage.Overview; papersFolderId = null }
                tab != NAV_HOME -> tab = NAV_HOME
            }
        }
        val subpage = moving != null || selected != null || app.currentCourse != null || app.accountOpen || app.settingsOpen || app.openTopic != null || app.openPaper != null || app.paperAddOpen || papersListOpen
        val goBack = { if (recording != null) app.stopRecording() else back() }
        BackHandler(subpage || newNote != null || recording != null || tab != NAV_HOME) {
            goBack()
        }
        Scaffold(
            containerColor = MaterialTheme.colorScheme.surface,
            topBar = {
                // Top-level tabs carry their own large heading, so only subpages get a header.
                if (newNote != null) RinHeader("Lecture", goBack)
                else if (subpage) RinHeader(when {
                    moving != null -> "Move to folder"
                    app.accountOpen -> "Account"
                    selected != null -> "Lecture"
                    app.paperAddOpen -> "Add paper"
                    app.settingsOpen -> "Settings"
                    app.openTopic != null -> "Topic"
                    app.openPaper != null -> "Paper questions"
                    activePaperFolder != null -> activePaperFolder.name
                    papersListOpen -> papersPage.title
                    else -> app.currentCourse?.name.orEmpty()
                }, if (subpage && recording == null) back else null) {
                    if (recording == null && moving == null && !app.accountOpen && !app.settingsOpen && app.openTopic == null && app.openPaper == null && !app.paperAddOpen) {
                        if (papersListOpen && papersPage == PapersPage.PastPapers && app.account != null) {
                            RinIconButton("add", "Add paper", app::openAddPaper, size = 48.dp)
                        } else {
                            val target = if (selected != null) RinMenu.ForLecture(selected) else app.currentCourse?.let { RinMenu.ForFolder(it) }
                            if (target != null) RinIconButton("more", "More actions", { menu = target })
                        }
                    }
                }
            },
            bottomBar = {
                if (moving != null) {
                    if (destinations.isNotEmpty()) Surface(color = MaterialTheme.colorScheme.surface) {
                        RinButton("Move", { if (destination != null && app.moveLecture(moving, destination)) menu = null },
                            Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 12.dp),
                            enabled = destination != null && app.uploadingLectureId != moving.id)
                    }
                } else if (selected == null) RinNavBar(tab, recording, app.busy.isNotEmpty(), showMic = tab != NAV_PAPERS || recording != null,
                    app::recordingAmplitude, onStart = app::startRecording, onStop = { app.stopRecording() }) { destination ->
                    app.closeNewNote()
                    app.message = ""
                    app.selected = null
                    app.currentCourse = null
                    app.accountOpen = false
                    app.settingsOpen = false
                    app.closeTopic()
                    app.closePaper()
                    app.closeAddPaper()
                    papersPage = PapersPage.Overview
                    papersFolderId = null
                    tab = destination
                }
            },
        ) { insets ->
            Column(Modifier.fillMaxSize().padding(insets).imePadding()) {
                val workId = newLecture?.id ?: selected?.id
                if (app.busy.isNotBlank() && !(workId != null &&
                        (app.uploadingLectureId == workId || app.busy == "Retrying notes"))) RinProgress()
                Box(Modifier.fillMaxSize()) {
                    if (newNote != null) {
                        NewNoteContent(app, newNote)
                    } else if (moving != null) {
                        FolderPicker(app, destinations, pickedFolder) { pickedFolder = it }
                    } else originState.SaveableStateProvider("main-content") {
                        when {
                            app.accountOpen -> AccountView(app)
                            selected != null -> key(selected.id) { LectureView(app, selected) { menu = it } }
                            app.paperAddOpen -> AddPaperView(app)
                            app.settingsOpen -> SettingsView(app)
                            app.openTopic != null -> TopicQuestionsView(app)
                            app.openPaper != null -> PaperQuestionsView(app)
                            else -> when (tab) {
                                NAV_HOME -> HomeView(app, openActivity, openSettings)
                                NAV_PAPERS -> key(papersPage, activePaperFolder?.id) {
                                    PapersView(app, papersPage, papersCourse, activePaperFolder,
                                        { papersCourse = it; papersFolderId = null },
                                        { papersPage = it; papersFolderId = null },
                                        { papersFolderId = it }, openSettings)
                                }
                                NAV_ACTIVITY -> ActivityScreen(app, activityDay, activityYear, { activityDay = it }) {
                                    activityYear = it
                                    activityDay = null
                                }
                                else -> key(app.currentCourse?.id) { LibraryView(app, listView, { menu = it }, openSettings) { listView = it } }
                            }
                        }
                    }
                }
            }
        }
        RinMenus(app, menu) { menu = it }
        if (app.micPickerOpen) RinMicSheet(remember { app.micChoices() }, app.micKey, app::chooseMic, app::dismissMicPicker)
        if (app.shortRecording != null) RinShortRecordingSheet(app::keepShortRecording, app::discardShortRecording)
        if (BuildConfig.DEBUG && app.showMicReadout && recording != null) MicReadout(app, Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(top = 12.dp))
        PaperReselectDialog(app)
        RinToastHost(app.toast, app::dismissToast, Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(top = 12.dp))
      }
    }
    }
}

@Composable
private fun NewNoteContent(app: MainActivity, note: NewNoteSession) {
    val id = (note as? NewNoteSession.Saved)?.lectureId
    val lecture = app.lectures.firstOrNull { it.id == id }
    val result = lecture?.let { app.content[it.id] ?: it.saved }
    val title = result?.title?.takeIf(String::isNotBlank)
    val body = result?.notes?.takeIf(String::isNotBlank)
    val transcript = result?.takeIf { it.transcriptComplete }?.transcript?.takeIf(String::isNotBlank)
    var showNotes by rememberSaveable(id) { mutableStateOf(false) }
    var transcriptPlayed by remember(id) { mutableStateOf(false) }
    val startedDate = remember(app.recordingSince) { DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date()) }
    val folder = lecture?.let { lectureFolderName(app, it) } ?: app.currentCourse?.name ?: "No folder"
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)
        .semantics { paneTitle = "New note" }) {
        LectureHeading(title ?: "New note", lecture?.let(::date) ?: startedDate, folder, placeholder = title == null)
        Spacer(Modifier.height(16.dp))
        if (body != null && transcript != null) {
            RinTabs(listOf("Notes", "Transcript"), if (showNotes) 0 else 1, { showNotes = it == 0 })
            Spacer(Modifier.height(12.dp))
        }
        val work = lecture?.let { lectureWork(app, it, result) }
        if (lecture != null && work != null) {
            LectureStatus(app, lecture, work)
            if (body != null || transcript != null) Spacer(Modifier.height(12.dp))
        }
        if (body != null && (showNotes || transcript == null)) {
            SelectionContainer(Modifier.padding(bottom = 32.dp)) { NoteMarkdown(body) }
        } else if (transcript != null) {
            RevealedTranscript(transcript, id, transcriptPlayed, { transcriptPlayed = true }, Modifier.padding(bottom = 32.dp))
        } else if (work == null) {
            val placeholder = when {
                note == NewNoteSession.Recording -> "Recording audio…"
                note == NewNoteSession.Discarded -> "Recording discarded."
                lecture == null -> "The recording wasn’t saved."
                app.shortRecording?.id == lecture.id -> "Choose whether to save this short recording."
                result?.isComplete == true -> "Processing finished. No notes are available."
                else -> "Recording saved on this device. No notes yet."
            }
            Text(placeholder, Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodyLarge, color = colors.onSurfaceVariant)
        }
    }
}

/** Debug builds only: which microphone is live and what level it hears, so a still orb can be told from a dead mic. */
@Composable
private fun MicReadout(app: MainActivity, modifier: Modifier) {
    val name = remember { app.micName() }
    val level by produceState(Int.MIN_VALUE) { while (true) { delay(200); value = app.recordingAmplitude() } }
    val colors = MaterialTheme.colorScheme
    val db = if (level <= 1) "no signal" else "${(20 * kotlin.math.log10(level / 32767.0)).toInt()} dB"
    Row(modifier.clip(CircleShape).background(colors.onSurface.copy(alpha = .86f)).padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Glyph("mic", tint = colors.surface, size = 16.dp)
        Spacer(Modifier.width(8.dp))
        Text("$name · $db", color = colors.surface, style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

@Composable
private fun RinMenus(app: MainActivity, menu: RinMenu?, setMenu: (RinMenu?) -> Unit) {
    val done = { setMenu(null); app.showToast(ToastKind.Success) }
    when (menu) {
        is RinMenu.ForLecture -> {
            val lecture = app.lectures.firstOrNull { it.id == menu.lecture.id } ?: return
            val actions = buildList {
                if (hasManualSend(app, lecture)) add(manualSendAction(app, lecture, setMenu))
                add(SheetAction("move", "Move to folder") { next -> next { setMenu(RinMenu.MoveLecture(lecture)) } })
                add(SheetAction("edit", "Rename") { next -> next { setMenu(RinMenu.RenameLecture(lecture)) } })
                add(SheetAction("share", "Share") { next -> next { done() } })
                add(SheetAction("trash", "Delete", destructive = true, enabled = app.busy.isBlank()) { next -> next {
                    if (lecture.remoteId.isNotBlank()) setMenu(RinMenu.ConfirmDeleteLecture(lecture))
                    else { setMenu(null); app.deleteLecture(lecture) }
                } })
            }
            RinActionSheet(title(lecture, app.libraryContent[lecture.id]), date(lecture), actions) { setMenu(null) }
        }
        is RinMenu.SendLecture -> {
            val lecture = app.lectures.firstOrNull { it.id == menu.lecture.id } ?: return
            val courses = app.uploadCourses(lecture)
            RinActionSheet("Choose a course", if (courses.isEmpty()) "No courses available" else null, courses.map { course ->
                SheetAction("upload", "Send to ${course.name}", enabled = app.busy.isBlank()) { next -> next {
                    setMenu(null)
                    app.sendRecording(lecture, course.id)
                } }
            }) { setMenu(null) }
        }
        is RinMenu.ForFolder -> RinActionSheet(menu.course.name, lectureCount(app.folderLectures(menu.course).count(app::visible)), buildList {
            add(SheetAction("edit", "Rename") { next -> next { setMenu(RinMenu.RenameFolder(menu.course)) } })
            add(SheetAction("folderAdd", "New folder") { next -> next { setMenu(RinMenu.NewFolder) } })
            add(SheetAction("share", "Share") { next -> next { done() } })
            if (app.isLocalFolder(menu.course)) add(SheetAction("trash", "Delete folder", destructive = true, enabled = app.busy.isBlank()) { next ->
                next { setMenu(RinMenu.ConfirmDeleteFolder(menu.course)) }
            })
        }) { setMenu(null) }
        is RinMenu.ConfirmDeleteFolder -> {
            val items = app.folderLectures(menu.course).filter(app::visible)
            val detail = when (items.size) {
                0 -> "No undo"
                1 -> "1 note + audio · No undo"
                else -> "${items.size} notes + audio · No undo"
            }
            DeleteWarning(menu.course.name, detail, app.busy.isBlank(),
                onDelete = { app.deleteFolder(menu.course) }, onDismiss = { setMenu(null) })
        }
        is RinMenu.ConfirmDeleteLecture -> DeleteWarning(
            title(menu.lecture, app.libraryContent[menu.lecture.id]), "Note + audio · No undo",
            enabled = app.busy.isBlank(), onDelete = { app.deleteLecture(menu.lecture) }, onDismiss = { setMenu(null) },
        )
        is RinMenu.MoveLecture -> Unit // The picker is a full-screen destination.
        is RinMenu.RenameLecture -> RinFolderSheet("Rename", "Save", title(menu.lecture, app.libraryContent[menu.lecture.id]), 0,
            { _, _ -> done() }, { setMenu(null) }, withColors = false)
        is RinMenu.RenameFolder -> RinFolderSheet("Rename folder", "Save", menu.course.name, app.folderTint(menu.course) ?: 0,
            { name, tint -> setMenu(null); if (app.isLocalFolder(menu.course)) app.renameFolder(menu.course, name, tint) else app.showToast(ToastKind.Success) }, { setMenu(null) })
        RinMenu.NewFolder -> RinFolderSheet("New folder", "Create", "", 0, { name, tint -> setMenu(null); app.createFolder(name, tint) }, { setMenu(null) })
        null -> Unit
    }
}

@Composable
private fun DeleteWarning(name: String, detail: String, enabled: Boolean, onDelete: () -> Unit, onDismiss: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Dialog(onDismiss) {
        Column(Modifier.widthIn(max = 320.dp).fillMaxWidth().background(colors.surface, RoundedCornerShape(20.dp)).padding(16.dp)) {
            Text("Delete “$name”?", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(detail, Modifier.padding(top = 4.dp), color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
            Row(Modifier.fillMaxWidth().padding(top = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                RinButton("Cancel", onDismiss, Modifier.weight(1f), kind = RinButtonKind.Soft)
                RinButton("Delete", { onDelete(); onDismiss() }, Modifier.weight(1f), enabled = enabled)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LibraryView(
    app: MainActivity, listView: Boolean, onMenu: (RinMenu) -> Unit, onSettings: () -> Unit,
    onListViewChange: (Boolean) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }
    var segment by rememberSaveable(app.currentCourse?.id) { mutableIntStateOf(0) }
    val courses = app.libraryCourses
    val courseNames = courses.associate { it.id to it.name }
    val available = app.lectures.filter(app::visible)
    val byCourse = available.groupBy { it.folder.ifBlank { it.unit } }
    val contents = app.libraryContent
    val scope = app.currentCourse
    val term = query.trim()
    val showCourses = scope == null
    val showLectures = true
    val visibleCourses = if (showCourses) courses.filter {
        it.name.contains(term, ignoreCase = true) || it.id.contains(term, ignoreCase = true)
    } else emptyList()
    val filtered = available.filter { lecture ->
        (scope == null || lecture.folder.ifBlank { lecture.unit } == scope.id) &&
            listOf(title(lecture, contents[lecture.id]), lecture.unit, courseNames[lecture.unit].orEmpty(), date(lecture))
                .any { it.contains(term, ignoreCase = true) }
    }
    val refreshing = app.busy == "Refreshing"
    val pullState = rememberPullToRefreshState()
    PullToRefreshBox(isRefreshing = refreshing, onRefresh = { app.refreshAccount() }, state = pullState, modifier = Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
        if (scope == null) Spacer(Modifier.height(20.dp))
        if (scope == null) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("Notes", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.SemiBold)
            RinProfileMenu(app.account?.name, { app.accountOpen = true }, onSettings)
        }
        else if (!app.isLocalFolder(scope)) Text(scope.id, style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(if (scope == null) 14.dp else 4.dp))
        // A folder page has three quiet segments scoped to that folder; Lectures is the lecture list below.
        if (scope != null) {
            RinSegments(folderSegments, segment, { segment = it })
            Spacer(Modifier.height(8.dp))
            when (segment) {
                1 -> { FolderTopics(app, scope); Spacer(Modifier.height(48.dp)); return@Column }
                2 -> { FolderPapers(app, scope); Spacer(Modifier.height(48.dp)); return@Column }
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            RinSearchField(query, { query = it }, if (scope != null) "Search lectures" else "Search notes and folders", Modifier.weight(1f))
            RinViewToggle(listView, onListViewChange)
        }
        if (showCourses) Row(Modifier.fillMaxWidth().padding(top = 16.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("Folders", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            RinIconButton("folderAdd", "New folder", { onMenu(RinMenu.NewFolder) }, size = 40.dp)
        }
        if (visibleCourses.isNotEmpty()) {
            if (listView) visibleCourses.forEach { course ->
                RinListRow("folder", course.name, lectureCount(byCourse[course.id].orEmpty().size), { onMenu(RinMenu.ForFolder(course)) }) { app.currentCourse = course }
            } else visibleCourses.chunked(2).forEach { row ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    row.forEach { course ->
                        val courseItems = byCourse[course.id].orEmpty()
                        CourseFolder(course, courseItems, contents, Modifier.weight(1f), app.folderTint(course), { onMenu(RinMenu.ForFolder(course)) }) { app.currentCourse = course }
                    }
                    if (row.size == 1) Spacer(Modifier.weight(1f))
                }
                Spacer(Modifier.height(12.dp))
            }
        }
        if (showLectures && (filtered.isNotEmpty() || term.isBlank())) {
            Section(if (scope == null) "Recent lectures" else "Lectures")
        }
        if (!showLectures && visibleCourses.isEmpty()) {
            if (term.isNotBlank()) RinEmptyState("search", "No matches") else RinEmptyState("folder", "No folders yet", "Create one, or sign in to load your courses.") {
                RinButton("New folder", { onMenu(RinMenu.NewFolder) }, icon = "folderAdd")
            }
        }
        if (showLectures && filtered.isEmpty() && (visibleCourses.isEmpty() || term.isBlank())) {
            if (term.isNotBlank()) RinEmptyState("search", "No matches", "Try another title, course or date.")
            else RinEmptyState("mic", "No lectures yet", "Tap the mic to record your first one.") {
                if (app.account == null) RinButton("Connect Rin", { app.accountOpen = true }, kind = RinButtonKind.Soft)
            }
        }
        val shown = if (showLectures) filtered else emptyList()
        if (listView) shown.forEach { lecture ->
            val content = contents[lecture.id]
            val subtitle = listOf(status(lecture, content), date(lecture)).filter(String::isNotBlank).joinToString(" · ")
            RinListRow("notes", title(lecture, content), subtitle, { onMenu(RinMenu.ForLecture(lecture)) }) { app.openLecture(lecture) }
        } else shown.chunked(2).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                row.forEach { lecture ->
                    val content = contents[lecture.id]
                    Column(Modifier.weight(1f).clip(pageShape).combinedClickable(role = Role.Button, onClick = { app.openLecture(lecture) },
                        onLongClick = { onMenu(RinMenu.ForLecture(lecture)) })) {
                        Box {
                            PaperPreview(title(lecture, content), content?.notes.orEmpty(), status(lecture, content), Modifier.fillMaxWidth(), menuInset = true)
                            Box(Modifier.align(Alignment.TopEnd).padding(4.dp).size(36.dp).clip(CircleShape)
                                .clickable(role = Role.Button, onClickLabel = "More actions") { onMenu(RinMenu.ForLecture(lecture)) }, contentAlignment = Alignment.Center) {
                                Glyph("more", "More actions", tint = MaterialTheme.colorScheme.onSurfaceVariant, size = 20.dp)
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(date(lecture), Modifier.padding(horizontal = 4.dp), style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
            Spacer(Modifier.height(16.dp))
        }
        Spacer(Modifier.height(NAV_CLEARANCE))
    }
    } // PullToRefreshBox
}

private fun lectureCount(count: Int) = if (count == 1) "1 lecture" else "$count lectures"

@Composable
private fun Section(label: String) {
    Text(label, Modifier.padding(top = 24.dp, bottom = 12.dp), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
}

@Composable
private fun FolderPicker(app: MainActivity, folders: List<Course>, picked: String?, onPick: (String) -> Unit) {
    if (folders.isEmpty()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            RinEmptyState("folder", "No folders yet", "Create one from Courses, then try again.")
        }
        return
    }
    val contents = app.libraryContent
    val lectures = app.lectures.filter(app::visible).groupBy { it.folder.ifBlank { it.unit } }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).selectableGroup().padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        folders.chunked(2).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                row.forEach { folder ->
                    CourseFolder(folder, lectures[folder.id].orEmpty(), contents, Modifier.weight(1f), app.folderTint(folder),
                        choice = picked == folder.id) { onPick(folder.id) }
                }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun CourseFolder(
    course: Course, lectures: List<Lecture>, contents: Map<String, LectureContent>, modifier: Modifier,
    tint: Int?, onMore: (() -> Unit)? = null, choice: Boolean? = null, open: () -> Unit,
) {
    val latest = lectures.firstOrNull()
    FolderCard(course.name, lectureCount(lectures.size), modifier, tint, onMore, choice, latest != null, open = open) { page ->
        latest?.let {
            val result = contents[it.id]
            PaperPreview(title(it, result), result?.notes.orEmpty(), status(it, result), page, compact = true)
        }
    }
}

@Composable
internal fun FolderCard(
    name: String, count: String, modifier: Modifier, tint: Int?, onMore: (() -> Unit)? = null,
    choice: Boolean? = null, hasPages: Boolean, pressScale: Boolean = false, open: () -> Unit,
    behind: (@Composable (Modifier) -> Unit)? = null,
    preview: @Composable (Modifier) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val dark = rinDark()
    val back = tint?.let { lerp(folderTints[it.coerceIn(0, folderTints.lastIndex)], colors.surface, if (dark) .72f else 0f) } ?: colors.surfaceContainerHigh
    val front = tint?.let { lerp(folderTints[it.coerceIn(0, folderTints.lastIndex)], colors.surface, if (dark) .82f else .55f) } ?: colors.surfaceContainer
    val source = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }
    val press = if (pressScale) Modifier.folderPressScale(source) else Modifier
    val interaction = if (pressScale) Modifier.clickable(interactionSource = source, indication = null, role = Role.Button, onClick = open)
        else if (choice == null) Modifier.combinedClickable(role = Role.Button, onClick = open, onLongClick = onMore)
        else Modifier.selectable(choice, role = Role.RadioButton, onClick = open)
    Column(modifier.then(press).clip(pageShape).then(interaction)) {
        Box(Modifier.fillMaxWidth().heightIn(min = 104.dp).clipToBounds().clearAndSetSemantics { }) {
            Canvas(Modifier.matchParentSize()) {
                val w = size.width
                val h = size.height
                val outline = Path().apply {
                    moveTo(0f, h); lineTo(0f, h * .14f)
                    quadraticTo(0f, 0f, w * .09f, 0f); lineTo(w * .30f, 0f)
                    cubicTo(w * .42f, 0f, w * .40f, h * .15f, w * .53f, h * .15f)
                    lineTo(w * .92f, h * .15f); quadraticTo(w, h * .15f, w, h * .28f)
                    lineTo(w, h); close()
                }
                drawPath(outline, back)
            }
            if (hasPages) {
                val backPage = Modifier.padding(horizontal = 14.dp).offset(y = 17.dp).fillMaxWidth().rotate(-5f)
                if (behind != null) behind(backPage)
                else Box(backPage.height(78.dp).background(front, pageShape).border(1.dp, colors.outlineVariant, pageShape))
                preview(Modifier.padding(start = 12.dp, top = 24.dp, end = 12.dp).fillMaxWidth())
            }
            Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(12.dp)
                .background(front, RoundedCornerShape(topStart = 8.dp, topEnd = 8.dp)))
            if (choice != null) FolderSelectBox(choice, Modifier.align(Alignment.TopStart).padding(start = 9.dp, top = 8.dp))
        }
        Row(Modifier.fillMaxWidth().background(front).padding(start = 12.dp, end = 2.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(name, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(count, style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
            }
            if (onMore != null) Box(Modifier.size(40.dp).clip(CircleShape).clickable(role = Role.Button, onClickLabel = "More actions", onClick = onMore), contentAlignment = Alignment.Center) {
                Glyph("more", "More actions", tint = colors.onSurfaceVariant, size = 20.dp)
            }
        }
    }
}

@Composable
private fun FolderSelectBox(selected: Boolean, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    val fill by animateColorAsState(if (selected) colors.onSurface else colors.surface, tween(140), label = "Folder check")
    val shape = RoundedCornerShape(6.dp)
    Box(modifier.size(24.dp).background(fill, shape).border(1.dp, colors.onSurfaceVariant, shape), contentAlignment = Alignment.Center) {
        if (selected) Glyph("check", tint = colors.surface, size = 16.dp)
    }
}

@Composable
internal fun PaperPreview(title: String, excerpt: String, caption: String, modifier: Modifier, compact: Boolean = false,
    menuInset: Boolean = false, plain: Boolean = false, leading: (@Composable () -> Unit)? = null,
) {
    val colors = MaterialTheme.colorScheme
    val displayTitle = remember(title, plain) { if (plain) title else notePreviewText(title).ifBlank { title } }
    val summary = remember(excerpt, plain) { if (plain) excerpt else notePreviewText(excerpt) }
    Column(modifier.heightIn(min = if (compact) 80.dp else 136.dp)
        .background(colors.surface, pageShape).border(1.dp, colors.outlineVariant, pageShape)
        .padding(start = 12.dp, top = 12.dp, end = 12.dp, bottom = if (compact) 20.dp else 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            leading?.invoke()
            Text(displayTitle, Modifier.padding(end = if (menuInset) 28.dp else 0.dp), style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold, maxLines = if (compact) 1 else 2, overflow = TextOverflow.Ellipsis)
        }
        if (plain && summary.isBlank()) {
            Column(Modifier.clearAndSetSemantics {}, verticalArrangement = Arrangement.spacedBy(5.dp)) {
                repeat(if (compact) 2 else 3) { line ->
                    Box(Modifier.fillMaxWidth(if (line == 1) .68f else .9f).height(3.dp)
                        .background(colors.outlineVariant.copy(alpha = .55f), CircleShape))
                }
            }
        }
        val body = if (plain) summary else summary.ifBlank { caption }
        if (body.isNotBlank()) Text(body, style = if (plain) MaterialTheme.typography.labelSmall else MaterialTheme.typography.bodySmall,
            color = colors.onSurfaceVariant, maxLines = if (compact) 1 else 3, overflow = TextOverflow.Ellipsis)
        if (!compact && (plain || summary.isNotBlank()) && caption.isNotBlank()) Text(caption, style = MaterialTheme.typography.labelSmall, color = colors.primary)
    }
}

/** Extra room under scrolling content so the raised mic and the bar never cover the last card. */
internal val NAV_CLEARANCE = 56.dp

private const val NAV_HOME = 0
private const val NAV_NOTES = 1
private const val NAV_PAPERS = 2
private const val NAV_ACTIVITY = 3

private class NavDestination(val id: Int, val glyph: String, val label: String)
private val leadingDestinations = listOf(NavDestination(NAV_HOME, "home", "Home"), NavDestination(NAV_NOTES, "notes", "Notes"))
private val trailingDestinations = listOf(NavDestination(NAV_PAPERS, "papers", "Papers"), NavDestination(NAV_ACTIVITY, "activity", "Activity"))

private val BAR_ROW = 76.dp
private val IDLE_LIFT = 14.dp     // the idle mic already sits raised in a cradle cut from the bar
private val ORB_LIFT = 28.dp      // only a small rise from the idle position while recording
private val IDLE_NOTCH = 36.dp    // idle mic radius (28 dp) plus an 8 dp gap
private val ORB_NOTCH = 62.dp     // the cradle widens just enough to hold the grown orb

/**
 * Five equal slots keep the mic exactly centered. The bar is always cut away around the raised mic; while recording
 * the mic and orb float higher and the cutout widens. Nothing in the bar's layout moves.
 */
@Composable
private fun RinNavBar(
    selected: Int, recording: Long?, recordDisabled: Boolean, showMic: Boolean, readAmplitude: () -> Int,
    onStart: () -> Unit, onStop: () -> Unit, onSelect: (Int) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val active = recording != null
    // Critically damped and interruptible: tapping mid-transition re-targets from the current position.
    val presence by animateFloatAsState(if (active) 1f else 0f,
        spring(dampingRatio = 1f, stiffness = 260f, visibilityThreshold = .002f), label = "Orb presence")
    val barFill = colors.surfaceContainer
    // Hidden, the mic slot closes and the four tabs share the bar; visible, five equal slots keep the mic exactly centred.
    val micSlot by animateFloatAsState(if (showMic) 1f else 0f, tween(240, easing = CubicBezierEasing(.23f, 1f, .32f, 1f)), label = "Mic slot")
    Box(Modifier.fillMaxWidth().drawBehind {
        val corner = CornerRadius(28.dp.toPx())
        val bar = Path().apply {
            addRoundRect(RoundRect(0f, 0f, size.width, size.height, topLeftCornerRadius = corner, topRightCornerRadius = corner,
                bottomRightCornerRadius = CornerRadius.Zero, bottomLeftCornerRadius = CornerRadius.Zero))
        }
        val lift = IDLE_LIFT.toPx() + (ORB_LIFT - IDLE_LIFT).toPx() * presence
        val notch = Path().apply {
            addOval(Rect(Offset(size.width / 2, BAR_ROW.toPx() / 2 - lift), (IDLE_NOTCH.toPx() + (ORB_NOTCH - IDLE_NOTCH).toPx() * presence) * micSlot))
        }
        drawPath(Path.combine(PathOperation.Difference, bar, notch), barFill)
    }) {
        Row(Modifier.fillMaxWidth().navigationBarsPadding().height(BAR_ROW).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            leadingDestinations.forEach { NavSlot(it, selected == it.id, !active) { onSelect(it.id) } }
            Box(Modifier.weight(micSlot.coerceAtLeast(.001f)).height(BAR_ROW).graphicsLayer { alpha = micSlot }, contentAlignment = Alignment.Center) {
                if (micSlot > .01f) Box(Modifier.offset { IntOffset(0, -(IDLE_LIFT.toPx() + (ORB_LIFT - IDLE_LIFT).toPx() * presence).roundToInt()) }, contentAlignment = Alignment.Center) {
                    if (presence > 0f) RecordingSignal(recording, readAmplitude, presence, rinDark(), Modifier.drawsOutsideLayout(380.dp))
                    RecordControl(active, recordDisabled, onStart, onStop)
                }
            }
            trailingDestinations.forEach { NavSlot(it, selected == it.id, !active) { onSelect(it.id) } }
        }
    }
}

/** Zero layout footprint, centered on its parent: the orb can rise out of the bar without resizing or moving it. */
private fun Modifier.drawsOutsideLayout(extent: androidx.compose.ui.unit.Dp) = layout { measurable, _ ->
    val placeable = measurable.measure(androidx.compose.ui.unit.Constraints.fixed(extent.roundToPx(), extent.roundToPx()))
    layout(0, 0) { placeable.place(-placeable.width / 2, -placeable.height / 2) }
}

@Composable
private fun RowScope.NavSlot(destination: NavDestination, selected: Boolean, enabled: Boolean, onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val ink by animateColorAsState(if (selected) colors.onSurface else colors.onSurfaceVariant, tween(200, easing = CubicBezierEasing(.23f, 1f, .32f, 1f)), label = "Nav ink")
    val dot by animateFloatAsState(if (selected) 1f else 0f, tween(200, easing = CubicBezierEasing(.23f, 1f, .32f, 1f)), label = "Nav dot")
    Column(Modifier.weight(1f).height(56.dp).selectable(selected = selected, enabled = enabled, role = Role.Tab, onClick = onClick)
        .semantics { contentDescription = destination.label }, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        Glyph(destination.glyph, tint = ink, filled = selected)
        Spacer(Modifier.height(5.dp))
        Box(Modifier.size(4.dp).graphicsLayer { alpha = dot; scaleX = dot; scaleY = dot }.background(colors.onSurface, CircleShape))
    }
}

@Composable
private fun RecordControl(active: Boolean, disabled: Boolean, onStart: () -> Unit, onStop: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val dark = rinDark()
    val darkBadge = Color(0xFF71695F)
    val idleFill = if (dark) darkBadge else colors.onSurface
    val hapticsOn = LocalRinHaptics.current
    val spec = tween<Color>(320, easing = CubicBezierEasing(.23f, 1f, .32f, 1f))
    // The disc hands over to the orb as it grows; the icon keeps its shape, size and weight throughout.
    val fill by animateColorAsState(if (active) Color.Transparent else idleFill, spec, label = "Mic fill")
    val ink by animateColorAsState(if (active) Color.White else colors.surface, spec, label = "Mic icon")
    val enabled = active || !disabled
    val haptic = LocalHapticFeedback.current
    val begin = { if (hapticsOn) haptic.performHapticFeedback(HapticFeedbackType.LongPress); onStart() }
    val finish = { if (hapticsOn) haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove); onStop() }
    Box(Modifier.size(56.dp).graphicsLayer { alpha = if (enabled) 1f else .38f }.clip(CircleShape).background(fill)
        .combinedClickable(enabled = enabled, role = Role.Button, onClick = if (active) finish else begin,
            onClickLabel = if (active) "Stop and save" else "Record lecture",
            onLongClickLabel = if (active) null else "Start recording", onLongClick = if (active) null else begin)
        .semantics {
            contentDescription = if (active) "Stop and save recording" else "Record lecture"
            if (active) { stateDescription = "Recording"; liveRegion = LiveRegionMode.Polite }
        }, contentAlignment = Alignment.Center) {
        if (dark) {
            // The pearl orb is too pale for white ink without backing; this is not a second control.
            Box(Modifier.size(34.dp).background(darkBadge, CircleShape), contentAlignment = Alignment.Center) {
                Glyph("mic", tint = Color.White)
            }
        } else Glyph("mic", tint = ink)
    }
}

@Composable
private fun LectureView(app: MainActivity, lecture: Lecture, onMenu: (RinMenu) -> Unit) {
    val result = app.content[lecture.id] ?: lecture.saved
    val work = lectureWork(app, lecture, result)
    var transcript by rememberSaveable(lecture.id) { mutableStateOf(false) }
    var selection by remember(lecture.id) { mutableStateOf(TextFieldValue()) }
    var correcting by remember(lecture.id) { mutableStateOf<String?>(null) }
    val idle = app.busy.isBlank()
    val hasNotes = !result?.notes.isNullOrBlank()
    val hasTranscript = !result?.transcript.isNullOrBlank()
    val hasContent = hasNotes || hasTranscript
    val showTabs = hasNotes && hasTranscript
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)) {
        LectureHeading(title(lecture, result ?: app.libraryContent[lecture.id]), date(lecture), lectureFolderName(app, lecture)) {
            onMenu(RinMenu.MoveLecture(lecture))
        }
        Spacer(Modifier.height(16.dp))
        if (showTabs) RinTabs(listOf("Notes", "Transcript"), if (transcript) 1 else 0, { transcript = it == 1 })
        if (work != null) {
            if (showTabs) Spacer(Modifier.height(16.dp))
            LectureStatus(app, lecture, work)
            if (hasContent && !showTabs) Spacer(Modifier.height(16.dp))
        } else if (!hasContent) {
            if (lecture.submitted) Text("No notes available.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            else UnsentNote(app, lecture)
        }
        if (result != null && hasContent) {
            if (hasTranscript && (!hasNotes || transcript)) {
                // Read-only but selectable: select a misheard word, then teach Rin its right spelling.
                val text = result.transcript.ifBlank { "No transcript yet." }
                val field = selection.takeIf { it.text == text } ?: TextFieldValue(text)
                val picked = field.selection.takeIf { !it.collapsed }?.let { text.substring(it.min, it.max).trim() }.orEmpty()
                BasicTextField(field, { selection = it }, Modifier.fillMaxWidth().padding(top = 12.dp), readOnly = true,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(color = MaterialTheme.colorScheme.onSurface))
                if (picked.isNotEmpty() && picked.length <= 100) {
                    Spacer(Modifier.height(12.dp))
                    RinButton("Correct “$picked”", { correcting = picked }, kind = RinButtonKind.Soft, enabled = idle)
                }
                Spacer(Modifier.height(32.dp))
            } else {
                SelectionContainer(Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 32.dp)) {
                    if (result.notes.isNotBlank()) NoteMarkdown(result.notes)
                }
            }
            correcting?.let { wrong ->
                RinCorrectionSheet(wrong, { heard, should -> app.saveCorrection(heard, should); correcting = null }, { correcting = null })
            }
        }
    }
}

/** A recording that hasn't been sent: say what it is and the one next step, quietly. Sending itself stays in More actions. */
@Composable
private fun UnsentNote(app: MainActivity, lecture: Lecture) {
    val colors = MaterialTheme.colorScheme
    val length by androidx.compose.runtime.produceState<Long?>(null, lecture.id) { value = app.activityDurations(listOf(lecture))[lecture.id] }
    Column(Modifier.padding(top = 4.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(length?.takeIf { it > 0 }?.let { "${activityDuration(it)} recording, saved on this phone." } ?: "Saved on this phone.",
            style = MaterialTheme.typography.bodyLarge)
        val guidance = unsentGuidance(app.account != null, app.uploadCourses(lecture).isNotEmpty(), app.failedUploadCourse(lecture) != null)
        if (guidance == null) {
            Text("Sign in to send it to Rin and get notes.", style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            RinButton("Sign in", { app.accountOpen = true }, kind = RinButtonKind.Text)
        } else Text(guidance, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
    }
}

@Composable
private fun LectureHeading(title: String, date: String, folder: String, placeholder: Boolean = false, onFolder: (() -> Unit)? = null) {
    val colors = MaterialTheme.colorScheme
    Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium,
        fontWeight = FontWeight.SemiBold, color = if (placeholder) colors.onSurfaceVariant else colors.onSurface)
    // The folder is quiet text beside the date: no container, icon or arrow. Where it can be changed the whole line is the 48 dp target.
    val line = "$date · $folder"
    if (onFolder == null) Text(line, Modifier.padding(top = 6.dp), color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
    else Text(line, Modifier.fillMaxWidth().heightIn(min = 48.dp)
        .clickable(role = Role.Button, onClickLabel = "Change folder", onClick = onFolder).wrapContentHeight(Alignment.CenterVertically)
        .semantics { contentDescription = "$date. Folder: $folder. Change folder" },
        color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
}

internal fun lectureFolderName(app: MainActivity, lecture: Lecture): String = when (val folder = lecture.folder.ifBlank { lecture.unit }) {
    "", INBOX -> "Inbox"
    else -> app.libraryCourses.firstOrNull { it.id == folder }?.name ?: folder
}

internal fun lectureWork(app: MainActivity, lecture: Lecture, result: LectureContent?): LectureWork? = when {
    app.uploadingLectureId == lecture.id -> LectureWork.Uploading
    lecture.audioFailed -> LectureWork.TranscriptFailed
    !lecture.submitted && app.failedUploadCourse(lecture) != null -> LectureWork.UploadFailed
    result?.status == "failed" && result.canRetryNotes -> LectureWork.NotesFailed
    result?.status == "failed" -> LectureWork.TranscriptFailed
    lecture.submitted && result?.isComplete != true -> LectureWork.Processing
    else -> null
}

private fun retryUploadCourse(app: MainActivity, lecture: Lecture): String? =
    app.failedUploadCourse(lecture)?.takeIf { id -> app.uploadCourses(lecture).any { it.id == id } }

private fun hasManualSend(app: MainActivity, lecture: Lecture): Boolean =
    !lecture.submitted && !lecture.audioFailed && app.shortRecording?.id != lecture.id && app.uploadingLectureId != lecture.id &&
        retryUploadCourse(app, lecture) == null

private fun manualSendAction(app: MainActivity, lecture: Lecture, setMenu: (RinMenu?) -> Unit): SheetAction {
    if (app.account == null) return SheetAction("account", "Sign in to send", enabled = app.busy.isBlank()) { next -> next {
        setMenu(null)
        app.accountOpen = true
    } }
    val courses = app.uploadCourses(lecture)
    val course = courses.singleOrNull()
    val label = when {
        courses.isEmpty() -> "No course available to send"
        course != null -> "Send to ${course.name}"
        else -> "Send recording…"
    }
    return SheetAction("upload", label, enabled = app.busy.isBlank() && courses.isNotEmpty()) { next -> next {
        if (course == null) setMenu(RinMenu.SendLecture(lecture))
        else {
            setMenu(null)
            app.sendRecording(lecture, course.id)
        }
    } }
}

@Composable
private fun LectureStatus(app: MainActivity, lecture: Lecture, work: LectureWork) {
    val retry: (() -> Unit)? = when (work) {
        LectureWork.UploadFailed -> retryUploadCourse(app, lecture)?.let { course -> { app.sendRecording(lecture, course); Unit } }
        LectureWork.NotesFailed -> if (app.visible(lecture) && app.account != null) ({ app.retryNotes(lecture); Unit }) else null
        else -> null
    }
    val result = app.content[lecture.id] ?: lecture.saved
    RinLectureStatus(work, known = result != null || app.processingKnown(lecture.id), transcriptComplete = result?.transcriptComplete == true,
        hasTranscript = result?.transcript?.isNotBlank() == true, retry = retry, enabled = app.busy.isBlank(), uploadProgress = app.uploadProgress)
}

@Composable
private fun AccountView(app: MainActivity) {
    var api by rememberSaveable { mutableStateOf(app.savedApi) }
    var auth by rememberSaveable { mutableStateOf(app.savedAuth) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    val user = app.account
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text(if (user == null) "Connect to Rin" else user.name, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
        if (user != null) {
            Text("Recordings are sent to ${app.savedApi}. Signing out does not delete local audio.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            RinButton("Sign out", app::signOut, kind = RinButtonKind.Soft, enabled = app.busy.isBlank())
        } else {
            Text("Sign in to send your saved lectures and get transcripts and notes.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            RinField("Rin API URL", api, { api = it }, Modifier.fillMaxWidth(), KeyboardType.Uri)
            RinField("Sign-in server URL", auth, { auth = it }, Modifier.fillMaxWidth(), KeyboardType.Uri)
            RinField("Email", email, { email = it }, Modifier.fillMaxWidth(), KeyboardType.Email)
            RinField("Password", password, { password = it }, Modifier.fillMaxWidth(), secret = true)
            RinButton("Sign in", { app.signIn(api, auth, email, password); password = "" }, Modifier.fillMaxWidth(),
                enabled = app.busy.isBlank() && listOf(api, auth, email, password).all(String::isNotBlank))
            if (BuildConfig.DEBUG) RinButton("Use dev account (skip sign-in)", { app.devSignIn(api) }, Modifier.fillMaxWidth(),
                RinButtonKind.Soft, app.busy.isBlank() && api.isNotBlank())
        }
    }
}

@Composable
private fun SettingsView(app: MainActivity) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(22.dp)) {
        RinSettingsGroup("Recording") {
            RinSettingRow("Microphone", if (app.micKey == null) "Not chosen yet" else app.micName(), { app.openMicPicker() }) {
                RinButton("Change", { app.openMicPicker() }, kind = RinButtonKind.Text)
            }
            RinSettingRow("Process automatically", "Send each recording for notes as soon as you stop.") {
                RinSwitch(app.autoProcess, app::setAutoProcess, "Process automatically")
            }
        }
        RinSettingsGroup("Appearance") {
            Column(Modifier.fillMaxWidth().padding(vertical = 12.dp)) {
                Text("Theme", style = MaterialTheme.typography.bodyLarge)
                Spacer(Modifier.height(10.dp))
                RinSegmented(app.themeMode, app::setThemeMode, listOf("Follow phone", "Light", "Dark"), 88.dp, itemHeight = 38.dp) { i, _, ink ->
                    Text(listOf("Auto", "Light", "Dark")[i], color = ink, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                }
            }
            RinSettingRow("Haptics", "A light tick when you record and open menus.") { RinSwitch(app.haptics, app::setHaptics, "Haptics") }
        }
        if (app.account != null) RinSettingsGroup("Dictionary") {
            LaunchedEffect(app.account?.id) { app.loadCorrections() }
            if (app.corrections.isEmpty()) {
                RinSettingRow("No corrections yet", "Select a misheard word in a transcript and tap Correct.") {}
            }
            app.corrections.forEach { correction ->
                RinSettingRow("“${correction.wrong}” → “${correction.right}”", "Used in all your notes.") {
                    RinButton("Remove", { app.removeCorrection(correction) }, kind = RinButtonKind.Text, enabled = app.busy.isBlank())
                }
            }
        }
        RinSettingsGroup("Account") {
            RinSettingRow(app.account?.name ?: "Not signed in", app.account?.let { "Signed in" } ?: "Sign in to send recordings to Rin.", { app.accountOpen = true }) {
                Box(Modifier.graphicsLayer { rotationZ = 180f }) { Glyph("back", tint = MaterialTheme.colorScheme.onSurfaceVariant, size = 18.dp) }
            }
        }
        if (BuildConfig.DEBUG) RinSettingsGroup("Developer") {
            RinSettingRow("Show mic level while recording", "A pill with the live microphone and level.") {
                RinSwitch(app.showMicReadout, app::setMicReadout, "Show mic level while recording")
            }
        }
        Text("Rin ${BuildConfig.VERSION_NAME}", Modifier.padding(start = 6.dp, bottom = 24.dp), color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.labelMedium)
    }
}

internal fun date(lecture: Lecture): String = DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(lecture.createdAt))
internal fun title(lecture: Lecture, content: LectureContent?): String = content?.title?.takeIf(String::isNotBlank)
    ?: if (lecture.unit.isBlank() || lecture.unit == INBOX) "Lecture recording" else "${lecture.unit} lecture"
private fun status(lecture: Lecture, content: LectureContent?): String = when {
    content?.status == "done" -> "Notes ready"
    content?.status == "failed" -> "Processing failed"
    lecture.submitted -> ""
    else -> "Saved on device"
}
