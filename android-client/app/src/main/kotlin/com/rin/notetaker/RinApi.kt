package com.rin.notetaker

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URI
import java.util.UUID

internal data class Course(val id: String, val name: String)
internal data class LectureContent(
    val status: String, val title: String, val notes: String, val transcript: String,
    val canRetryNotes: Boolean = false, val transcriptComplete: Boolean = false,
) {
    /** A finished note never changes, so once it is complete it stays on the phone. */
    val isComplete get() = status == "done" && transcriptComplete
}
internal data class Account(val id: String, val name: String, val courses: List<Course>)
internal data class Correction(val id: String, val wrong: String, val right: String)

internal class AudioProcessingFailed : IllegalStateException("Audio processing failed on the server. Your recording is still on this device.")

internal class RinApi(apiAddress: String, authAddress: String, private val devStudent: String? = null) {
    private val api = address(apiAddress)
    private val auth = address(authAddress)
    private var session: String? = null
    private var jwt: String? = null
    private var jwtUntil = 0L
    val identity = "$api|$auth"

    init {
        require(devStudent == null || BuildConfig.DEBUG) { "Dev accounts exist only in debug builds." }
    }

    fun signIn(email: String, password: String): Account {
        val response = json("$auth/api/auth/sign-in/email", "Sign in", body = JSONObject().put("email", email).put("password", password))
        session = response.second?.takeIf(String::isNotBlank) ?: error("The sign-in server did not return a session.")
        jwt = null
        return account()
    }

    /** Debug only: the backend must run with AUTH_ALLOW_INSECURE_DEV=true. Skips sign-in entirely. */
    fun devAccount(): Account = account()

    internal fun account(): Account {
        val profile = JSONObject(get("/me"))
        val units = JSONArray(get("/units"))
        val courses = List(units.length()) { i -> units.getJSONObject(i).let { Course(it.getString("id"), it.getString("name")) } }
        return Account(profile.getString("id"), profile.getString("name"), courses)
    }

    /** Creates a course if it does not exist yet. A 409 means it is already there, which is fine. */
    fun ensureUnit(id: String, name: String) {
        val connection = connect("$api/units")
        try {
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.setRequestProperty("Authorization", authorization())
            connection.outputStream.use { it.write(JSONObject().put("id", id).put("name", name).toString().toByteArray(Charsets.UTF_8)) }
            val status = connection.responseCode
            if (status !in 200..299 && status != 409) error("Could not prepare your Inbox (HTTP $status).")
        } finally {
            connection.disconnect()
        }
    }

    fun createLecture(unit: String): String = post("/transcripts", "Create lecture", JSONObject().put("unit_id", unit)).getString("id")

    fun sendLecture(id: String, audio: File, onUploadProgress: (Float) -> Unit = {}) {
        val base = "/transcripts/${UUID.fromString(id)}"
        val part = post("$base/segments", "Register audio", JSONObject().put("seq", 0).put("filename", "lecture.m4a"))
        if (part.optString("status") == "failed") throw AudioProcessingFailed()
        part.optJSONObject("upload")?.let { form ->
            upload(form, audio, onUploadProgress)
            val job = UUID.fromString(part.getString("job_id"))
            val confirmed = post("/jobs/$job/uploaded", "Confirm audio", JSONObject())
            val status = confirmed.optString("status")
            if (status == "failed") throw AudioProcessingFailed()
            check(status in setOf("queued", "processing", "done")) { "The server did not accept this audio." }
        }
        finishLecture(id)
    }

    fun finishLecture(id: String) {
        post("/transcripts/${UUID.fromString(id)}/finish", "Finish lecture", JSONObject().put("expected_segments", 1))
    }

    fun deleteTranscripts(ids: List<String>) {
        val transcriptIds = ids.map { UUID.fromString(it).toString() }.distinct()
        transcriptIds.chunked(100).forEach { batch ->
            json("$api/transcripts/bulk-delete", "Delete uploaded notes", authorization(),
                JSONObject().put("transcript_ids", JSONArray(batch)),
                conflictMessage = "A note is still processing. Try again later. Nothing was deleted from this phone.")
        }
    }

    /** Every transcript this account still has on the server. An id missing here was deleted, possibly from another device. */
    fun transcriptPreviews(): Map<String, LectureContent> {
        val results = mutableMapOf<String, LectureContent>()
        val pageSize = 100
        var offset = 0
        while (true) {
            val rows = JSONArray(get("/transcripts?limit=$pageSize&offset=$offset"))
            for (i in 0 until rows.length()) {
                val row = rows.getJSONObject(i)
                val id = row.getString("id")
                results[id] = LectureContent(row.optString("status"), row.text("title"), row.text("preview"), "")
            }
            if (rows.length() < pageSize) break
            offset += pageSize
        }
        return results
    }

