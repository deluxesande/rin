package com.rin.notetaker

import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Shader
import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.log10
import kotlin.math.roundToInt
import kotlin.math.sin

private const val HEARD_LEVEL = 0.25f // about -42 dB on the meter below

private class OrbPalette(val highlight: Color, val light: Color, val body: Color, val edge: Color, val halo: Int)

private val warmPalette = OrbPalette(Color(0xFFFFF1CF), Color(0xFFFFD68C), Color(0xFFF2B35A), Color(0xFFC77B1E), 0xFFF2B35A.toInt())
private val pearlPalette = OrbPalette(Color.White, Color(0xFFF9F6EF), Color(0xFFD9D1C2), Color(0xFF9A9284), 0xFFF9F6EF.toInt())

/**
 * A shaded sphere that grows out of the mic button. Voice drives the edge deformation and the halo.
 * MediaRecorder reports peak amplitude, so the envelope uses a fast attack and slow release.
 */
@Composable
internal fun RecordingSignal(recording: Long?, readAmplitude: () -> Int, presence: Float, dark: Boolean, modifier: Modifier) {
    var level by remember { mutableFloatStateOf(0f) }
    var heard by remember { mutableStateOf(false) }
    var motionAllowed by remember { mutableStateOf(false) }
    val amplitudeSource by rememberUpdatedState(readAmplitude)
    LaunchedEffect(recording) {
        level = 0f
        heard = false
        if (recording == null) return@LaunchedEffect
        val motionScale = coroutineContext[MotionDurationScale]
        var envelope = 0f
        var lastHeard: Long? = null
        while (true) {
            val peak = amplitudeSource().coerceIn(1, 32767)
            val signal = ((20f * log10(peak / 32767f) + 54f) / 48f).coerceIn(0f, 1f)
            envelope += (signal - envelope) * if (signal > envelope) .8f else .12f
            level = envelope
            // Room hiss sits below the gate. Motion holds a moment after speech so short pauses don't flicker.
            val now = android.os.SystemClock.elapsedRealtime()
            if (signal > HEARD_LEVEL) lastHeard = now
            heard = lastHeard?.let { now - it < 700 } ?: false
            motionAllowed = motionScale?.scaleFactor != 0f
            delay(33)
        }
    }
    // Everything that moves is scaled by this: silence is a still orb, speech wakes it, a pause lets it settle.
    val awake by animateFloatAsState(if (heard && motionAllowed) 1f else 0f,
        if (heard) spring(dampingRatio = 1f, stiffness = 300f) else tween(600), label = "Awake")
    val energy by animateFloatAsState(level, spring(dampingRatio = 1f, stiffness = 500f), label = "Speech energy")
    val phase by rememberInfiniteTransition(label = "Orb drift").animateFloat(
        initialValue = 0f, targetValue = (2 * PI).toFloat(),
        animationSpec = infiniteRepeatable(tween(6000, easing = LinearEasing)), label = "Orb phase",
    )
    // A slow breath, like an inhale and exhale, and a ripple that leaves the orb every few seconds.
    val infinite = rememberInfiniteTransition(label = "Orb life")
    val breath by infinite.animateFloat(0f, 1f, infiniteRepeatable(tween(2400, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "Breath")
    val ripple by infinite.animateFloat(0f, 1f, infiniteRepeatable(tween(2800, easing = LinearEasing)), label = "Ripple")
    val palette = if (dark) pearlPalette else warmPalette
    val haloPaint = remember(palette) { haloPaintFor(palette) }
    Canvas(modifier) {
        val center = Offset(size.width / 2, size.height / 2)
        val alive = if (motionAllowed) awake else 0f
        val voice = if (alive > 0f) energy else 0f
        val breathing = if (alive > 0f) breath * alive else 0f
        val radius = (28f + 14f * presence + 8f * voice + 4f * breathing * presence).dp.toPx()
        drawHalo(haloPaint, center, radius * (2.9f + .5f * breathing + voice), presence * (.5f + .12f * breathing + .4f * voice))
        // Two soft ripples, half a cycle apart, widen and fade away from the orb; speech makes them brighter.
        if (alive > 0f) for (k in 0..1) {
            val t = (ripple + k * .5f) % 1f
            val fade = (1f - t) * (1f - t)
            drawCircle(Color(palette.halo).copy(alpha = (fade * (.26f + .36f * voice) * presence * alive).coerceIn(0f, 1f)), radius = radius * (1.06f + 1.45f * t),
                center = center, style = androidx.compose.ui.graphics.drawscope.Stroke((1f + 2.5f * (1f - t)).dp.toPx()))
        }
        // The body swells and softens with the breath, like something alive and warm under the surface.
        scale(1f + .05f * breathing * presence + .06f * voice, 1f - .04f * breathing * presence - .03f * voice, pivot = center) {
            drawOrb(palette, center, radius, if (alive > 0f) phase else 0f, voice, presence, alive)
        }
    }
}

private fun haloPaintFor(palette: OrbPalette): Paint {
    val stops = FloatArray(33) { it / 32f }
    val colors = IntArray(33) { i ->
        val falloff = ((exp(-4.5f * stops[i] * stops[i]) - exp(-4.5f)) / (1f - exp(-4.5f))).coerceIn(0f, 1f)
        android.graphics.Color.argb((falloff * 255).toInt(), android.graphics.Color.red(palette.halo),
            android.graphics.Color.green(palette.halo), android.graphics.Color.blue(palette.halo))
    }
    return Paint(Paint.ANTI_ALIAS_FLAG or Paint.DITHER_FLAG).apply { shader = RadialGradient(0f, 0f, 1f, colors, stops, Shader.TileMode.CLAMP) }
}

private val greyLightOrb = OrbPalette(Color(0xFFF1F1F1), Color(0xFFD7D7D7), Color(0xFFAEAEAE), Color(0xFF818181), 0xFFAEAEAE.toInt())
private val greyDarkOrb = OrbPalette(Color(0xFFD4D4D4), Color(0xFFB0B0B0), Color(0xFF878787), Color(0xFF595959), 0xFF878787.toInt())
private val warmDarkOrb = OrbPalette(Color(0xFFFFE4AB), Color(0xFFFFCA78), Color(0xFFE8A852), Color(0xFF9A5C25), 0xFFE8A852.toInt())

private fun blend(from: OrbPalette, to: OrbPalette, t: Float) = OrbPalette(
    androidx.compose.ui.graphics.lerp(from.highlight, to.highlight, t), androidx.compose.ui.graphics.lerp(from.light, to.light, t),
    androidx.compose.ui.graphics.lerp(from.body, to.body, t), androidx.compose.ui.graphics.lerp(from.edge, to.edge, t),
    androidx.compose.ui.graphics.lerp(Color(from.halo), Color(to.halo), t).toArgb(),
)

/**
 * The recording orb's own renderer (drawOrb: deforming outline, drifting shading, breathing, soft halo) in its muted
 * state while a lecture processes. [motion] sets how deformed, how fast and how warm it is. No ripple rings.
 */
@Composable
internal fun ProcessingOrb(motion: OrbMotion, dark: Boolean, modifier: Modifier = Modifier, radiusDp: Float = 24f) {
    // Still when animations are off, and also while the stage is unknown: motion must have data behind it.
    val moving = rememberCoroutineScope().coroutineContext[MotionDurationScale]?.scaleFactor != 0f && motion.alive
    val ease = tween<Float>(if (moving) 280 else 0, easing = CubicBezierEasing(.23f, 1f, .32f, 1f))
    val energy by animateFloatAsState(motion.energy, ease, label = "Orb energy")
    val tempo by animateFloatAsState(motion.tempo, ease, label = "Orb tempo")
    val warmth by animateFloatAsState(motion.warmth, ease, label = "Orb warmth")
    var phase by remember { mutableFloatStateOf(0f) }
    val tempoNow by rememberUpdatedState(tempo)
    // Each known stage gets three slow breaths and a matching drift, then the orb rests in its shape and warmth until the next stage.
    val breathing = remember(motion.stage) { Animatable(0f) }
    LaunchedEffect(motion.stage, moving) {
        if (!moving) { phase = 0f; return@LaunchedEffect }
        val end = withFrameNanos { it } + ORB_BREATH_CYCLES * 2L * ORB_BREATH_MS * 1_000_000L
        coroutineScope {
            launch {
                repeat(ORB_BREATH_CYCLES) {
                    breathing.animateTo(1f, tween(ORB_BREATH_MS, easing = FastOutSlowInEasing))
                    breathing.animateTo(0f, tween(ORB_BREATH_MS, easing = FastOutSlowInEasing))
                }
            }
            var last = withFrameNanos { it }
            while (last < end) {
                val now = withFrameNanos { it }
                phase = (phase + (now - last) / 1e9f * (2 * PI.toFloat() / 6f) * tempoNow) % (2 * PI.toFloat())
                last = now
            }
        }
    }
    val breath = if (moving) breathing.value else 0f
    val steps = (warmth * 20f).roundToInt()
    val palette = remember(steps, dark) {
        blend(if (dark) greyDarkOrb else greyLightOrb, if (dark) warmDarkOrb else warmPalette, steps / 20f)
    }
    val haloPaint = remember(palette) { haloPaintFor(palette) }
    Canvas(modifier) {
        val center = Offset(size.width / 2, size.height / 2)
        val breathing = if (moving) breath * (.5f + energy) else 0f
        val radius = ((24f + 2f * breathing) * radiusDp / 24f).dp.toPx()
        drawHalo(haloPaint, center, radius * (2.4f + .4f * breathing), .42f + .1f * breathing)
        scale(1f + .05f * breathing + .06f * energy, 1f - .04f * breathing - .03f * energy, pivot = center) {
            drawOrb(palette, center, radius, phase, energy, 1f, if (moving) 1f else 0f)
        }
    }
}

private fun DrawScope.drawHalo(paint: Paint, center: Offset, radius: Float, alpha: Float) {
    drawIntoCanvas { canvas ->
        val native = canvas.nativeCanvas
        native.save()
        native.translate(center.x, center.y)
        native.scale(radius, radius)
        paint.alpha = (alpha.coerceIn(0f, 1f) * 255).toInt()
        native.drawCircle(0f, 0f, 1f, paint)
        native.restore()
    }
}

private fun DrawScope.drawOrb(p: OrbPalette, c: Offset, r: Float, phase: Float, voice: Float, presence: Float, alive: Float) {
    // Keep a quiet, fixed contour. The gated harmonics wake with voice and settle back to it.
    val wobble = (0.045f + 0.19f * voice) * alive * presence
    val body = Path().apply {
        val steps = 120
        for (i in 0..steps) {
            val a = (2 * PI * i / steps).toFloat()
            val deform = (sin(3 * a + phase) + .6f * sin(5 * a - 2 * phase + 1.7f) + .45f * sin(2 * a + phase + .6f)) / 2.05f
            val quietContour = (0.033f * sin(3 * a + .6f) + 0.017f * sin(5 * a + 1.7f)) * presence
            val rr = r * (1f + quietContour + wobble * deform)
            val x = c.x + rr * cos(a)
            val y = c.y + rr * sin(a)
            if (i == 0) moveTo(x, y) else lineTo(x, y)
        }
        close()
    }
    val lit = Offset(c.x + (-.30f + .06f * alive * sin(phase)) * r, c.y + (-.34f + .05f * alive * cos(phase)) * r)
    clipPath(body) {
        drawRect(Brush.radialGradient(0f to p.highlight, .30f to p.light, .68f to p.body, 1f to p.edge, center = lit, radius = 1.55f * r),
            alpha = presence)
        // Bounce light from below keeps the lower rim warm instead of muddy.
        drawRect(Brush.radialGradient(0f to p.light.copy(alpha = .42f), 1f to Color.Transparent,
            center = Offset(c.x + .1f * r, c.y + .95f * r), radius = .85f * r), alpha = presence)
        // Soft core shadow gives the form volume.
        drawRect(Brush.radialGradient(.70f to Color.Transparent, 1f to p.edge.copy(alpha = .32f), center = c, radius = 1.04f * r), alpha = presence)
        // Specular highlight.
        scale(1f, .62f, Offset(c.x - .33f * r, c.y - .42f * r)) {
            drawCircle(Brush.radialGradient(0f to Color.White.copy(alpha = .78f), 1f to Color.Transparent,
                center = Offset(c.x - .33f * r, c.y - .42f * r), radius = .3f * r),
                radius = .3f * r, center = Offset(c.x - .33f * r, c.y - .42f * r), alpha = presence, blendMode = BlendMode.SrcOver)
        }
    }
}
