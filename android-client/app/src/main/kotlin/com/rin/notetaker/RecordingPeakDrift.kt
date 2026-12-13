package com.rin.notetaker

import kotlin.math.abs
import kotlin.math.log10

/** Turns the recorder's peak envelope into expressive motion; it does not detect speech or pitch. */
internal class RecordingPeakDrift {
    private var fast = 0f
    private var baseline = 0f

    /** Call at the meter's ~33 ms cadence. Returns a signed visual offset, positive up. */
    fun update(peak: Int): Float {
        // A fixed -42 dBFS gate keeps low-level input from driving drift.
        val fraction = peak.coerceIn(1, 32767) / 32767f
        val level = (1f + 20f * log10(fraction) / 42f).coerceAtLeast(0f)
        fast += (level - fast) * .35f
        baseline += (level - baseline) * .07f
        // Rise/fall against a slower baseline adds an accent. Weight it by the fast envelope so pauses settle.
        val offset = (fast - baseline) * fast * 5f
        return if (abs(offset) < .01f) 0f else offset.coerceIn(-1f, 1f)
    }
}
