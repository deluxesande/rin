package com.rin.notetaker

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.cancel
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.delay
import kotlinx.coroutines.Job
import kotlinx.coroutines.job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException

private const val LOCAL_FOLDER = "local:"
internal const val INBOX = "INBOX"
private const val DICTIONARY_STALE = "dictionary_stale"
/** A recording this short is most likely an accidental tap, so it asks before it is kept or sent. */
internal const val SHORT_RECORDING_MS = 3000L
private val quietSuccesses = setOf("Saved on this device.", "Upload accepted. Rin is processing the lecture.",
    "Signed out. Recordings stay on this device.")
private const val DEV_STUDENT = "00000000-0000-4000-8000-00000000a0d1"

internal class MicChoice(val key: String, val label: String, val detail: String, val info: android.media.AudioDeviceInfo?)

internal sealed interface NewNoteSession {
    data object Recording : NewNoteSession
    data class Saved(val lectureId: String) : NewNoteSession
    data object NotSaved : NewNoteSession
    data object Discarded : NewNoteSession
}

class MainActivity : ComponentActivity() {
    private val jobs = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var store: LectureStore
    private lateinit var recorder: VoiceRecorder
    private var api: RinApi? = null
    private var recordingLimit: Job? = null
    internal val libraryCourses get() = account?.courses.orEmpty() + localFolders
    internal var account by mutableStateOf<Account?>(null)
        private set
    internal var lectures by mutableStateOf(emptyList<Lecture>())
        private set
    internal var currentCourse by mutableStateOf<Course?>(null)
    internal var selected by mutableStateOf<String?>(null)
    internal var settingsOpen by mutableStateOf(false)   // the Settings page, opened from the profile menu
    internal var accountOpen by mutableStateOf(false)    // sign-in and server, opened from the profile button

    // Preferences. Each is saved the moment it changes.
    internal var themeMode by mutableIntStateOf(0)       // 0 follow the phone, 1 light, 2 dark
        private set
    internal var haptics by mutableStateOf(true)
        private set
    internal var autoProcess by mutableStateOf(true)
        private set
    internal fun setThemeMode(mode: Int) { themeMode = mode; prefs.edit().putInt("theme", mode).apply() }
    internal fun setHaptics(on: Boolean) { haptics = on; prefs.edit().putBoolean("haptics", on).apply() }
    internal fun setAutoProcess(on: Boolean) { autoProcess = on; prefs.edit().putBoolean("auto_process", on).apply() }
    internal var recordingSince by mutableStateOf<Long?>(null)
        private set
    internal var newNote by mutableStateOf<NewNoteSession?>(null)
        private set

    internal fun closeNewNote() {
        if (recordingSince == null) newNote = null
    }
    internal var uploadingLectureId by mutableStateOf<String?>(null)
        private set
    /** Fraction of the audio file actually sent so far; null whenever no upload bytes are moving. */
    internal var uploadProgress by mutableStateOf<Float?>(null)
        private set
    private val failedUploads = androidx.compose.runtime.mutableStateMapOf<String, String>()
    /** Lectures whose upload this app finished and the server accepted, so their first processing stage is known, not guessed. */
    private val acceptedUploads = mutableStateListOf<String>()
    internal fun processingKnown(lectureId: String) = lectureId in acceptedUploads
    internal var busy by mutableStateOf("")
        private set
    // One-time microphone choice. null means the tester has not picked yet, so the first recording asks.
    internal var micKey by mutableStateOf<String?>(null)
        private set
    internal var micPickerOpen by mutableStateOf(false)
        private set
    private var startAfterPick = false
    private var recordingFolder = ""
    // Debug-only tester aid, off unless switched on in Account: a pill with the live mic name and level while recording.
    internal var showMicReadout by mutableStateOf(false)
        private set
    internal fun setMicReadout(on: Boolean) {
        showMicReadout = on
        prefs.edit().putBoolean("mic_readout", on).apply()
    }
    @Volatile private var lastPeak = 0
    private var meterJob: Job? = null

    internal fun micChoices(): List<MicChoice> {
        val audio = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
        val usable = setOf(android.media.AudioDeviceInfo.TYPE_BUILTIN_MIC, android.media.AudioDeviceInfo.TYPE_WIRED_HEADSET,
            android.media.AudioDeviceInfo.TYPE_USB_DEVICE, android.media.AudioDeviceInfo.TYPE_USB_HEADSET,
            android.media.AudioDeviceInfo.TYPE_BLUETOOTH_SCO, android.media.AudioDeviceInfo.TYPE_BLE_HEADSET)
        val devices = audio.getDevices(android.media.AudioManager.GET_DEVICES_INPUTS).filter { it.type in usable }.map {
            val kind = when (it.type) {
                android.media.AudioDeviceInfo.TYPE_BUILTIN_MIC -> "Built-in microphone"
                android.media.AudioDeviceInfo.TYPE_WIRED_HEADSET -> "Wired headset"
                android.media.AudioDeviceInfo.TYPE_USB_DEVICE, android.media.AudioDeviceInfo.TYPE_USB_HEADSET -> "USB microphone"
                else -> "Bluetooth microphone"
            }
            MicChoice("${it.type}|${it.address}|${it.productName}", kind, it.productName?.toString().orEmpty(), it)
        }
        return listOf(MicChoice("auto", "Automatic", "Let Android choose", null)) + devices
    }

