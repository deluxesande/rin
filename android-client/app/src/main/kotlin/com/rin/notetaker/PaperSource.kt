package com.rin.notetaker

import android.graphics.Bitmap
import java.io.ByteArrayOutputStream
import java.io.InputStream

internal const val MAX_PAPER_SOURCE_PAGES = 100
internal const val MAX_PAPER_SOURCE_BYTES = 8 * 1024 * 1024

internal class PaperSourcePage(val number: Int, val count: Int, val image: Bitmap)

internal fun validPaperSourcePage(number: Int, count: Int): Boolean =
    count in 1..MAX_PAPER_SOURCE_PAGES && number in 1..count

internal fun readPaperSourceImage(input: InputStream): ByteArray {
    val bytes = ByteArrayOutputStream()
    val buffer = ByteArray(16 * 1024)
    while (true) {
        val read = input.read(buffer)
        if (read < 0) break
        require(bytes.size() + read <= MAX_PAPER_SOURCE_BYTES)
        bytes.write(buffer, 0, read)
    }
    val png = bytes.toByteArray()
    val signature = byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10)
    require(png.size > signature.size && signature.indices.all { png[it] == signature[it] })
    return png
}