    fun content(id: String): LectureContent {
        val base = "/transcripts/${UUID.fromString(id)}"
        // Notes finish last. Read them first so a newer success can't hide an older partial transcript.
        val notes = JSONObject(get("$base/notes"))
        val transcript = JSONObject(get(base))
        val segments = transcript.optJSONArray("segments") ?: JSONArray()
        val segmentStatuses = List(segments.length()) { segments.getJSONObject(it).optString("status") }
        val failed = "failed" in segmentStatuses
        val notesStatus = notes.optString("status")
        return LectureContent(if (failed) "failed" else notesStatus, notes.text("title"),
            notes.text("notes"), transcript.text("full_text"), canRetryNotes = !failed && notesStatus == "failed",
            transcriptComplete = segmentStatuses.isNotEmpty() && segmentStatuses.all { it == "done" })
    }

    fun topics(unit: String): List<Topic> = parseTopics(JSONArray(get("/topics?unit_id=${enc(unit)}&limit=100")), unit)

    fun papers(unit: String): List<PaperRow> = parsePapers(JSONArray(get("/papers?unit_id=${enc(unit)}&limit=100")))

    fun topicDetail(id: String): TopicDetail = parseTopicDetail(JSONObject(get("/topics/${UUID.fromString(id)}?limit=100")))

    fun paperQuestions(id: String): List<TopicQuestion> {
        val paperId = UUID.fromString(id).toString()
        return buildList {
            for (offset in 0..500 step 100) {
                val body = JSONObject(get("/papers/$paperId/questions?limit=100&offset=$offset"))
                require(body.getString("id") == paperId)
                val page = parseQuestions(body.getJSONArray("questions"), paperId)
                addAll(page)
                if (page.size < 100) break
            }
        }
    }

    fun paperSourcePage(paperId: String, page: Int, questionId: String? = null): PaperSourcePage? {
        require(page in 1..MAX_PAPER_SOURCE_PAGES)
        val id = UUID.fromString(paperId)
        val path = if (questionId == null) "/papers/$id/source-pages/$page"
            else "/papers/$id/questions/${UUID.fromString(questionId)}/source-page"
        val connection = connect("$api$path")
        try {
            connection.setRequestProperty("Accept", "image/png")
            connection.setRequestProperty("Authorization", authorization())
            val status = verify(connection, "Load source page")
            if (status == HttpURLConnection.HTTP_NO_CONTENT && questionId != null) return null
            check(status == HttpURLConnection.HTTP_OK && connection.contentType == "image/png")
            val count = connection.getHeaderField("X-Source-Page-Count").toIntOrNull() ?: error("Missing page count")
            val number = connection.getHeaderField("X-Source-Page").toIntOrNull() ?: error("Missing page number")
            require(validPaperSourcePage(number, count) && (questionId != null || number == page))
            val png = connection.inputStream.use(::readPaperSourceImage)
            val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
            android.graphics.BitmapFactory.decodeByteArray(png, 0, png.size, bounds)
            require(bounds.outWidth in 1..1600 && bounds.outHeight in 1..1600)
            val image = checkNotNull(android.graphics.BitmapFactory.decodeByteArray(png, 0, png.size))
            return PaperSourcePage(number, count, image)
        } finally {
            connection.disconnect()
        }
    }

    fun paperJobStatus(jobId: String): String = JSONObject(get("/jobs/${UUID.fromString(jobId)}")).getString("status")

    private fun enc(value: String) = java.net.URLEncoder.encode(value, "UTF-8")

    private fun token(): String {
        jwt?.takeIf { System.currentTimeMillis() < jwtUntil }?.let { return it }
        val credential = session ?: error("Sign in to send recordings.")
        val result = JSONObject(json("$auth/api/auth/token", "Refresh sign-in", authorization = "Bearer $credential").first).getString("token")
        jwt = result
        jwtUntil = System.currentTimeMillis() + 10 * 60 * 1000
        return result
    }

    private fun authorization() = devStudent?.let { "Dev $it" } ?: "Bearer ${token()}"
    private fun get(path: String) = json("$api$path", "Load lecture data", authorization = authorization()).first

    /** The student's own dictionary of corrections, applied by the server to every note. */
    fun corrections(): List<Correction> {
        val rows = JSONArray(get("/corrections"))
        return List(rows.length()) { i -> rows.getJSONObject(i).let { Correction(it.getString("id"), it.text("wrong"), it.text("right")) } }
    }

    fun addCorrection(wrong: String, right: String): Correction {
        val row = post("/corrections", "Save correction", JSONObject().put("wrong", wrong).put("right", right))
        return Correction(row.getString("id"), row.text("wrong"), row.text("right"))
    }

    fun deleteCorrection(id: String) {
        json("$api/corrections/${UUID.fromString(id)}", "Remove correction", authorization(), delete = true)
    }
    private fun post(path: String, label: String, body: JSONObject) = JSONObject(json("$api$path", label, authorization(), body).first)

