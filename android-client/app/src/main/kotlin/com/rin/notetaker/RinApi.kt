package com.rin.notetaker

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URI
import java.util.UUID

internal data class Course(val id: String, val name: String)
internal data class LectureContent(val status: String, val title: String, val notes: String, val transcript: String)
internal data class Account(val id: String, val name: String, val courses: List<Course>)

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

    fun sendLecture(id: String, audio: File) {
        val base = "/transcripts/${UUID.fromString(id)}"
        val part = post("$base/segments", "Register audio", JSONObject().put("seq", 0).put("filename", "lecture.m4a"))
        if (part.optString("status") == "failed") error("Audio processing failed on the server. Your recording is still on this device.")
        part.optJSONObject("upload")?.let { form ->
            upload(form, audio)
            val job = UUID.fromString(part.getString("job_id"))
            val confirmed = post("/jobs/$job/uploaded", "Confirm audio", JSONObject())
            check(confirmed.optString("status") in setOf("queued", "processing", "done")) { "The server did not accept this audio." }
        }
        post("$base/finish", "Finish lecture", JSONObject().put("expected_segments", 1))
    }

    fun content(id: String): LectureContent {
        val base = "/transcripts/${UUID.fromString(id)}"
        val transcript = JSONObject(get(base))
        val notes = JSONObject(get("$base/notes"))
        val segments = transcript.optJSONArray("segments") ?: JSONArray()
        val failed = (0 until segments.length()).any { segments.getJSONObject(it).optString("status") == "failed" }
        return LectureContent(if (failed) "failed" else notes.optString("status"), notes.text("title"),
            notes.text("notes"), transcript.text("full_text"))
    }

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
    private fun post(path: String, label: String, body: JSONObject) = JSONObject(json("$api$path", label, authorization(), body).first)

    private fun json(url: String, label: String, authorization: String? = null, body: JSONObject? = null): Pair<String, String?> {
        val connection = connect(url)
        try {
            connection.setRequestProperty("Accept", "application/json")
            authorization?.let { connection.setRequestProperty("Authorization", it) }
            body?.let {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { stream -> stream.write(it.toString().toByteArray(Charsets.UTF_8)) }
            }
            verify(connection, label)
            return connection.inputStream.bufferedReader().use { it.readText() } to connection.getHeaderField("set-auth-token")
        } finally {
            connection.disconnect()
        }
    }

    private fun upload(form: JSONObject, audio: File) {
        val connection = connect(form.getString("url"))
        val boundary = "rin-${UUID.randomUUID()}"
        val fields = form.getJSONObject("fields")
        val header = buildString {
            for (key in fields.keys()) {
                require(key.matches(Regex("[A-Za-z0-9_-]+"))) { "The server gave an invalid upload field." }
                append("--$boundary\r\nContent-Disposition: form-data; name=\"$key\"\r\n\r\n${fields.getString(key)}\r\n")
            }
            append("--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"lecture.m4a\"\r\n")
            append("Content-Type: audio/mp4\r\n\r\n")
        }.toByteArray(Charsets.UTF_8)
        val footer = "\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8)
        try {
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            connection.setFixedLengthStreamingMode(header.size + audio.length() + footer.size)
            connection.outputStream.use { stream: OutputStream ->
                stream.write(header)
                audio.inputStream().use { it.copyTo(stream) }
                stream.write(footer)
            }
            verify(connection, "Upload audio")
        } finally {
            connection.disconnect()
        }
    }

    private fun verify(connection: HttpURLConnection, label: String) {
        val status = connection.responseCode
        if (status !in 200..299) error("$label failed (HTTP $status)." + if (status == 401) " Check your sign-in." else "")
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
