package com.rin.notetaker

import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Shader
import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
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
 * One shaded sphere lives through the whole handoff. Stopping releases its envelope without
 * resetting the animation clock or reading from a stopped capture.
 */
@Composable
internal fun RecordingSignal(
    recording: Long?,
    readAmplitude: () -> Int,
    readVerticalDrift: () -> Float,
    travel: State<Float>,
    modifier: Modifier,
) {
    var level by remember { mutableFloatStateOf(0f) }
    var drift by remember { mutableFloatStateOf(0f) }
    var heard by remember { mutableStateOf(false) }
    var motionAllowed by remember { mutableStateOf(false) }
    val amplitudeSource by rememberUpdatedState(readAmplitude)
    val driftSource by rememberUpdatedState(readVerticalDrift)
    LaunchedEffect(recording) {
        if (recording == null) {
            level = 0f
            drift = 0f
            heard = false
            return@LaunchedEffect
        }
        val motionScale = coroutineContext[MotionDurationScale]
        var lastHeard: Long? = null
        while (true) {
            val peak = amplitudeSource().coerceIn(1, 32767)
            val signal = ((20f * log10(peak / 32767f) + 54f) / 48f).coerceIn(0f, 1f)
            level += (signal - level) * if (signal > level) .8f else .12f
            val now = android.os.SystemClock.elapsedRealtime()
            if (signal > HEARD_LEVEL) lastHeard = now
            heard = lastHeard?.let { now - it < 700 } ?: false
            motionAllowed = motionScale?.scaleFactor != 0f
            drift = driftSource().takeIf { it.isFinite() }?.coerceIn(-1f, 1f) ?: 0f
            delay(33)
        }
    }
    // Silence is a still orb. Only the envelope's release carries speech motion into the return.
    val awake by animateFloatAsState(if (heard && motionAllowed) 1f else 0f,
        if (heard) spring(dampingRatio = 1f, stiffness = 300f) else tween(600), label = "Awake")
    val energy by animateFloatAsState(level, spring(dampingRatio = 1f, stiffness = 500f), label = "Speech energy")
    val verticalDrift by animateFloatAsState(drift, spring(dampingRatio = 1f, stiffness = 170f), label = "Speech drift")
    val phase by rememberInfiniteTransition(label = "Orb drift").animateFloat(
        initialValue = 0f, targetValue = (2 * PI).toFloat(),
        animationSpec = infiniteRepeatable(tween(6000, easing = LinearEasing)), label = "Orb phase",
    )
    // A slow breath, like an inhale and exhale, and a ripple that leaves the orb every few seconds.
    val infinite = rememberInfiniteTransition(label = "Orb life")
    val breath by infinite.animateFloat(0f, 1f, infiniteRepeatable(tween(2400, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "Breath")
    val ripple by infinite.animateFloat(0f, 1f, infiniteRepeatable(tween(2800, easing = LinearEasing)), label = "Ripple")
    val palette = if (rinDark()) pearlPalette else warmPalette
    val haloPaint = remember(palette) {
        val stops = FloatArray(33) { it / 32f }
        val colors = IntArray(33) { i ->
            val falloff = ((exp(-4.5f * stops[i] * stops[i]) - exp(-4.5f)) / (1f - exp(-4.5f))).coerceIn(0f, 1f)
            android.graphics.Color.argb((falloff * 255).toInt(), android.graphics.Color.red(palette.halo),
                android.graphics.Color.green(palette.halo), android.graphics.Color.blue(palette.halo))
        }
        Paint(Paint.ANTI_ALIAS_FLAG or Paint.DITHER_FLAG).apply { shader = RadialGradient(0f, 0f, 1f, colors, stops, Shader.TileMode.CLAMP) }
    }
    Box(modifier.offset {
        val lift = if (motionAllowed) 12.dp.toPx() * verticalDrift * awake * travel.value.coerceIn(0f, 1f) else 0f
        IntOffset(0, -lift.roundToInt())
    }.size(56.dp)) {
        Canvas(Modifier.matchParentSize()) {
            val presence = travel.value.coerceIn(0f, 1f)
            if (presence == 0f) return@Canvas
            val alive = if (motionAllowed) awake * presence else 0f
            val moving = alive > 0f
            val voice = if (moving) energy * alive else 0f
            val breathAmount = if (moving) breath * alive else 0f
            val center = Offset(size.width / 2, size.height / 2)
            val radius = (28f + 14f * presence + 8f * voice + 4f * breathAmount).dp.toPx()
            drawHalo(haloPaint, center, radius * (2.9f + .5f * breathAmount + voice), presence * (.5f + .12f * breathAmount + .4f * voice))
            if (moving) {
                for (k in 0..1) {
                    val t = (ripple + k * .5f) % 1f
                    val fade = (1f - t) * (1f - t)
                    drawCircle(Color(palette.halo).copy(alpha = (fade * (.26f + .36f * voice) * alive).coerceIn(0f, 1f)), radius = radius * (1.06f + 1.45f * t),
                        center = center, style = androidx.compose.ui.graphics.drawscope.Stroke((1f + 2.5f * (1f - t)).dp.toPx()))
                }
            }
            scale(1f + .05f * breathAmount + .06f * voice, 1f - .04f * breathAmount - .03f * voice, pivot = center) {
                drawOrb(palette, center, radius, if (moving) phase else 0f, voice, presence, alive)
            }
        }
        RecordingMicBadge(travel = travel)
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
    // Low-frequency harmonics deform the edge; voice raises their amplitude. Integer frequencies loop seamlessly.
    val wobble = 0.045f * alive + 0.08f * voice
    val body = Path().apply {
        val steps = 120
        for (i in 0..steps) {
            val a = (2 * PI * i / steps).toFloat()
            val deform = (sin(3 * a + phase) + .6f * sin(5 * a - 2 * phase + 1.7f) + .45f * sin(2 * a + phase + .6f)) / 2.05f
            val rr = r * (1f + wobble * deform)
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
