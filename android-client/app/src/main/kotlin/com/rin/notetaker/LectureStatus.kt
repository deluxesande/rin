package com.rin.notetaker

internal enum class LectureWork {
    Uploading, Processing, UploadFailed, NotesFailed, TranscriptFailed,
}

internal data class LectureStatusCopy(val heading: String, val detail: String)

/** [transcriptComplete] means readable transcript text exists; [known] means the phone has actually seen or caused the server state. */
internal fun lectureStatusCopy(work: LectureWork, transcriptComplete: Boolean, canRetry: Boolean, known: Boolean = true): LectureStatusCopy = when (work) {
    // Working states are a single line; see processingLine.
    LectureWork.Uploading -> LectureStatusCopy(processingLine(0, false), "")
    LectureWork.Processing -> LectureStatusCopy(processingLine(processingStep(work, known, transcriptComplete), false), "")
    LectureWork.UploadFailed -> LectureStatusCopy("Couldn’t send recording", if (canRetry) {
        "Your recording is saved on this phone. Check your connection, then try again."
    } else {
        "Your recording is saved on this phone. Check your account and available courses, then use More actions to send it."
    })
    LectureWork.NotesFailed -> LectureStatusCopy("Couldn’t make notes", if (canRetry) {
        if (transcriptComplete) "Your recording is saved on this phone. Your transcript is available; try making the notes again."
        else "Your recording is saved on this phone. Try making the notes again."
    } else {
        "Your recording is saved on this phone. Sign in to the original account, then reopen this lecture to try again."
    })
    LectureWork.TranscriptFailed -> LectureStatusCopy("Couldn’t transcribe recording",
        "Your recording is safe on this phone, but Rin can’t retry this audio. You can return to the library or make a new recording.")
}

internal const val ORB_BREATH_MS = 2400
internal const val ORB_BREATH_CYCLES = 3

/** The lit step, from what is actually known: this phone sending, a transcript not yet complete, or notes pending. No guess before the server has been read. */
internal fun processingStep(work: LectureWork, known: Boolean, transcriptComplete: Boolean): Int? = when (work) {
    LectureWork.Uploading -> 0
    LectureWork.Processing -> if (!known) null else if (transcriptComplete) 2 else 1
    else -> null
}

/**
 * The one line under the orb. It follows the real stage (upload, transcript pending, notes pending) and the orb's energy;
 * after [stallAfterMs] with no change in that stage it turns reassuring instead of implying progress.
 */
internal fun processingLine(step: Int?, stalled: Boolean): String = when (step) {
    0 -> if (stalled) "Still sending, your recording is safe" else "Getting it safely over"
    1 -> if (stalled) "Still going, this one’s long" else "Listening back to every word"
    2 -> if (stalled) "Still going, thanks for waiting" else "Pulling it together"
    else -> "Checking in on it"
}

/** Spoken only: the visible line avoids step names, so TalkBack gets the stage name too. */
internal fun processingAnnouncement(step: Int?, stalled: Boolean): String {
    val stage = when (step) { 0 -> "Uploading"; 1 -> "Transcribing"; 2 -> "Writing notes"; else -> "Checking" }
    return "$stage. ${processingLine(step, stalled)}"
}

/** How long a known stage may show no change (new upload bytes, or a new stage) before the line reassures. */
internal fun stallAfterMs(step: Int?): Long? = when (step) {
    0 -> 15_000L
    1 -> 120_000L
    2 -> 60_000L
    else -> null
}

/**
 * How alive the processing orb is: outline deformation, drift speed and warmth (0 grey, 1 Rin warm). [alive] is false while the
 * stage is unknown: with no data behind it the orb holds still. [stage] restarts its short burst of motion when it changes.
 */
internal class OrbMotion(val energy: Float, val tempo: Float, val warmth: Float, val alive: Boolean = true, val stage: Int = -1)

/**
 * Stage drives the orb's motion, from real signals only: upload is calm and slow, transcribing is the most active,
 * and writing notes settles into Rin's warm colour. Inside the upload stage the real share of bytes sent nudges
 * energy and tempo up; the later stages report no percentage, so they never creep.
 */
internal fun orbMotion(step: Int?, uploadFraction: Float?): OrbMotion = when (step) {
    0 -> {
        val sent = (uploadFraction ?: 0f).coerceIn(0f, 1f)
        OrbMotion(energy = .06f + .08f * sent, tempo = .6f + .3f * sent, warmth = .12f * sent, stage = 0)
    }
    1 -> OrbMotion(energy = .34f, tempo = 1.35f, warmth = .4f, stage = 1)
    2 -> OrbMotion(energy = .12f, tempo = .55f, warmth = 1f, stage = 2)
    else -> OrbMotion(energy = .05f, tempo = .5f, warmth = 0f, alive = false)
}

/** Bytes are handed to the network before the server confirms and finishes, so the arc stays short of full until then. */
internal fun displayedUploadFraction(sent: Float) = sent.coerceIn(0f, .96f)

/** Reports real upload progress as whole percents only, so the arc never repeats or runs backwards. */
internal class UploadMeter(private val total: Long, private val report: (Float) -> Unit) {
    private var sent = 0L
    private var reported = -1

    fun add(bytes: Int) {
        if (total <= 0) return
        sent = (sent + bytes).coerceAtMost(total)
        val percent = (sent * 100 / total).toInt()
        if (percent == reported) return
        reported = percent
        report(percent / 100f)
    }
}

/** The one quiet next step under an unsent recording, from what is actually possible. Null means signing in is the step. */
internal fun unsentGuidance(signedIn: Boolean, hasCourse: Boolean, sendFailedBefore: Boolean): String? = when {
    !signedIn -> null
    !hasCourse -> "Rin has no course to send it to yet."
    sendFailedBefore -> "The last send didn’t finish. Try again from More actions at the top."
    else -> "To get notes, open More actions at the top and send it to Rin."
}