    internal fun micName(): String = micChoices().firstOrNull { it.key == micKey }?.label ?: "Automatic"

    internal fun openMicPicker(startAfter: Boolean = false) {
        startAfterPick = startAfter
        micPickerOpen = true
    }

    internal fun dismissMicPicker() {
        micPickerOpen = false
        startAfterPick = false
    }

    internal fun chooseMic(key: String) {
        micKey = key
        prefs.edit().putString("mic_key", key).apply()
        micPickerOpen = false
        if (startAfterPick) { startAfterPick = false; startRecording() }
    }

    internal var toast by mutableStateOf<RinToast?>(null)
        private set
    private var toastSeq = 0L
    // Older call sites still assign text here. Successes become a wordless check; anything else is an error toast.
    internal var message: String
        get() = ""
        set(value) {
            if (value.isBlank()) return
            if (value in quietSuccesses) showToast(ToastKind.Success) else showToast(ToastKind.Error, value)
        }

    internal fun showToast(kind: ToastKind, text: String? = null, action: String? = null, onAction: (() -> Unit)? = null) {
        toast = RinToast(++toastSeq, kind, text, action, onAction)
    }

    internal fun dismissToast(id: Long) {
        if (toast?.id == id) toast = null
    }

    internal val localFolders = mutableStateListOf<Course>()
    private val folderTintIndex = mutableMapOf<String, Int>()
    internal fun folderTint(course: Course): Int? = folderTintIndex[course.id]
    internal fun isLocalFolder(course: Course) = course.id.startsWith(LOCAL_FOLDER)
    internal var content by mutableStateOf<Map<String, LectureContent>>(emptyMap())
        private set

    /** Revision data for Home: per-course topics and papers. Null until signed in and loaded. */
    internal var home by mutableStateOf<HomeData?>(null)
        private set
    internal var homeLoading by mutableStateOf(false)
        private set
    internal var homeFailed by mutableStateOf(false)
        private set
    private var homeOwner = ""

    /** One call pair per course (there is no cross-course endpoint), a few at a time, cached for two minutes. */
    internal fun loadHome(force: Boolean = false) {
        val client = api ?: run { home = null; homeFailed = false; return }
        val owner = owner()
        val units = account?.courses.orEmpty().filter { it.id != INBOX }
        // A partial result is never treated as fresh, so the next visit retries the courses that failed.
        val fresh = home?.let { !it.partial && homeOwner == owner && android.os.SystemClock.elapsedRealtime() - it.loadedAt < 120_000 } == true
        if (homeLoading || (!force && fresh)) return
        homeLoading = true
        jobs.launch {
            try {
                val gate = Semaphore(4)
                val loaded = withContext(Dispatchers.IO) {
                    units.map { unit -> async { gate.withPermit { runCatching { UnitRevision(unit.id, client.topics(unit.id), client.papers(unit.id)) }.getOrNull() } } }.awaitAll()
                }
                if (api !== client) return@launch
                val ok = loaded.filterNotNull()
                homeFailed = units.isNotEmpty() && ok.isEmpty()
                if (!homeFailed) {
                    home = HomeData(ok, android.os.SystemClock.elapsedRealtime(), partial = ok.size < units.size)
                    homeOwner = owner
                }
            } finally {
                homeLoading = false
            }
        }
    }

    internal var openTopic by mutableStateOf<RankedTopic?>(null)
        private set
    internal var topicDetail by mutableStateOf<TopicDetail?>(null)
        private set
    internal var topicFailed by mutableStateOf(false)
        private set

    internal fun showTopic(ranked: RankedTopic) {
        val client = api ?: return
        openTopic = ranked
        topicDetail = null
        topicFailed = false
        jobs.launch {
            val detail = runCatching { withContext(Dispatchers.IO) { client.topicDetail(ranked.topic.id) } }.getOrNull()
            if (openTopic?.topic?.id != ranked.topic.id) return@launch
            if (detail == null) topicFailed = true else topicDetail = detail
        }
    }

    internal fun closeTopic() { openTopic = null; topicDetail = null; topicFailed = false }

    internal var openPaper by mutableStateOf<PaperRow?>(null)
        private set
    internal var paperQuestions by mutableStateOf<List<TopicQuestion>?>(null)
        private set
    internal var paperQuestionsFailed by mutableStateOf(false)
        private set
    private var paperQuestionsRequest: Job? = null

    internal fun showPaper(paper: PaperRow) {
        val client = api ?: return
        if (paperState(paper.status) != PaperState.Ready) return
        closePaper()
        openPaper = paper
        paperQuestionsRequest = jobs.launch {
            try {
                paperQuestions = withContext(Dispatchers.IO) { client.paperQuestions(paper.id) }
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                paperQuestionsFailed = true
            }
        }
    }

    internal suspend fun loadPaperSource(paperId: String, page: Int, questionId: String? = null): PaperSourcePage? {
        val client = checkNotNull(api)
        return withContext(Dispatchers.IO) { client.paperSourcePage(paperId, page, questionId) }
    }

    internal fun closePaper() {
        paperQuestionsRequest?.cancel()
        openPaper = null
        paperQuestions = null
        paperQuestionsFailed = false
    }

    // ---- Adding a past paper ----

