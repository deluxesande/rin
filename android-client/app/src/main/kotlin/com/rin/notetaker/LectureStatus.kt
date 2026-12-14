package com.rin.notetaker

internal enum class LectureWork {
    Uploading, Processing, UploadFailed, NotesFailed, TranscriptFailed,
}

internal data class LectureStatusCopy(val heading: String, val detail: String)

internal fun lectureStatusCopy(work: LectureWork, transcriptComplete: Boolean, canRetry: Boolean): LectureStatusCopy = when (work) {
    LectureWork.Uploading -> LectureStatusCopy("Sending your recording", "A copy stays on this phone while Rin uploads it.")
    LectureWork.Processing -> if (transcriptComplete) {
        LectureStatusCopy("Making your notes", "Your transcript is available. Rin is turning it into notes.")
    } else {
        LectureStatusCopy("Transcribing your recording", "Your recording is saved on this phone. The transcript will appear when it’s ready.")
    }
    LectureWork.UploadFailed -> LectureStatusCopy("Couldn’t send recording", if (canRetry) {
        "Your recording is saved on this phone. Check your connection, then try again."
    } else {
        "Your recording is saved on this phone. Check your account and available courses, then reopen this lecture to send it."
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