    private fun json(
        url: String, label: String, authorization: String? = null, body: JSONObject? = null,
        conflictMessage: String? = null, delete: Boolean = false,
    ): Pair<String, String?> {
        val connection = connect(url)
        try {
            connection.setRequestProperty("Accept", "application/json")
            authorization?.let { connection.setRequestProperty("Authorization", it) }
            if (delete) connection.requestMethod = "DELETE"
            body?.let {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { stream -> stream.write(it.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = verify(connection, label, conflictMessage)
            val response = if (status == HttpURLConnection.HTTP_NO_CONTENT) "" else connection.inputStream.bufferedReader().use { it.readText() }
            return response to connection.getHeaderField("set-auth-token")
        } finally {
            connection.disconnect()
        }
    }

    /** A signed form from the server: where to send the file and the fields that must precede it. */
    internal class UploadTicket(val form: JSONObject, val paperId: String = "", val jobId: String = "")

    /** Registers a past paper (a new paper each call, so callers keep the ticket instead of registering again). */
    fun createPaper(unit: String, year: Int, filename: String): UploadTicket {
        val body = post("/papers", "Add paper", JSONObject().put("unit_id", unit).put("year", year).put("filename", filename))
        return UploadTicket(body.getJSONObject("upload"), body.getString("paper_id"), UUID.fromString(body.getString("job_id")).toString())
    }

    internal class PaperRetry(val jobId: String, val ticket: UploadTicket?)

    fun retryPaper(paperId: String): PaperRetry {
        val id = UUID.fromString(paperId).toString()
        val body = post("/papers/$id/retry", "Retry paper", JSONObject())
        require(body.getString("paper_id") == id)
        val jobId = UUID.fromString(body.getString("job_id")).toString()
        val status = body.getString("status")
        val ticket = when (status) {
            "reselect" -> UploadTicket(body.getJSONObject("upload"), id, jobId)
            "queued", "processing", "done" -> null
            else -> error("Unexpected paper retry state")
        }
        return PaperRetry(jobId, ticket)
    }

    fun uploadPaper(ticket: UploadTicket, pdf: File, onProgress: (Float) -> Unit = {}) =
        upload(ticket.form, pdf, "paper.pdf", "application/pdf", onProgress)

    /** Queues the uploaded file for the worker. */
    fun confirmUploaded(jobId: String) {
        post("/jobs/${UUID.fromString(jobId)}/uploaded", "Confirm upload", JSONObject())
    }

    private fun upload(form: JSONObject, audio: File, onProgress: (Float) -> Unit) =
        upload(form, audio, "lecture.m4a", "audio/mp4", onProgress)

    private fun upload(form: JSONObject, audio: File, fileName: String, contentType: String, onProgress: (Float) -> Unit) {
        val connection = connect(form.getString("url"))
        val boundary = "rin-${UUID.randomUUID()}"
        val fields = form.getJSONObject("fields")
        val header = buildString {
            for (key in fields.keys()) {
                require(key.matches(Regex("[A-Za-z0-9_-]+"))) { "The server gave an invalid upload field." }
                append("--$boundary\r\nContent-Disposition: form-data; name=\"$key\"\r\n\r\n${fields.getString(key)}\r\n")
            }
            append("--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"$fileName\"\r\n")
            append("Content-Type: $contentType\r\n\r\n")
        }.toByteArray(Charsets.UTF_8)
        val footer = "\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8)
        try {
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            connection.setFixedLengthStreamingMode(header.size + audio.length() + footer.size)
            connection.outputStream.use { stream: OutputStream ->
                stream.write(header)
                val meter = UploadMeter(audio.length(), onProgress)
                audio.inputStream().use { input ->
                    val buffer = ByteArray(16 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        stream.write(buffer, 0, read)
                        meter.add(read)
                    }
                }
                stream.write(footer)
            }
            verify(connection, "Upload audio")
        } finally {
            connection.disconnect()
        }
    }

    private fun verify(connection: HttpURLConnection, label: String, conflictMessage: String? = null): Int {
        val status = connection.responseCode
        if (status == HttpURLConnection.HTTP_CONFLICT && conflictMessage != null) error(conflictMessage)
        if (status !in 200..299) error("$label failed (HTTP $status)." + if (status == 401) " Check your sign-in." else "")
        return status
    }

    private fun connect(url: String): HttpURLConnection = (checkedUri(url).toURL().openConnection() as HttpURLConnection).apply {
        instanceFollowRedirects = false
        connectTimeout = 12_000
        readTimeout = 30_000
    }

    private fun address(value: String): String {
        val uri = checkedUri(value.trim())
        require(uri.rawQuery == null && uri.rawPath.trim('/') == "") { "Use the server origin, without a path or query." }
        return "${uri.scheme}://${uri.rawAuthority}".lowercase()
    }

    private fun checkedUri(value: String): URI {
        val uri = runCatching { URI(value) }.getOrElse { error("Enter a valid server URL.") }
        val isLocalDebug = BuildConfig.DEBUG && uri.scheme == "http" && uri.host in setOf("10.0.2.2", "127.0.0.1", "localhost")
        require(uri.host != null && uri.rawUserInfo == null && uri.rawFragment == null && (uri.scheme == "https" || isLocalDebug)) {
            "Use HTTPS for the server and audio storage. Local emulator HTTP is available in debug builds."
        }
        return uri
    }

    private fun JSONObject.text(key: String): String = if (isNull(key)) "" else optString(key)
}
