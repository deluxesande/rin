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
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

private const val LOCAL_FOLDER = "local:"
internal const val INBOX = "INBOX"
private val quietSuccesses = setOf("Saved on this device.", "Upload accepted. Rin is processing the lecture.",
    "Signed out. Recordings stay on this device.")
private const val DEV_STUDENT = "00000000-0000-4000-8000-00000000a0d1"

internal class MicChoice(val key: String, val label: String, val detail: String, val info: android.media.AudioDeviceInfo?)

class MainActivity : ComponentActivity() {
    private val jobs = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var store: LectureStore
    private lateinit var recorder: VoiceRecorder
    private var api: RinApi? = null
    private var recordingLimit: Job? = null
    private var folderPreview = false
    private val previewCourse = Course("preview-bio", "Biology Lab · Demo")
    private val previewLecture = Lecture("preview-cells", System.currentTimeMillis() - 86_400_000L,
        previewCourse.id, submitted = true)
    private val previewContent = LectureContent("done", "How cells make energy",
        "Cells use ATP to carry energy. In lab we compared how yeast produces ATP with and without oxygen.",
        "Today we’re looking at how cells make and use energy. ATP is the molecule that carries it.")
    internal val libraryCourses get() = account?.courses.orEmpty() + localFolders + if (folderPreview) listOf(previewCourse) else emptyList()
    internal val libraryLectures get() = lectures + if (folderPreview) listOf(previewLecture) else emptyList()
    internal val isPreviewCourse get() = folderPreview && currentCourse == previewCourse
    internal var account by mutableStateOf<Account?>(null)
        private set
    internal var lectures by mutableStateOf(emptyList<Lecture>())
        private set
    internal var currentCourse by mutableStateOf<Course?>(null)
    internal var selected by mutableStateOf<String?>(null)
    internal var settingsOpen by mutableStateOf(false)   // the Settings tab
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
        themeMode = prefs.getInt("theme", 0)
        haptics = prefs.getBoolean("haptics", true)
        autoProcess = prefs.getBoolean("auto_process", true)
        folderPreview = BuildConfig.DEBUG && intent.getBooleanExtra("rin.preview_folder", false)
        if (folderPreview) content = mapOf(previewLecture.id to previewContent)
        store.purgeAllTrashed()
        lectures = store.list()
        loadFolders()
        enableEdgeToEdge()
        setContent { RinScreen(this) }
    }

    fun startRecording() {
        if (recordingSince != null || busy.isNotEmpty() || isPreviewCourse) return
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

    fun stopRecording(send: Boolean = true) {
        if (recordingSince == null) return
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
            message = "The recording could not be finalized. Try recording again."
            return
        }
        message = "Saved on this device."
        // Started inside a folder: it is filed there. Otherwise it goes to the Inbox, to be sorted whenever the student likes.
        if (recordingFolder.isNotBlank()) {
            lecture = lecture.copy(folder = recordingFolder).also(store::save)
            lectures = store.list()
        }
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
    }

    /** Debug builds only: pair with python-backend/compose.android-dev.yaml. */
    /** Re-fetches account profile and course list from the server. Called by pull-to-refresh. */
    internal fun refreshAccount() = task("Refreshing") {
        val client = api ?: return@task
        val updated = runCatching { withContext(Dispatchers.IO) { client.account() } }.getOrElse { showToast(ToastKind.Error, "Could not refresh"); return@task }
        account = updated
    }

    fun devSignIn(apiAddress: String) = task("Connecting") {
        check(BuildConfig.DEBUG) { "Dev accounts exist only in debug builds." }
        val client = RinApi(apiAddress, apiAddress, DEV_STUDENT)
        val user = withContext(Dispatchers.IO) { client.devAccount() }
        api = client
        account = user
        prefs.edit().putString("api", apiAddress.trim()).apply()
        accountOpen = false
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

    internal fun deleteFolder(course: Course) {
        if (localFolders.removeAll { it.id == course.id }) { folderTintIndex.remove(course.id); saveFolders() }
        if (currentCourse?.id == course.id) currentCourse = null
        showToast(ToastKind.Success)
    }

    /** Local only for now: the backend has no delete endpoint. The copy on this phone is recoverable for a few seconds. */
    internal fun deleteLecture(lecture: Lecture) {
        if (isPreviewLecture(lecture)) { showToast(ToastKind.Success); return }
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

    /** Files a note under a folder. An unsent note in a real course also sets where it will be sent. */
    internal fun moveLecture(lecture: Lecture, course: Course) {
        if (isPreviewLecture(lecture)) { showToast(ToastKind.Success); return }
        val real = !isLocalFolder(course) && course != previewCourse
        val updated = lecture.copy(folder = if (isLocalFolder(course)) course.id else "",
            unit = if (real && !lecture.submitted) course.id else lecture.unit)
        store.save(updated)
        lectures = store.list()
        showToast(ToastKind.Success)
    }

    /** Polls until the lecture is processed, so notes appear on their own. A check mark marks it done. */
    private val watching = mutableSetOf<String>()

    private fun watch(lecture: Lecture) {
        val client = api ?: return
        if (!watching.add(lecture.id)) return
        jobs.launch {
            try {
                repeat(60) {
                    delay(4000)
                    val result = runCatching { withContext(Dispatchers.IO) { client.content(lecture.remoteId) } }.getOrNull() ?: return@repeat
                    content = content + (lecture.id to result)
                    if (result.status == "done" || result.status == "failed") {
                        showToast(if (result.status == "done") ToastKind.Success else ToastKind.Error, if (result.status == "failed") "Processing failed" else null)
                        return@launch
                    }
                }
            } finally {
                watching.remove(lecture.id)
            }
        }
    }

    fun signOut() {
        if (busy.isNotBlank()) return
        api = null
        account = null
        currentCourse = null
        selected = null
        content = if (folderPreview) mapOf(previewLecture.id to previewContent) else emptyMap()
        accountOpen = false
        message = "Signed out. Recordings stay on this device."
    }

    internal fun openLecture(lecture: Lecture) {
        selected = lecture.id
        if (!isPreviewLecture(lecture) && lecture.submitted && owner() == lecture.owner) {
            refresh(lecture)
            if (content[lecture.id]?.status != "done") watch(lecture)
        }
    }

    internal fun isPreviewLecture(lecture: Lecture) = folderPreview && lecture == previewLecture

    internal fun sendRecording(lecture: Lecture, course: String) = task("Uploading") {
        val client = api ?: error("Sign in to send the recording.")
        val owner = owner()
        require(lecture.owner.isBlank() || lecture.owner == owner) { "Sign in to the original account and server to send this recording." }
        require(lecture.unit.isBlank() || lecture.unit == course) { "This recording already belongs to a different course." }
        var updated = lecture.copy(owner = owner, unit = course)
        withContext(Dispatchers.IO) {
            store.save(updated)
            if (course == INBOX) client.ensureUnit(INBOX, "Inbox")
            if (updated.remoteId.isBlank()) {
                updated = updated.copy(remoteId = client.createLecture(course))
                store.save(updated)
            }
            client.sendLecture(updated.remoteId, store.audio(updated.id))
            updated = updated.copy(submitted = true)
            store.save(updated)
        }
        if (course == INBOX) account = account?.let { user -> if (user.courses.any { it.id == INBOX }) user else user.copy(courses = user.courses + Course(INBOX, "Inbox")) }
        message = "Upload accepted. Rin is processing the lecture."
        watch(updated)
    }

    internal fun refresh(lecture: Lecture) = task("Checking for notes") {
        val client = api ?: error("Sign in to check the lecture.")
        require(lecture.owner == owner()) { "Sign in to the original account and server to check this lecture." }
        val result = withContext(Dispatchers.IO) { client.content(lecture.remoteId) }
        content = content + (lecture.id to result)
    }

    internal fun visible(lecture: Lecture) = lecture.owner.isBlank() || lecture.owner == owner()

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
