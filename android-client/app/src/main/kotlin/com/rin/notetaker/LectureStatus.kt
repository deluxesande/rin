package com.rin.notetaker

internal enum class LectureWork {
    Uploading, Processing, UploadFailed, NotesFailed, TranscriptFailed,
}

internal data class LectureStatusCopy(val heading: String, val detail: String)

/** [transcriptComplete] means readable transcript text exists; [known] means the phone has actually seen or caused the server state. */
internal fun lectureStatusCopy(work: LectureWork, transcriptComplete: Boolean, canRetry: Boolean, known: Boolean = true): LectureStatusCopy = when (work) {
    LectureWork.Uploading -> LectureStatusCopy("Sending your recording", "A copy stays on this phone while Rin uploads it.")
    LectureWork.Processing -> if (!known) {
        LectureStatusCopy("Checking your recording", "Your recording is saved on this phone. Rin is checking where it is in processing.")
    } else if (transcriptComplete) {
        LectureStatusCopy("Making your notes", "Your transcript is available. Rin is turning it into notes.")
    } else {
        LectureStatusCopy("Transcribing your recording", "Your recording is saved on this phone. The transcript will appear when it’s ready.")
    }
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

internal val processingSteps = listOf("Uploading", "Transcribing", "Writing notes")

/** The lit step, from what is actually known: this phone sending, a transcript not yet complete, or notes pending. No guess before the server has been read. */
internal fun processingStep(work: LectureWork, known: Boolean, transcriptComplete: Boolean): Int? = when (work) {
    LectureWork.Uploading -> 0
    LectureWork.Processing -> if (!known) null else if (transcriptComplete) 2 else 1
    else -> null
}

internal fun stepPosition(step: Int) = "Step ${step + 1} of ${processingSteps.size}"

/**
 * How full the orb is, from 0 to 1, using only real signals: each completed stage fills a third, and the
 * upload stage fills its third in proportion to bytes actually sent. Transcription and notes report no
 * percentage, so they hold at their stage level instead of creeping.
 */
internal fun orbLevel(step: Int?, uploadFraction: Float?): Float = when (step) {
    0 -> (uploadFraction ?: 0f).coerceIn(0f, 1f) / 3f
    1 -> 1f / 3f
    2 -> 2f / 3f
    else -> 0f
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
