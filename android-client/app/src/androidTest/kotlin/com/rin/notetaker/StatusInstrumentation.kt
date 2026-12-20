package com.rin.notetaker

import android.app.Activity
import android.app.Instrumentation
import android.content.Intent
import android.graphics.Bitmap
import android.os.Bundle
import android.os.SystemClock
import android.speech.SpeechRecognizer
import android.view.accessibility.AccessibilityNodeInfo
import java.io.File
import java.util.UUID

/** Explicit, opt-in phone check. Only its own synthetic lecture is written or deleted. */
class StatusInstrumentation : Instrumentation() {
    private lateinit var options: Bundle

    override fun onCreate(arguments: Bundle?) {
        super.onCreate(arguments)
        options = arguments ?: Bundle()
        start()
    }

    override fun onStart() {
        if (options.getString("suite") == "home") { val (code, bundle) = HomeInstrumentation(this, options).run(); finish(code, bundle); return }
        val result = Bundle()
        var outcome = Activity.RESULT_CANCELED
        var activity: MainActivity? = null
        var store: LectureStore? = null
        val id = UUID.randomUUID().toString()
        try {
            val audio = File(requireNotNull(options.getString("audio")) { "Supply -e audio with a synthetic AAC fixture path" })
            check(audio.isFile)
            val origin = requireNotNull(options.getString("origin"))
            check(origin.startsWith("http://127.0.0.1:")) { "Use a loopback-only fixture, not a real account" }
            uiAutomation.serviceInfo = uiAutomation.serviceInfo.apply {
                flags = flags or android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
            }
            uiAutomation.executeShellCommand("input keyevent KEYCODE_WAKEUP").close()
            SystemClock.sleep(800)
            val app = startActivitySync(Intent(targetContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
            activity = app
            runOnMainSync { app.window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
            val fixtureStore = LectureStore(targetContext)
            store = fixtureStore
            val draft = Lecture(id, System.currentTimeMillis(), "Fixture", "$origin|$origin|fixture",
                "00000000-0000-4000-8000-000000000101", submitted = false)
            val lecture = draft.copy(submitted = true)
            audio.copyTo(fixtureStore.audio(id))
            fixtureStore.save(draft)
            val failed = LectureContent("failed", "Synthetic status check", "", "This is a synthetic transcript used only to test recovery.",
                canRetryNotes = true, transcriptComplete = true)
            runOnMainSync {
                result.putBoolean("onDeviceRecognitionAvailable", SpeechRecognizer.isOnDeviceRecognitionAvailable(app))
                MainActivity::class.java.getDeclaredField("api").apply { isAccessible = true }
                    .set(app, RinApi(origin, origin, "fixture"))
                setFixtureState(app, "account", Account("fixture", "Test fixture", listOf(Course("Fixture", "Fixture"))))
                setFixtureState(app, "lectures", listOf(draft))
                setFixtureState(app, "content", emptyMap<String, LectureContent>())
                app.selected = id
            }
            if (options.getString("reduced") == "true") {
                // Reduced motion: the processing mark must hold still (no breathing) between two captures.
                runOnMainSync { setFixtureState(app, "uploadingLectureId", id) }
                awaitText("Getting it safely over")
                capture("reduced-a"); SystemClock.sleep(700); capture("reduced-b")
                finish(Activity.RESULT_OK, result)
                return
            }
            if (options.getString("motion") == "true") {
                // Hold each stage long enough for a host screen recording to show how the orb moves in it.
                @Suppress("UNCHECKED_CAST")
                val accepted = MainActivity::class.java.getDeclaredField("acceptedUploads").apply { isAccessible = true }.get(app) as MutableList<String>
                runOnMainSync { setFixtureState(app, "lectures", listOf(lecture)) }
                val hold = options.getString("holdMs")?.toLong() ?: 4000L
                SystemClock.sleep(2500) // the host recording starts just before this
                for (theme in listOf(1, 2)) {
                    runOnMainSync { setFixtureState(app, "themeMode", theme); accepted.remove(id); setFixtureState(app, "uploadingLectureId", null)
                        setFixtureState(app, "content", emptyMap<String, LectureContent>()) }
                    val shots = options.getString("shots") == "true"
                    awaitText("Checking in on it"); SystemClock.sleep(hold); if (shots) capture("proc-$theme-1-unknown")
                    runOnMainSync { setFixtureState(app, "uploadingLectureId", id); setFixtureState(app, "uploadProgress", .5f) }
                    awaitText("Getting it safely over"); SystemClock.sleep(hold); if (shots) capture("proc-$theme-2-upload")
                    if (shots) { SystemClock.sleep(14000); awaitText("Still sending"); capture("proc-$theme-3-upload-stalled") } // no new bytes for 15 s
                    runOnMainSync { setFixtureState(app, "uploadProgress", null); setFixtureState(app, "uploadingLectureId", null); accepted.add(id) }
                    awaitText("Listening back to every word"); SystemClock.sleep(hold); if (shots) capture("proc-$theme-4-transcribing")
                    runOnMainSync { setFixtureState(app, "content", mapOf(id to LectureContent("queued", "", "", "A synthetic transcript.", transcriptComplete = true))) }
                    awaitText("Pulling it together"); SystemClock.sleep(hold); if (shots) capture("proc-$theme-5-writing")
                }
                finish(Activity.RESULT_OK, result)
                return
            }
            // Real upload through the app's own code path; progress is sampled from real bytes written.
            theme(app, 1)
            runOnMainSync { app.sendRecording(draft, "Fixture") }
            val samples = mutableListOf<Float>()
            var frame = 0
            val limit = SystemClock.elapsedRealtime() + 40000
            while (SystemClock.elapsedRealtime() < limit && (app.uploadingLectureId != null || samples.isEmpty())) {
                app.uploadProgress?.let { samples += it }
                if (app.uploadProgress != null && frame < 3) capture("upload-live-${frame++}", settle = 0)
                SystemClock.sleep(350)
            }
            result.putString("uploadProgressSamples", samples.joinToString(","))
            check(samples.size >= 2 && samples == samples.sorted()) { "Upload progress should rise from real bytes: $samples" }
            waitUntil { app.busy.isBlank() }
            SystemClock.sleep(4500) // Let the first status poll land before the fixture states take over.
            runOnMainSync { setFixtureState(app, "lectures", listOf(lecture)) }
            // Unknown server state: no step is claimed until content has been read.
            @Suppress("UNCHECKED_CAST")
            val accepted = MainActivity::class.java.getDeclaredField("acceptedUploads").apply { isAccessible = true }.get(app) as MutableList<String>
            check(accepted.contains(id)) { "The real upload should have been accepted" }
            runOnMainSync { accepted.remove(id); setFixtureState(app, "content", emptyMap<String, LectureContent>()) }
            awaitText("Checking in on it")
            check(nodes("Getting it safely").isEmpty() && nodes("Listening back").isEmpty() && nodes("Pulling it").isEmpty()) { "No stage may be claimed before the server state is known" }
            capture("unknown")
            runOnMainSync { accepted.add(id) }
            val stages = listOf(
                Triple("transcribing", emptyMap<String, LectureContent>(), "Listening back to every word"),
                Triple("writing", mapOf(id to LectureContent("queued", "", "", "A synthetic transcript.", transcriptComplete = true)), "Pulling it together"),
            )
            for (theme in listOf(1, 2)) for ((name, content, announcement) in stages) {
                runOnMainSync { setFixtureState(app, "themeMode", theme); setFixtureState(app, "content", content) }
                awaitText(announcement)
                check(nodes("Try again").isEmpty())
                capture("stage-$name-$theme")
            }
            // Render check only: an injected 50% upload; the quick real upload never lingers on a state.
            for (theme in listOf(1, 2)) {
                runOnMainSync {
                    setFixtureState(app, "themeMode", theme); setFixtureState(app, "content", emptyMap<String, LectureContent>())
                    setFixtureState(app, "uploadingLectureId", id); setFixtureState(app, "uploadProgress", .5f)
                }
                awaitText("Getting it safely over")
                capture("upload-$theme")
            }
            runOnMainSync { setFixtureState(app, "uploadProgress", null); setFixtureState(app, "uploadingLectureId", null) }
            runOnMainSync { setFixtureState(app, "themeMode", 2); setFixtureState(app, "content", mapOf(id to failed)) }
            val spoken = "First, ATP stores usable energy in every cell. Second, cells spend it on active transport. " +
                "Third, the supply is rebuilt constantly. Fourth, this synthetic text only tests the reveal."
            SystemClock.sleep(3500) // Lets the host recording settle before the entrance.
            runOnMainSync {
                setFixtureState(app, "newNote", NewNoteSession.Saved(id))
                setFixtureState(app, "content", mapOf(id to LectureContent("queued", "", "", spoken, transcriptComplete = true)))
            }
            // Grab frames back to back; they are written out afterwards so encoding doesn't slow the sequence.
            val t0 = SystemClock.elapsedRealtime()
            val frames = List(7) { SystemClock.elapsedRealtime() - t0 to uiAutomation.takeScreenshot() }
            result.putString("revealFramesMs", frames.joinToString(",") { it.first.toString() })
            frames.forEachIndexed { i, (_, bitmap) ->
                File(targetContext.cacheDir, "rin-status-reveal-$i.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
                bitmap.recycle()
            }
            awaitText("First, ATP stores")
            SystemClock.sleep(900)
            capture("reveal-end", settle = 0)
            runOnMainSync {
                setFixtureState(app, "newNote", null)
                setFixtureState(app, "content", mapOf(id to failed))
            }
            for (theme in listOf(1, 2)) {
                for (newNote in listOf(false, true)) {
                    runOnMainSync {
                        setFixtureState(app, "themeMode", theme) // Never change the user's preference.
                        setFixtureState(app, "newNote", if (newNote) NewNoteSession.Saved(id) else null)
                    }
                    awaitText("Couldn’t make notes")
                    check(nodes("Try again").size == 1)
                    check(nodes(failed.transcript).isNotEmpty())
                    capture("notes-$theme-$newNote")
                }
            }
            for (theme in listOf(1, 2)) {
                runOnMainSync {
                    setFixtureState(app, "themeMode", theme)
                    setFixtureState(app, "newNote", null)
                    setFixtureState(app, "content", emptyMap<String, LectureContent>())
                    setFixtureState(app, "lectures", listOf(lecture.copy(submitted = false)))
                    @Suppress("UNCHECKED_CAST")
                    (MainActivity::class.java.getDeclaredField("failedUploads").apply { isAccessible = true }.get(app) as MutableMap<String, String>)[id] = "Fixture"
                }
                awaitText("Couldn’t send recording")
                check(nodes("Try again").size == 1)
                capture("upload-failed-$theme")
            }
            runOnMainSync {
                @Suppress("UNCHECKED_CAST")
                (MainActivity::class.java.getDeclaredField("failedUploads").apply { isAccessible = true }.get(app) as MutableMap<String, String>).remove(id)
                setFixtureState(app, "lectures", listOf(lecture))
                setFixtureState(app, "themeMode", 2)
            }
            for (newNote in listOf(false, true)) {
                runOnMainSync {
                    setFixtureState(app, "newNote", if (newNote) NewNoteSession.Saved(id) else null)
                    setFixtureState(app, "content", mapOf(id to failed.copy(notes = "Synthetic previous notes.")))
                }
                awaitText("Synthetic previous notes.")
                awaitText("Couldn’t make notes")
                val tabs = android.graphics.Rect().also { nodes("Notes").first().getBoundsInScreen(it) }
                val heading = android.graphics.Rect().also { nodes("Couldn’t make notes").first().getBoundsInScreen(it) }
                check(tabs.bottom <= heading.top) { "Tabs must precede status" }
                capture("tabs-$newNote")
            }
            runOnMainSync {
                setFixtureState(app, "newNote", null)
                setFixtureState(app, "content", mapOf(id to failed.copy(canRetryNotes = false)))
            }
            awaitText("Couldn’t transcribe recording")
            check(nodes("Try again").isEmpty())
            check(nodes("Your recording is safe on this phone, but Rin can’t retry this audio.").isNotEmpty())
            capture("terminal")
            runOnMainSync {
                setFixtureState(app, "content", emptyMap<String, LectureContent>())
                setFixtureState(app, "uploadingLectureId", id)
            }
            awaitText("Getting it safely over")
            check(nodes("Try again").isEmpty())
            capture("uploading")
            runOnMainSync { setFixtureState(app, "uploadingLectureId", null) }
            awaitText("Listening back to every word")
            check(nodes("Try again").isEmpty())
            capture("transcribing")
            runOnMainSync {
                setFixtureState(app, "content", mapOf(id to failed))
                app.openLecture(lecture) // Starts the same refresh + watcher as reopening a real lecture.
            }
            awaitText("Couldn’t make notes")
            waitUntil { app.busy.isBlank() }
            var target: AccessibilityNodeInfo? = nodes("Try again").single()
            while (target != null && !target.isClickable) target = target.parent
            val bounds = android.graphics.Rect().also { checkNotNull(target) { "Try again has no clickable target" }.getBoundsInScreen(it) }
            check(bounds.height() >= 48 * targetContext.resources.displayMetrics.density - 1) { "Try again must be a 48 dp target" }
            uiAutomation.executeShellCommand("input tap ${bounds.centerX()} ${bounds.centerY()}").close()
            awaitText("Pulling it together")
            SystemClock.sleep(5000) // Cross the old watcher's first poll while /finish is still delayed.
            check(app.content[id]?.status == "queued")
            check(nodes("Try again").isEmpty())
            check(nodes(failed.transcript).isNotEmpty())
            capture("retry-pending")
            waitUntil { app.content[id]?.isComplete == true }
            result.putString("checks", "light/dark; New note/Lecture; one retry; terminal guidance; transcript retained; delayed real retry")
            outcome = Activity.RESULT_OK
        } catch (error: Throwable) {
            runCatching { capture("failure") }
            runCatching {
                fun walk(n: AccessibilityNodeInfo, out: MutableList<String>) {
                    (n.text ?: n.contentDescription)?.let { out += it.toString() }
                    for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, out) }
                }
                result.putString("screen", buildList { uiAutomation.rootInActiveWindow?.let { walk(it, this) } }.joinToString(" | "))
            }
            result.putString("failure", error.stackTraceToString())
        } finally {
            activity?.let { runOnMainSync { it.finish() } }
            store?.deletePermanently(id)
        }
        finish(outcome, result)
    }

    // Exercise the real screen without persisting fake preferences or adding a production fixture entry point.
    @Suppress("UNCHECKED_CAST")
    private fun setFixtureState(app: MainActivity, name: String, value: Any?) {
        val field = MainActivity::class.java.getDeclaredField("${name}\$delegate").apply { isAccessible = true }
        (field.get(app) as androidx.compose.runtime.MutableState<Any?>).value = value
    }

    private fun theme(app: MainActivity, mode: Int) = runOnMainSync { setFixtureState(app, "themeMode", mode) }

    private fun nodes(text: String): List<AccessibilityNodeInfo> {
        fun walk(node: AccessibilityNodeInfo): List<AccessibilityNodeInfo> = buildList {
            if (node.text?.contains(text) == true || node.contentDescription?.contains(text) == true ||
                node.stateDescription?.contains(text) == true) add(node)
            for (i in 0 until node.childCount) node.getChild(i)?.let { addAll(walk(it)) }
        }
        // Search every window: a system dialog can briefly become the active one.
        val roots = uiAutomation.windows.mapNotNull { it.root } + listOfNotNull(uiAutomation.rootInActiveWindow)
        return roots.flatMap(::walk).distinctBy { node ->
            android.graphics.Rect().also(node::getBoundsInScreen).toShortString() + (node.text ?: node.contentDescription ?: node.stateDescription)
        }
    }

    private fun awaitText(text: String) {
        waitUntil { nodes(text).isNotEmpty() }
        SystemClock.sleep(250) // a continuously animating orb never lets the main thread go idle
    }

    private fun waitUntil(condition: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + 25000
        while (!condition()) {
            check(SystemClock.elapsedRealtime() < deadline) { "Timed out waiting for fixture state" }
            SystemClock.sleep(100)
        }
    }

    private fun capture(name: String, settle: Long = 600) {
        SystemClock.sleep(settle)
        val bitmap = checkNotNull(uiAutomation.takeScreenshot())
        File(targetContext.cacheDir, "rin-status-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
        bitmap.recycle()
    }
}