    internal sealed interface PaperAdd {
        data object Form : PaperAdd
        data class Sending(val unit: String, val name: String, val fraction: Float?) : PaperAdd
        data class Sent(val unit: String, val name: String, val paper: PaperRow, val jobId: String, val follow: Boolean) : PaperAdd
        data class Failed(val unit: String, val name: String, val problem: PaperProblem) : PaperAdd
    }

    /** A chosen PDF copied into the app's cache, with the ticket once the server has registered it. */
    private class PendingPaper(val unit: String, val year: Int, val name: String, val file: File, var ticket: RinApi.UploadTicket? = null)

    internal var paperAddOpen by mutableStateOf(false)
        private set
    internal var paperAdd by mutableStateOf<PaperAdd>(PaperAdd.Form)
        private set
    private var pendingPaper: PendingPaper? = null
    private var followPaperUpload = false
    private var pendingUnit = ""
    private var pendingYear = 0

    private val pickPaper = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) startPaperUpload(pendingUnit, pendingYear, uri)
    }

    internal fun openAddPaper() {
        if (paperAdd is PaperAdd.Sending) { paperAddOpen = true; return }
        paperAdd = PaperAdd.Form
        paperAddOpen = true
    }

    /** Closing never cancels an upload in progress; the result still arrives as a message. */
    internal fun closeAddPaper() {
        paperAddOpen = false
        followPaperUpload = false
        if (paperAdd !is PaperAdd.Sending) { paperAdd = PaperAdd.Form; discardPending() }
    }

    internal fun backToPaperForm() { discardPending(); paperAdd = PaperAdd.Form }

    private fun discardPending() { pendingPaper?.file?.delete(); pendingPaper = null }

    /** Opens the system document picker for a PDF; the course and year are kept until the file comes back. */
    internal fun choosePaper(unit: String, year: Int) {
        pendingUnit = unit
        pendingYear = year
        pickPaper.launch(arrayOf("application/pdf"))
    }

    /** Copies the PDF into the cache (checking name, size and signature), then registers, uploads and queues it. */
    internal fun startPaperUpload(unit: String, year: Int, uri: android.net.Uri) {
        val client = api ?: return
        if (paperAdd is PaperAdd.Sending) return
        // The picker's result can arrive after the process was recreated, when the remembered course is gone.
        if (unit.isBlank()) { backToPaperForm(); message = "Choose the course again, then pick the file."; return }
        val name = displayName(uri)
        followPaperUpload = paperAddOpen
        paperAdd = PaperAdd.Sending(unit, name, null)
        jobs.launch {
            discardPending()
            val pending = try {
                withContext(Dispatchers.IO) { copyPdf(uri, unit, year, name) }
            } catch (error: PaperException) {
                paperAdd = PaperAdd.Failed(unit, name, error.problem)
                return@launch
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                paperAdd = PaperAdd.Failed(unit, name, PaperProblem.Upload)
                return@launch
            }
            pendingPaper = pending
            sendPaper(client, pending)
        }
    }

    internal fun retryPaper() {
        val client = api ?: return
        val pending = pendingPaper ?: return backToPaperForm()
        if (paperAdd is PaperAdd.Sending) return
        val ticket = pending.ticket
        if (!pending.file.isFile && ticket != null) {
            closeAddPaper()
            recoverPaper(PaperRow(ticket.paperId, pending.year, pending.name, "uploading", canRetry = true))
            return
        }
        jobs.launch { sendPaper(client, pending) }
    }

    internal var recoveringPaperId by mutableStateOf<String?>(null)
        private set
    internal var paperToReselect by mutableStateOf<PaperRow?>(null)
        private set
    private var requestedPaper: PaperRow? = null
    private val pickReplacementPdf = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val paper = requestedPaper
        requestedPaper = null
        if (uri != null && paper != null) recoverPaper(paper, uri)
    }

    internal fun chooseReplacementPdf() {
        requestedPaper = paperToReselect ?: return
        dismissPaperReselect()
        pickReplacementPdf.launch(arrayOf("application/pdf"))
    }

    internal fun dismissPaperReselect() { paperToReselect = null }

    internal fun recoverPaper(paper: PaperRow, uri: android.net.Uri? = null) {
        val client = api ?: return
        if (!offersPaperRetry(paper) || recoveringPaperId != null) return
        recoveringPaperId = paper.id
        jobs.launch {
            try {
                val needsFile = withContext(Dispatchers.IO) {
                    val retry = client.retryPaper(paper.id)
                    val ticket = retry.ticket ?: return@withContext false
                    if (uri == null) return@withContext true
                    val replacement = copyPdf(uri, "", paper.year, displayName(uri)).file
                    try {
                        client.uploadPaper(ticket, replacement)
                        client.confirmUploaded(retry.jobId)
                    } finally {
                        replacement.delete()
                    }
                    false
                }
                if (api !== client) return@launch
                if (needsFile) paperToReselect = paper else {
                    showToast(ToastKind.Success)
                    loadHome(force = true)
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: PaperException) {
                if (api === client) message = paperFailureCopy(error.problem).heading
            } catch (_: Exception) {
                if (api === client) message = "Couldn’t retry this paper. Check your connection and try again."
            } finally {
                recoveringPaperId = null
            }
        }
    }

    private suspend fun sendPaper(client: RinApi, pending: PendingPaper) {
        paperAdd = PaperAdd.Sending(pending.unit, pending.name, null)
        var stage = PaperProblem.Register
        try {
            withContext(Dispatchers.IO) {
                val registered = pending.ticket
                val ticket = if (registered == null) {
                    client.createPaper(pending.unit, pending.year, pending.name).also { pending.ticket = it }
                } else {
                    stage = PaperProblem.Upload
                    val retry = client.retryPaper(registered.paperId)
                    check(retry.jobId == registered.jobId)
                    retry.ticket ?: return@withContext
                }
                stage = PaperProblem.Upload
                client.uploadPaper(ticket, pending.file) { sent ->
                    jobs.launch { (paperAdd as? PaperAdd.Sending)?.let { paperAdd = it.copy(fraction = displayedUploadFraction(sent)) } }
                }
                client.confirmUploaded(ticket.jobId)
            }
            discardPending()
            val ticket = checkNotNull(pending.ticket)
            paperAdd = PaperAdd.Sent(pending.unit, pending.name, PaperRow(ticket.paperId, pending.year, pending.name, "done"),
                ticket.jobId, followPaperUpload)
            showToast(ToastKind.Success)
            loadHome(force = true)
        } catch (error: CancellationException) {
            throw error
        } catch (_: Exception) {
            paperAdd = PaperAdd.Failed(pending.unit, pending.name, stage)
        }
    }

    internal suspend fun followPaper(sent: PaperAdd.Sent): String? {
        val client = api ?: return null
        if (!sent.follow) return null
        val until = android.os.SystemClock.elapsedRealtime() + PAPER_POLL_LIMIT_MS
        while (paperAddOpen && paperAdd === sent && android.os.SystemClock.elapsedRealtime() < until) {
            val status = try {
                withContext(Dispatchers.IO) { client.paperJobStatus(sent.jobId) }
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                null
            }
            if (status == "done" && lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED) &&
                paperAddOpen && paperAdd === sent && api === client) {
                closeAddPaper()
                showPaper(sent.paper)
                return status
            }
            if (status == "failed") { loadHome(force = true); return status }
            delay(PAPER_POLL_MS)
        }
        return null
    }

    private fun displayName(uri: android.net.Uri): String = runCatching {
        contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        }
    }.getOrNull() ?: uri.lastPathSegment?.substringAfterLast('/').orEmpty()

    private fun copyPdf(uri: android.net.Uri, unit: String, year: Int, name: String): PendingPaper {
        if (!isPdfName(name)) throw PaperException(PaperProblem.NotPdf)
        val target = File(cacheDir, "paper-${System.nanoTime()}.pdf")
        try {
            val stream = contentResolver.openInputStream(uri) ?: throw PaperException(PaperProblem.Upload)
            stream.use { input ->
                val head = ByteArray(5)
                var read = 0
                while (read < head.size) { val n = input.read(head, read, head.size - read); if (n < 0) break; read += n }
                if (!hasPdfSignature(head.copyOf(read))) throw PaperException(PaperProblem.NotPdf)
                target.outputStream().use { out ->
                    out.write(head, 0, read)
                    var total = read.toLong()
                    val buffer = ByteArray(32 * 1024)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        total += n
                        if (total > MAX_PAPER_BYTES) throw PaperException(PaperProblem.TooLarge)
                        out.write(buffer, 0, n)
                    }
                }
            }
            return PendingPaper(unit, year, name, target)
        } catch (error: Exception) {
            target.delete()
            throw error
        }
    }

    /** Creates a course (a folder with a unit behind it) and refreshes the account so it appears as a folder. */
    internal fun addCourse(code: String, name: String, onCreated: (String) -> Unit) = task("Creating course") {
        val client = api ?: error("Sign in to add a course.")
        val id = code.trim()
        withContext(Dispatchers.IO) { client.ensureUnit(id, name.trim()) }
        val updated = withContext(Dispatchers.IO) { client.account() }
        account = updated
        loadHome(force = true)
        onCreated(updated.courses.firstOrNull { it.id.equals(id, ignoreCase = true) }?.id ?: id)
    }
    private var previews by mutableStateOf<Map<String, LectureContent>>(emptyMap())
    internal val libraryContent get() = previews + content
    internal var papersListView by mutableStateOf(false)
        private set

    internal fun setPapersLayout(list: Boolean) {
        papersListView = list
        prefs.edit().putBoolean("papers_list", list).apply()
    }

    private val prefs by lazy { getSharedPreferences("server", MODE_PRIVATE) }
    internal val savedApi get() = prefs.getString("api", if (BuildConfig.DEBUG) "http://127.0.0.1:8000" else "").orEmpty()
    internal val savedAuth get() = prefs.getString("auth", if (BuildConfig.DEBUG) "http://127.0.0.1:3000" else "").orEmpty()
    private val mic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        if (allowed) startRecording() else message = "Microphone access is needed to record. You can allow it in Android Settings."
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = LectureStore(this)
        recorder = VoiceRecorder(this, store)
        micKey = prefs.getString("mic_key", null)
        showMicReadout = prefs.getBoolean("mic_readout", false)
        papersListView = prefs.getBoolean("papers_list", false)
        themeMode = prefs.getInt("theme", 0)
        haptics = prefs.getBoolean("haptics", true)
        autoProcess = prefs.getBoolean("auto_process", true)
        store.purgeAllTrashed()
        lectures = store.list()
        content = savedContent()
        loadFolders()
        enableEdgeToEdge()
        setContent { RinScreen(this) }
    }

    fun startRecording() {
        if (recordingSince != null || busy.isNotEmpty()) return
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            mic.launch(Manifest.permission.RECORD_AUDIO)
            return
        }
        if (micKey == null) { openMicPicker(startAfter = true); return }
        message = ""
        runCatching {
            val device = micChoices().firstOrNull { it.key == micKey }?.info
            recordingFolder = currentCourse?.takeIf(::isLocalFolder)?.id.orEmpty()
            recorder.start(currentCourse?.takeUnless(::isLocalFolder)?.id.orEmpty(), owner(), device) { error ->
                stopRecording(send = !error)
                if (error) message = "The microphone was interrupted. Check whether the recording was saved."
            }
            recordingSince = SystemClock.elapsedRealtime()
            newNote = NewNoteSession.Recording
            // One reader of the recorder's peak meter: it resets on every read, so the orb and the debug readout share this.
            meterJob?.cancel()
            meterJob = jobs.launch { while (true) { lastPeak = recorder.peakAmplitude(); delay(33) } }
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            recordingLimit = jobs.launch {
                delay(25 * 60 * 1000L)
                stopRecording()
            }
        }.onFailure { message = "Could not start the microphone. Check privacy settings and try again." }
    }

    internal fun recordingAmplitude(): Int = lastPeak

    internal var shortRecording by mutableStateOf<Lecture?>(null)
        private set

    /** Keeps a short recording: sent like any other if processing is on, otherwise it stays on the phone. */
    internal fun keepShortRecording() {
        val lecture = shortRecording ?: return
        shortRecording = null
        if (api != null && autoProcess) sendRecording(lecture, lecture.unit.ifBlank { INBOX })
    }

    internal fun discardShortRecording() {
        val lecture = shortRecording ?: return
        shortRecording = null
        runCatching { store.deletePermanently(lecture.id) }
        lectures = store.list()
        newNote = if (lectures.any { it.id == lecture.id }) NewNoteSession.Saved(lecture.id) else NewNoteSession.Discarded
        message = "Recording discarded."
    }

    fun stopRecording(send: Boolean = true) {
        val since = recordingSince ?: return
        val heldMs = SystemClock.elapsedRealtime() - since
        recordingSince = null
        recordingLimit?.cancel()
        recordingLimit = null
        meterJob?.cancel()
        lastPeak = 0
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val saved = runCatching { recorder.stop() }
        lectures = store.list()
        var lecture = saved.getOrNull()
        if (lecture == null) {
            newNote = NewNoteSession.NotSaved
            message = "The recording could not be finalized. Try recording again."
            return
        }
        message = "Saved on this device."
        // Started inside a folder: it is filed there. Otherwise it goes to the Inbox, to be sorted whenever the student likes.
        if (recordingFolder.isNotBlank()) {
            lecture = lecture.copy(folder = recordingFolder).also(store::save)
            lectures = store.list()
        }
        newNote = NewNoteSession.Saved(lecture.id)
        // An accidental tap is not a lecture: the student decides before it is kept or sent.
        if (send && heldMs < SHORT_RECORDING_MS) { shortRecording = lecture; return }
        // Processing never waits on a choice: send straight away, to the folder's course or to the Inbox.
        if (send && api != null && autoProcess) sendRecording(lecture, lecture.unit.ifBlank { INBOX })
    }

    fun signIn(apiAddress: String, authAddress: String, email: String, password: String) = task("Signing in") {
        val client = RinApi(apiAddress, authAddress)
        val user = withContext(Dispatchers.IO) { client.signIn(email.trim(), password) }
        api = client
        account = user
        prefs.edit().putString("api", apiAddress.trim()).putString("auth", authAddress.trim()).apply()
        accountOpen = false
        loadPreviews(client)
        loadHome(force = true)
        if (prefs.getBoolean(DICTIONARY_STALE, false)) refreshSavedNotes()
    }

    /** Debug builds only: pair with python-backend/compose.android-dev.yaml. */
    /** Re-fetches account profile and course list from the server. Called by pull-to-refresh. */
    internal fun refreshAccount() = task("Refreshing") {
        val client = api ?: return@task
        val updated = runCatching { withContext(Dispatchers.IO) { client.account() } }.getOrElse { showToast(ToastKind.Error, "Could not refresh"); return@task }
        account = updated
        loadPreviews(client)
        loadHome(force = true)
    }

    fun devSignIn(apiAddress: String) = task("Connecting") {
        check(BuildConfig.DEBUG) { "Dev accounts exist only in debug builds." }
        val client = RinApi(apiAddress, apiAddress, DEV_STUDENT)
        val user = withContext(Dispatchers.IO) { client.devAccount() }
        api = client
        account = user
        prefs.edit().putString("api", apiAddress.trim()).apply()
        accountOpen = false
        loadPreviews(client)
        loadHome(force = true)
    }

    private suspend fun loadPreviews(client: RinApi) {
        val owner = owner()
        val mine = lectures.filter { it.submitted && it.owner == owner && it.remoteId.isNotBlank() }
        if (mine.isEmpty()) { previews = emptyMap(); return }
        val server = withContext(Dispatchers.IO) { client.transcriptPreviews() }
        // A finished note the server no longer has was deleted elsewhere, so it goes from this phone too.
        val gone = mine.filter { it.saved != null && it.remoteId !in server }
        if (gone.isNotEmpty()) {
            val ids = gone.map { it.id }.toSet()
            withContext(Dispatchers.IO) { gone.forEach { store.deletePermanently(it.id) } }
            lectures = store.list()
            content = content - ids
        }
        // Finished notes are already on the phone; only unfinished lectures take their status from the server.
        previews = mine.filter { it.saved == null }.mapNotNull { lecture -> server[lecture.remoteId]?.let { lecture.id to it } }.toMap()
        fetchMissingNotes(client, mine.filter { it.saved == null })
        // A pull refresh can see a retry or a finished note from another device.
        content = content.filterNot { (id, item) -> previews[id]?.let { it.status != item.status } == true }
    }

    private fun loadFolders() {
        val saved = runCatching { org.json.JSONArray(prefs.getString("folders", "[]")) }.getOrDefault(org.json.JSONArray())
        for (i in 0 until saved.length()) saved.optJSONObject(i)?.let {
            val folder = Course(it.getString("id"), it.getString("name"))
            localFolders += folder
            folderTintIndex[folder.id] = it.optInt("tint")
        }
    }

    private fun saveFolders() {
        val out = org.json.JSONArray()
        localFolders.forEach { out.put(org.json.JSONObject().put("id", it.id).put("name", it.name).put("tint", folderTintIndex[it.id] ?: 0)) }
        prefs.edit().putString("folders", out.toString()).apply()
    }

    internal fun createFolder(name: String, tint: Int) {
        val folder = Course("$LOCAL_FOLDER${java.util.UUID.randomUUID()}", name)
        localFolders += folder
        folderTintIndex[folder.id] = tint
        saveFolders()
        showToast(ToastKind.Success)
    }

    internal fun renameFolder(course: Course, name: String, tint: Int) {
        val at = localFolders.indexOfFirst { it.id == course.id }
        if (at >= 0) { localFolders[at] = course.copy(name = name); folderTintIndex[course.id] = tint; saveFolders() }
        if (currentCourse?.id == course.id) currentCourse = localFolders.getOrNull(at) ?: currentCourse
        showToast(ToastKind.Success)
    }

    internal fun folderLectures(course: Course) = lectures.filter { it.folder.ifBlank { it.unit } == course.id }

    internal fun deleteFolder(course: Course) = task("Deleting folder") {
        if (!isLocalFolder(course) || localFolders.none { it.id == course.id }) return@task
        val items = folderLectures(course)
        if (items.any { !visible(it) }) {
            showToast(ToastKind.Error, "This folder contains notes from another account. Move or delete those notes from that account first.")
            return@task
        }
        deletePermanently(items)
        localFolders.removeAll { it.id == course.id }
        folderTintIndex.remove(course.id)
        saveFolders()
        if (currentCourse?.id == course.id) currentCourse = null
        showToast(ToastKind.Success)
    }

    private suspend fun deletePermanently(items: List<Lecture>) {
        val uploaded = items.filter { it.remoteId.isNotBlank() }
        if (uploaded.isNotEmpty()) {
            val client = api ?: error("Sign in to delete uploaded notes.")
            val owner = owner()
            check(uploaded.all { it.owner == owner }) { "Sign in to the original account and server to delete these notes." }
            try {
                withContext(Dispatchers.IO) { client.deleteTranscripts(uploaded.map { it.remoteId }) }
            } catch (error: IOException) {
                throw IllegalStateException("Server deletion couldn’t be confirmed. All recordings are still on this phone.", error)
            }
        }
        try {
            withContext(Dispatchers.IO) { items.forEach { store.deletePermanently(it.id) } }
        } catch (error: IOException) {
            throw IllegalStateException("Could not finish deleting from this phone. Try again.", error)
        }
        val ids = items.map { it.id }.toSet()
        content = content - ids
        previews = previews - ids
        if (selected in ids) selected = null
    }

    internal fun deleteLecture(lecture: Lecture) {
        if (busy.isNotBlank() || recordingSince != null) return
        val current = lectures.firstOrNull { it.id == lecture.id && visible(it) } ?: return
        if (current.remoteId.isNotBlank()) {
            task("Deleting note") {
                deletePermanently(listOf(current))
                showToast(ToastKind.Success)
            }
            return
        }
        store.trash(lecture.id)
        lectures = store.list()
        if (selected == lecture.id) selected = null
        showToast(ToastKind.Undo, "Deleted", "Undo") {
            store.restore(lecture.id)
            lectures = store.list()
        }
        jobs.launch {
            delay(5600)
            store.purge(lecture.id)
        }
    }

    internal fun moveLecture(lecture: Lecture, course: Course): Boolean {
        val current = lectures.firstOrNull { it.id == lecture.id && visible(it) } ?: return false
        if (course !in libraryCourses || busy == "Deleting folder" || busy == "Deleting note") return false
        if (busy == "Uploading") {
            showToast(ToastKind.Error, "Wait for the upload to finish before moving this note.")
            return false
        }
        // Once a server lecture exists, keep its course and change only the filing on this phone.
        val unit = if (!isLocalFolder(course) && !current.submitted && current.remoteId.isBlank()) course.id else current.unit
        val updated = current.copy(folder = course.id, unit = unit)
        try {
            store.save(updated)
        } catch (_: IOException) {
            showToast(ToastKind.Error, "Could not move this note. Try again.")
            return false
        }
        lectures = store.list()
        showToast(ToastKind.Success)
        return true
    }

    /** Polls until the lecture is processed, so notes appear on their own. A check mark marks it done. */
    private val watching = mutableMapOf<String, Job>()

    private fun watch(lecture: Lecture) {
        val client = api ?: return
        if (lecture.id in watching) return
        watching[lecture.id] = jobs.launch {
            try {
                repeat(60) {
                    delay(4000)
                    if (api !== client || lectures.none { it.id == lecture.id }) return@launch
                    val result = runCatching { withContext(Dispatchers.IO) { client.content(lecture.remoteId) } }.getOrNull() ?: return@repeat
                    if (api !== client || lectures.none { it.id == lecture.id }) return@launch
                    content = content + (lecture.id to result)
                    remember(lecture.id, result)
                    if (result.isComplete || result.status == "failed") {
                        showToast(if (result.status == "done") ToastKind.Success else ToastKind.Error, if (result.status == "failed") "Processing failed" else null)
                        return@launch
                    }
                }
            } finally {
                watching.remove(lecture.id, coroutineContext.job)
            }
        }
    }

    fun signOut() {
        if (busy.isNotBlank()) return
        api = null
        account = null
        home = null
        homeFailed = false
        closeTopic()
        closePaper()
        closeAddPaper()
        dismissPaperReselect()
        requestedPaper = null
        currentCourse = null
        selected = null
        content = savedContent()
        previews = emptyMap()
        corrections = emptyList()
        accountOpen = false
        message = "Signed out. Recordings stay on this device."
    }

    internal fun openLecture(lecture: Lecture) {
        selected = lecture.id
        // Fetched again whenever the phone has no saved copy, so corrections reach notes saved before they were made.
        val saved = lectures.firstOrNull { it.id == lecture.id }?.saved
        if (lecture.submitted && owner() == lecture.owner && saved?.isComplete != true) {
            refresh(lecture)
            if (content[lecture.id]?.isComplete != true) watch(lecture)
        }
    }

    internal fun uploadCourses(lecture: Lecture): List<Course> {
        if (lecture.submitted || lecture.audioFailed || !visible(lecture) || shortRecording?.id == lecture.id) return emptyList()
        val courses = account?.courses ?: return emptyList()
        return when (lecture.unit) {
            "" -> courses
            INBOX -> listOf(Course(INBOX, "Inbox"))
            else -> listOf(courses.firstOrNull { it.id == lecture.unit } ?: Course(lecture.unit, lecture.unit))
        }
    }

    internal fun failedUploadCourse(lecture: Lecture): String? = failedUploads[lecture.id]

    internal fun sendRecording(lecture: Lecture, course: String) = task("Uploading") {
        val current = lectures.firstOrNull { it.id == lecture.id && !it.submitted && !it.audioFailed } ?: return@task
        if (shortRecording?.id == lecture.id) return@task
        uploadingLectureId = lecture.id
        val client = api ?: error("Sign in to send the recording.")
        val owner = owner()
        require(current.owner.isBlank() || current.owner == owner) { "Sign in to the original account and server to send this recording." }
        require(current.unit.isBlank() || current.unit == course) { "This recording already belongs to a different course." }
        var updated = current.copy(owner = owner, unit = course)
        try {
            withContext(Dispatchers.IO) {
                store.save(updated)
                if (course == INBOX) client.ensureUnit(INBOX, "Inbox")
                if (updated.remoteId.isBlank()) {
                    updated = updated.copy(remoteId = client.createLecture(course))
                    store.save(updated)
                }
                client.sendLecture(updated.remoteId, store.audio(updated.id)) { sent ->
                    // Called on the IO thread; state is written on main, and never after this upload has ended.
                    jobs.launch { if (uploadingLectureId == lecture.id) uploadProgress = displayedUploadFraction(sent) }
                }
                updated = updated.copy(submitted = true)
                store.save(updated)
            }
        } catch (error: CancellationException) {
            throw error
        } catch (error: AudioProcessingFailed) {
            failedUploads.remove(lecture.id)
            withContext(Dispatchers.IO) { store.save(updated.copy(audioFailed = true)) }
            throw error
        } catch (error: Exception) {
            failedUploads[lecture.id] = course
            throw error
        }
        failedUploads.remove(lecture.id)
        if (lecture.id !in acceptedUploads) acceptedUploads += lecture.id
        if (course == INBOX) account = account?.let { user -> if (user.courses.any { it.id == INBOX }) user else user.copy(courses = user.courses + Course(INBOX, "Inbox")) }
        message = "Upload accepted. Rin is processing the lecture."
        watch(updated)
    }

    internal fun refresh(lecture: Lecture) = task("Checking for notes") {
        val client = api ?: error("Sign in to check the lecture.")
        require(lecture.owner == owner()) { "Sign in to the original account and server to check this lecture." }
        val result = withContext(Dispatchers.IO) { client.content(lecture.remoteId) }
        content = content + (lecture.id to result)
        remember(lecture.id, result)
    }

    internal fun retryNotes(lecture: Lecture) = task("Retrying notes") {
        val client = api ?: return@task
        val result = content[lecture.id] ?: return@task
        if (lecture.owner != owner() || !result.canRetryNotes) return@task
        // A poll started before /finish can still return the previous failure.
        watching.remove(lecture.id)?.cancel()
        content = content + (lecture.id to result.copy(status = "queued", canRetryNotes = false))
        try {
            withContext(Dispatchers.IO) { client.finishLecture(lecture.remoteId) }
        } catch (error: Exception) {
            content = content + (lecture.id to result)
            throw error
        }
        watch(lecture)
    }

    internal suspend fun activityDurations(items: List<Lecture>): Map<String, Long?> = withContext(Dispatchers.IO) {
        items.associate { it.id to store.durationMs(it.id) }
    }

    internal suspend fun activityContent(lecture: Lecture): LectureContent? {
        val client = api ?: return null
        if (!lecture.submitted || lecture.owner != owner()) return null
        lectures.firstOrNull { it.id == lecture.id }?.saved?.takeIf { it.isComplete }?.let { return it }
        val result = withContext(Dispatchers.IO) {
            runCatching { client.content(lecture.remoteId) }.getOrNull()
        }
        val fresh = result.takeIf { api === client && lecture.owner == owner() } ?: return null
        content = content + (lecture.id to fresh)
        remember(lecture.id, fresh)
        return fresh
    }

    private fun savedContent() = lectures.mapNotNull { lecture -> lecture.saved?.let { lecture.id to it } }.toMap()

    /** A finished note is written to the phone, so it is never fetched from the server again. */
    private fun remember(id: String, result: LectureContent) {
        if (!result.isComplete) return
        val current = lectures.firstOrNull { it.id == id } ?: return
        val updated = current.copy(saved = result)
        runCatching { store.save(updated) }.onSuccess { lectures = lectures.map { if (it.id == id) updated else it } }
    }

    internal fun visible(lecture: Lecture) = lecture.owner.isBlank() || lecture.owner == owner()

    internal var corrections by mutableStateOf(emptyList<Correction>())
        private set

    internal fun loadCorrections() = task("Loading dictionary") {
        val client = api ?: return@task
        corrections = withContext(Dispatchers.IO) { client.corrections() }
    }

    internal fun saveCorrection(wrong: String, right: String) = task("Saving correction") {
        val client = api ?: error("Sign in to save corrections.")
        val saved = withContext(Dispatchers.IO) { client.addCorrection(wrong.trim(), right.trim()) }
        corrections = corrections.filterNot { it.id == saved.id || it.wrong.equals(saved.wrong, ignoreCase = true) } + saved
        dictionaryChanged()
        showToast(ToastKind.Success)
    }

    internal fun removeCorrection(correction: Correction) = task("Removing correction") {
        val client = api ?: error("Sign in to remove corrections.")
        withContext(Dispatchers.IO) { client.deleteCorrection(correction.id) }
        corrections = corrections - correction
        dictionaryChanged()
        showToast(ToastKind.Success)
    }

    /** A lecture with no saved copy is fetched once, so its card shows its notes. A finished note is then saved and never fetched again. */
    private fun fetchMissingNotes(client: RinApi, pending: List<Lecture>) {
        if (pending.isEmpty()) return
        jobs.launch {
            for (lecture in pending) {
                val previous = content[lecture.id]
                val result = runCatching { withContext(Dispatchers.IO) { client.content(lecture.remoteId) } }.getOrNull() ?: continue
                if (api !== client) return@launch
                if (content[lecture.id] !== previous) continue
                content = content + (lecture.id to result)
                remember(lecture.id, result)
            }
        }
    }

    /** A correction changed how notes read, so every saved note is fetched again and replaced in place. Cards keep their text meanwhile. */
    private fun dictionaryChanged() {
        prefs.edit().putBoolean(DICTIONARY_STALE, true).apply()
        refreshSavedNotes()
    }

    /** Runs now when signed in, or at the next sign-in. The flag stays set until every saved note has been fetched. */
    private fun refreshSavedNotes() {
        val client = api ?: return
        val owner = owner()
        val targets = lectures.filter { it.saved != null && it.owner == owner && it.remoteId.isNotBlank() }
        if (targets.isEmpty()) { prefs.edit().putBoolean(DICTIONARY_STALE, false).apply(); return }
        jobs.launch {
            for (lecture in targets) {
                val result = runCatching { withContext(Dispatchers.IO) { client.content(lecture.remoteId) } }.getOrNull() ?: return@launch
                if (api !== client) return@launch
                content = content + (lecture.id to result)
                remember(lecture.id, result)
            }
            prefs.edit().putBoolean(DICTIONARY_STALE, false).apply()
        }
    }

    private fun owner(): String = account?.let { "${api?.identity}|${it.id}" }.orEmpty()

    private fun task(label: String, action: suspend () -> Unit) {
        if (busy.isNotBlank() || recordingSince != null) return
        busy = label
        message = ""
        jobs.launch {
            try {
                action()
            } catch (error: CancellationException) {
                throw error
            } catch (error: IOException) {
                message = "Could not reach the server or complete the transfer. Check the connection and try again."
            } catch (error: IllegalArgumentException) {
                message = error.message ?: "Check your settings and try again."
            } catch (error: IllegalStateException) {
                message = error.message ?: "Could not complete this action. Try again."
            } catch (_: Exception) {
                message = "Could not complete this action. Check the server settings and try again."
            } finally {
                lectures = store.list()
                uploadingLectureId = null
                uploadProgress = null
                busy = ""
            }
        }
    }

    override fun onStop() {
        // A foreground-only recorder cannot continue capturing after the app is hidden.
        stopRecording(send = false)
        super.onStop()
    }

    override fun onDestroy() {
        jobs.cancel()
        super.onDestroy()
    }
}
