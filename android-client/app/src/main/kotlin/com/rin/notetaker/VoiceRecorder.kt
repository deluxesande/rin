package com.rin.notetaker

import android.content.Context
import android.media.MediaMetadataRetriever
import android.media.MediaRecorder
import android.os.Build
import android.util.AtomicFile
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.util.UUID

internal data class Lecture(
    val id: String,
    val createdAt: Long,
    val unit: String = "",
    val owner: String = "",
    val remoteId: String = "",
    val submitted: Boolean = false,
    val folder: String = "",  // display folder or course; blank means it files under unit
    val saved: LectureContent? = null,  // a finished note, kept on the phone once complete
    val audioFailed: Boolean = false,  // the server rejected this segment permanently before submission finished
)

internal class LectureStore(context: Context) {
    private val root = File(context.filesDir, "lectures").apply { mkdirs() }

    fun audio(id: String) = File(root, "$id.m4a")

    fun durationMs(id: String): Long? = runCatching {
        val metadata = MediaMetadataRetriever()
        try {
            metadata.setDataSource(audio(id).absolutePath)
            metadata.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()?.takeIf { it >= 0 }
        } finally {
            metadata.release()
        }
    }.getOrNull()

    // Deleting is recoverable until purge: files are renamed aside, not removed.
    fun trash(id: String) = listOf("m4a", "json").forEach { File(root, "$id.$it").renameTo(File(root, "$id.$it.trashed")) }
    fun restore(id: String) = listOf("m4a", "json").forEach { File(root, "$id.$it.trashed").renameTo(File(root, "$id.$it")) }
    fun purge(id: String) = listOf("m4a", "json").forEach { File(root, "$id.$it.trashed").delete() }
    fun purgeAllTrashed() = root.listFiles().orEmpty().filter { it.name.endsWith(".trashed") }.forEach { it.delete() }

    fun deletePermanently(id: String) {
        Files.deleteIfExists(audio(id).toPath())
        listOf(".json", ".json.bak", ".json.new").forEach { Files.deleteIfExists(File(root, id + it).toPath()) }
    }

    fun newLecture() = Lecture(UUID.randomUUID().toString(), System.currentTimeMillis())

    fun save(lecture: Lecture) {
        val file = AtomicFile(File(root, "${lecture.id}.json"))
        val stream = file.startWrite()
        try {
            val data = JSONObject().put("created", lecture.createdAt).put("unit", lecture.unit)
                .put("owner", lecture.owner).put("remote", lecture.remoteId).put("submitted", lecture.submitted).put("folder", lecture.folder)
                .put("audioFailed", lecture.audioFailed)
            lecture.saved?.takeIf { it.isComplete }?.let { note ->
                data.put("saved", JSONObject().put("title", note.title).put("notes", note.notes).put("transcript", note.transcript))
            }
            stream.write(data.toString().toByteArray(Charsets.UTF_8))
            file.finishWrite(stream)
        } catch (error: Exception) {
            file.failWrite(stream)
            throw error
        }
    }

    fun list(): List<Lecture> = root.listFiles().orEmpty().filter { it.extension == "m4a" && it.length() > 0 }.mapNotNull { file ->
        val id = file.nameWithoutExtension
        val data = runCatching { JSONObject(AtomicFile(File(root, "$id.json")).readFully().decodeToString()) }.getOrNull()
        // Without a valid ownership record, keep the audio but never offer it for upload.
        if (data == null || !data.has("owner")) return@mapNotNull null
        val saved = data.optJSONObject("saved")?.let { note ->
            LectureContent("done", note.optString("title"), note.optString("notes"), note.optString("transcript"), transcriptComplete = true)
        }
        Lecture(id, data.optLong("created", file.lastModified()), data.optString("unit"),
            data.getString("owner"), data.optString("remote"), data.optBoolean("submitted"), data.optString("folder"), saved, data.optBoolean("audioFailed"))
    }.sortedByDescending { it.createdAt }
}

internal class VoiceRecorder(private val context: Context, private val store: LectureStore) {
    private var recorder: MediaRecorder? = null
    private var active: Lecture? = null

    @Suppress("DEPRECATION")
    fun start(unit: String, owner: String, device: android.media.AudioDeviceInfo?, onLimitOrError: (Boolean) -> Unit): Lecture {
        check(active == null)
        val lecture = store.newLecture().copy(unit = unit, owner = owner)
        store.save(lecture)
        val target = File(store.audio(lecture.id).path + ".part")
        val media = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(context) else MediaRecorder()
        try {
            media.setAudioSource(MediaRecorder.AudioSource.MIC)
            if (device != null && Build.VERSION.SDK_INT >= 28) media.setPreferredDevice(device)
            media.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            media.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            media.setAudioChannels(1)
            media.setAudioSamplingRate(44100)
            media.setAudioEncodingBitRate(64000)
            media.setMaxDuration(26 * 60 * 1000)
            media.setOutputFile(target.path)
            media.setOnInfoListener { _, what, _ ->
                if (recorder === media && what == MediaRecorder.MEDIA_RECORDER_INFO_MAX_DURATION_REACHED) onLimitOrError(false)
            }
            media.setOnErrorListener { _, _, _ -> if (recorder === media) onLimitOrError(true) }
            media.prepare()
            media.start()
            recorder = media
            active = lecture
            return lecture
        } catch (error: Exception) {
            media.release()
            target.delete()
            throw error
        }
    }

    fun peakAmplitude(): Int = try {
        recorder?.maxAmplitude ?: 0
    } catch (_: IllegalStateException) {
        0
    }

    fun stop(): Lecture? {
        val lecture = active ?: return null
        val media = checkNotNull(recorder)
        active = null
        recorder = null
        val finalized = store.audio(lecture.id)
        val target = File(finalized.path + ".part")
        try {
            media.stop()
        } finally {
            media.release()
        }
        check(target.length() > 0 && target.renameTo(finalized)) { "Could not finalize recording" }
        return lecture
    }
}
