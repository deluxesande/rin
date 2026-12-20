package com.rin.notetaker

import android.app.Activity
import android.app.Instrumentation
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Rect
import android.os.Bundle
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import java.io.File

/**
 * Opt-in emulator walk-through of the Home restructure against a loopback fixture. It seeds a few synthetic lectures,
 * signs in with the debug dev account, screenshots each screen in light and dark, and deletes what it created.
 */
class HomeInstrumentation(private val i: Instrumentation, private val options: Bundle) {
    private val uiAutomation get() = i.uiAutomation
    private val targetContext get() = i.targetContext
    private fun runOnMainSync(block: () -> Unit) = i.runOnMainSync(block)

    /** Runs the walk-through; returns the instrumentation result code and bundle. Selected with `-e suite home`. */
    fun run(): Pair<Int, Bundle> {
        val result = Bundle()
        var outcome = Activity.RESULT_CANCELED
        var activity: MainActivity? = null
        val store = LectureStore(targetContext)
        val ids = mutableListOf<String>()
        try {
            val origin = requireNotNull(options.getString("origin"))
            check(origin.startsWith("http://127.0.0.1:")) { "Use a loopback-only fixture, not a real account" }
            val audio = listOf("audioA", "audioB", "audioC").map { File(requireNotNull(options.getString(it))).also { f -> check(f.isFile) } }
            uiAutomation.serviceInfo = uiAutomation.serviceInfo.apply {
                flags = flags or android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
            }
            uiAutomation.executeShellCommand("input keyevent KEYCODE_WAKEUP").close()
            SystemClock.sleep(800)
            val app = i.startActivitySync(Intent(targetContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
            activity = app
            runOnMainSync { app.window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }

            // Synthetic lectures: today (still processing on the fixture), earlier today, last week, three weeks ago.
            val owner = "$origin|$origin|dev-student"
            val now = System.currentTimeMillis()
            val day = 24L * 3_600_000
            val seeds = listOf(
                Lecture("seed-1", now, "CSC 2101", owner, "00000000-0000-4000-8000-000000000999", submitted = true) to audio[2],
                Lecture("seed-2", now - 3 * 3_600_000, "CSC 2101", owner) to audio[0],
                Lecture("seed-3", now - 8 * day, "MAT 1100", owner) to audio[1],
                Lecture("seed-4", now - 20 * day, "CSC 2101", owner) to audio[2],
                Lecture("seed-5", now - 30 * day, "", "") to audio[1], // a local recording, still visible when signed out
            )
            seeds.forEach { (lecture, file) -> file.copyTo(store.audio(lecture.id), overwrite = true); store.save(lecture); ids += lecture.id }
            runOnMainSync { setState(app, "lectures", store.list()) }
            // Sign in in memory only: the debug dev sign-in would overwrite the app's saved server address.
            runOnMainSync {
                MainActivity::class.java.getDeclaredField("api").apply { isAccessible = true }.set(app, RinApi(origin, origin, "dev-student"))
                setState(app, "account", Account("dev-student", "Dev Student", listOf(Course("CSC 2101", "Data Structures"), Course("MAT 1100", "Calculus"))))
                app.loadHome(force = true)
            }
            waitUntil { app.home != null }
            SystemClock.sleep(1500) // previews and durations settle
            if (options.getString("partial") == "true") {
                // One course fails on the fixture: say so, and don't present totals that would undercount.
                runOnMainSync { setState(app, "themeMode", 1) }
                awaitText("Some courses didn’t load"); capture("home-light-partial")
                swipeUp(); awaitText("Papers processed"); capture("home-light-partial-bottom")
                runOnMainSync { setState(app, "themeMode", 2) }
                SystemClock.sleep(600); capture("home-dark-partial-bottom")
                swipeDown(); awaitText("Some courses didn’t load"); capture("home-dark-partial")
                outcome = Activity.RESULT_OK
                return outcome to result
            }

            if (options.getString("phase3b") == "true") {
                val originalLayout = app.papersListView
                try {
                    runOnMainSync { setState(app, "papersListView", false) }
                    for ((theme, tag) in listOf(1 to "light", 2 to "dark")) {
                        runOnMainSync { setState(app, "themeMode", theme) }
                        tapDescription("Papers"); awaitText("Binary search trees")
                        tapDescription("See all past papers"); awaitText("2 papers"); SystemClock.sleep(500); capture("p3b-folders-$tag")
                        tapText("Data Structures"); awaitText("Define a tree"); SystemClock.sleep(500); capture("p3b-grid-$tag")
                        tapDescription("List view"); awaitText("Upload didn’t finish"); capture("p3b-list-$tag")
                        back(); awaitText("2 papers")
                        tapText("Data Structures"); awaitText("Upload didn’t finish") // list mode retained
                        tapDescription("Grid view"); back(); back(); back(); awaitText("What to revise next")
                    }
                } finally { runOnMainSync { app.setPapersLayout(originalLayout) } }
                outcome = Activity.RESULT_OK
                return outcome to result
            }

            if (options.getString("phase3") == "true") {
                fun tag(theme: Int) = if (theme == 1) "light" else "dark"
                fun both(name: String, wait: String? = null) {
                    for (theme in listOf(1, 2)) {
                        runOnMainSync { setState(app, "themeMode", theme) }
                        SystemClock.sleep(500); wait?.let { awaitText(it) }; capture("p3-$name-${tag(theme)}")
                    }
                    runOnMainSync { setState(app, "themeMode", 1) }
                }
                val good = File(targetContext.cacheDir, "good-paper.pdf").apply { writeBytes("%PDF-1.4\n".toByteArray() + ByteArray(300_000) { (it % 97).toByte() } + "\n%%EOF".toByteArray()) }
                val fake = File(targetContext.cacheDir, "fake-paper.pdf").apply { writeBytes(byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47) + ByteArray(2000)) }
                try {
                    runOnMainSync { setState(app, "themeMode", 1) }
                    awaitText("What to revise next"); both("home")
                    tapDescription("Papers"); awaitText("Binary search trees"); both("papers-topics", "Binary search trees")
                    check(nodes("Record lecture").isEmpty()) { "The mic is hidden on Papers" }
                    tapText("CSC 2101"); SystemClock.sleep(700); both("papers-filtered")
                    tapDescription("See all past papers"); awaitText("2024"); both("papers-list")
                    back(); awaitText("Binary search trees"); tapDescription("See all topics"); tapText("Binary search trees"); awaitText("Explain how a binary search tree"); both("topic-questions"); back(); back(); awaitText("Add paper")
                    // Add paper: the form, then each way it can stop, then success.
                    tapDescription("Add paper"); awaitText("Add a past paper"); both("add-form")
                    runOnMainSync { app.addCourse("PHY 1200", "Physics") {} }; waitUntil { app.busy.isBlank() }; awaitText("Physics"); both("add-form-new-course")
                    runOnMainSync { app.startPaperUpload("CSC 2101", 2025, android.net.Uri.fromFile(fake)) }
                    awaitText("That isn’t a PDF"); both("add-not-pdf")
                    tapText("Choose another file"); awaitText("Add a past paper")
                    runOnMainSync { app.startPaperUpload("CSC 2101", 2025, android.net.Uri.fromFile(good)) }
                    awaitText("Couldn’t send your paper"); both("add-upload-failed")
                    tapText("Try again"); awaitText("Getting it safely over"); both("add-sending")
                    awaitText("Sent to CSC 2101"); both("add-sent")
                    tapText("Done"); awaitText("Add paper"); SystemClock.sleep(600); tapDescription("See all past papers"); awaitText("good-paper.pdf"); both("papers-reading")
                    waitUntil { nodes("Reading").isEmpty() }; both("papers-ready")
                    // The lecture page: the same small orb while processing, and the same small disc on a failure.
                    runOnMainSync { app.openLecture(seeds[0].first) }
                    awaitText("Checking in on it"); both("lecture-checking")
                    runOnMainSync { setState(app, "content", mapOf("seed-1" to LectureContent("queued", "", "", "A synthetic transcript.", transcriptComplete = true))) }
                    awaitText("Pulling it together"); both("lecture-processing")
                    runOnMainSync { setState(app, "content", mapOf("seed-1" to LectureContent("failed", "", "", "A synthetic transcript.", canRetryNotes = true, transcriptComplete = true))) }
                    awaitText("Couldn’t make notes"); both("lecture-failed")
                } finally { good.delete(); fake.delete() }
                outcome = Activity.RESULT_OK
                return outcome to result
            }
            if (options.getString("phase2") == "true") {
                runOnMainSync { app.createFolder("Study group", 2) } // a local-only folder: no course, so no topics or papers
                for (theme in listOf(1, 2)) {
                    val tag = if (theme == 1) "light" else "dark"
                    runOnMainSync { setState(app, "themeMode", theme); app.currentCourse = null; app.selected = null }
                    // Home: the last card must clear the raised mic and the bar.
                    awaitText("What to revise next"); swipeUp(); swipeUp(); awaitText("Questions available"); SystemClock.sleep(1500) // let the fling settle
                    capture("p2-home-bottom-$tag"); swipeDown()
                    tapDescription("Notes"); awaitText("Recent lectures"); capture("p2-notes-$tag")
                    for ((folder, label) in listOf("Data Structures" to "csc", "Calculus" to "mat", "Study group" to "local")) {
                        tapText(folder); awaitText("Topics")
                        check(nodes("Lectures").isNotEmpty() && nodes("Papers").isNotEmpty()) { "Three segments" }
                        capture("p2-folder-$label-lectures-$tag")
                        tapText("Topics"); SystemClock.sleep(900); capture("p2-folder-$label-topics-$tag")
                        tapText("Papers"); SystemClock.sleep(900); capture("p2-folder-$label-papers-$tag")
                        back(); awaitText("Recent lectures")
                    }
                    // A saved, unsent recording: what it is and the one next step.
                    runOnMainSync { app.openLecture(seeds[1].first.copy(folder = "")) }
                    awaitText("recording, saved on this phone"); check(nodes("open More actions").isNotEmpty()); capture("p2-unsent-signed-in-$tag")
                    back(); awaitText("Recent lectures")
                    tapDescription("Home")
                }
                runOnMainSync { app.signOut(); app.selected = null }
                for (theme in listOf(1, 2)) {
                    runOnMainSync { setState(app, "themeMode", theme); app.openLecture(seeds[4].first) }
                    awaitText("Sign in to send it to Rin"); capture("p2-unsent-signed-out-${if (theme == 1) "light" else "dark"}")
                }
                outcome = Activity.RESULT_OK
                return outcome to result
            }
            for (theme in listOf(1, 2)) {
                val tag = if (theme == 1) "light" else "dark"
                runOnMainSync { setState(app, "themeMode", theme) }
                awaitText("What to revise next")
                capture("home-$tag-1-top")
                swipeUp(); capture("home-$tag-2-bottom"); swipeDown()
                tapText("Binary search trees")
                awaitText("Explain how a binary search tree")
                check(nodes("<b>Not bold</b>").isNotEmpty()) { "Question text must stay plain text" }
                capture("topic-$tag")
                back()
                awaitText("What to revise next")
                tapDescription("Notes"); awaitText("Recent lectures"); capture("notes-$tag")
                back(); awaitText("What to revise next") // system back from a non-Home tab returns to Home
                tapDescription("Notes"); awaitText("Recent lectures")
                tapDescription("Papers"); awaitText("Past papers are on their way")
                check(nodes("Record lecture").isEmpty()) { "The mic is hidden on Papers" }
                capture("papers-$tag")
                tapDescription("Activity"); awaitText("Recording activity"); check(nodes("Record lecture").isNotEmpty()); capture("activity-$tag")
                tapDescription("Home"); awaitText("What to revise next")
                runOnMainSync { app.openLecture(seeds[1].first.copy(folder = "")) }
                awaitText("Change folder"); capture("note-$tag")
                tapDescription("Change folder"); awaitText("Move to folder"); capture("move-$tag")
                back(); back()
                awaitText("What to revise next")
                tapDescription("Profile menu"); tapText("Settings"); awaitText("Process automatically"); capture("settings-$tag")
                back(); awaitText("What to revise next")
            }

            runOnMainSync { app.signOut() }
            for (theme in listOf(1, 2)) {
                runOnMainSync { setState(app, "themeMode", theme) }
                awaitText("See what to revise next"); capture("home-${if (theme == 1) "light" else "dark"}-signed-out")
            }
            runOnMainSync { setState(app, "lectures", emptyList<Lecture>()) }
            for (theme in listOf(1, 2)) {
                runOnMainSync { setState(app, "themeMode", theme) }
                awaitText("Record your first lecture"); capture("home-${if (theme == 1) "light" else "dark"}-empty")
            }
            outcome = Activity.RESULT_OK
        } catch (error: Throwable) {
            runCatching { capture("failure") }
            runCatching { result.putString("addPaperNodes", nodes("Add paper").joinToString(" || ") { "text=${it.text} desc=${it.contentDescription} click=${it.isClickable} class=${it.className}" }) }
            result.putString("failure", error.stackTraceToString())
            runCatching {
                fun walk(n: AccessibilityNodeInfo, out: MutableList<String>) {
                    (n.text ?: n.contentDescription)?.let { out += it.toString() }
                    for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, out) }
                }
                result.putString("screen", buildList { uiAutomation.rootInActiveWindow?.let { walk(it, this) } }.joinToString(" | "))
            }
        } finally {
            activity?.let { runOnMainSync { it.finish() } }
            ids.forEach { store.deletePermanently(it) }
        }
        return outcome to result
    }

    @Suppress("UNCHECKED_CAST")
    private fun setState(app: MainActivity, name: String, value: Any?) {
        val field = MainActivity::class.java.getDeclaredField("${name}\$delegate").apply { isAccessible = true }
        (field.get(app) as androidx.compose.runtime.MutableState<Any?>).value = value
    }

    private fun nodes(text: String): List<AccessibilityNodeInfo> {
        fun walk(node: AccessibilityNodeInfo): List<AccessibilityNodeInfo> = buildList {
            if (node.text?.contains(text) == true || node.contentDescription?.contains(text) == true) add(node)
            for (i in 0 until node.childCount) node.getChild(i)?.let { addAll(walk(it)) }
        }
        val roots = uiAutomation.windows.mapNotNull { it.root } + listOfNotNull(uiAutomation.rootInActiveWindow)
        return roots.flatMap(::walk).distinctBy { Rect().also(it::getBoundsInScreen).toShortString() + (it.text ?: it.contentDescription) }
    }

    private fun awaitText(text: String) {
        waitUntil { nodes(text).isNotEmpty() }
        SystemClock.sleep(400)
    }

    private fun waitUntil(condition: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + 25000
        while (!condition()) {
            check(SystemClock.elapsedRealtime() < deadline) { "Timed out waiting for fixture state" }
            SystemClock.sleep(150)
        }
    }

    private fun tap(node: AccessibilityNodeInfo) {
        val b = Rect().also(node::getBoundsInScreen)
        uiAutomation.executeShellCommand("input tap ${b.centerX()} ${b.centerY()}").close()
        SystemClock.sleep(700)
    }

    private fun tapText(text: String) { waitUntil { nodes(text).isNotEmpty() }; tap(checkNotNull(nodes(text).firstOrNull { it.text?.contains(text) == true } ?: nodes(text).firstOrNull()) { "No node: $text" }) }

    /** Taps the node with this exact description, e.g. a bottom tab, whose label is its description. */
    private fun tapDescription(description: String) {
        waitUntil { nodes(description).isNotEmpty() }
        val node = checkNotNull(nodes(description).firstOrNull { it.contentDescription?.contains(description) == true || it.text?.toString() == description }) { "No control: $description" }
        tap(generateSequence(node) { it.parent }.firstOrNull { it.isClickable } ?: node)
    }

    /** Taps the [index]th node whose text is exactly [text] (the same label can appear in a header, a segment and a tab). */
    private fun tapExact(text: String, index: Int) {
        waitUntil { nodes(text).count { it.text?.toString() == text } > index }
        val hits = nodes(text).filter { it.text?.toString() == text }
        tap(checkNotNull(hits.getOrNull(index)) { "No node #$index with text $text" })
    }

    private fun back() { uiAutomation.executeShellCommand("input keyevent KEYCODE_BACK").close(); SystemClock.sleep(700) }
    private fun swipeUp() { uiAutomation.executeShellCommand("input swipe 540 1800 540 500 350").close(); SystemClock.sleep(700) }
    private fun swipeDown() { uiAutomation.executeShellCommand("input swipe 540 500 540 1800 350").close(); SystemClock.sleep(700) }

    private fun capture(name: String) {
        SystemClock.sleep(500)
        // takeScreenshot occasionally returns null right after a state change; try a few times before giving up.
        var bitmap: Bitmap? = null
        repeat(6) { if (bitmap == null) { bitmap = uiAutomation.takeScreenshot(); if (bitmap == null) SystemClock.sleep(400) } }
        val shot = checkNotNull(bitmap) { "No screenshot available" }
        File(targetContext.cacheDir, "rin-home-$name.png").outputStream().use { shot.compress(Bitmap.CompressFormat.PNG, 100, it) }
        shot.recycle()
    }
}
