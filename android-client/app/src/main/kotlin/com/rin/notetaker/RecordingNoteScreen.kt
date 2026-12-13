package com.rin.notetaker

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.lerp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.hideFromAccessibility
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.paneTitle
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlin.math.roundToInt

/** Both anchors are in root coordinates; neither screen owns a separate copy of the live orb. */
@Composable
internal fun RecordingNoteScene(
    recording: Long?,
    travel: State<Float>,
    recordAnchor: Offset?,
    readAmplitude: () -> Int,
    readVerticalDrift: () -> Float,
    onStop: () -> Unit,
    readout: @Composable () -> Unit,
) {
    val active = recording != null
    var sceneOrigin by remember { mutableStateOf(Offset.Zero) }
    var noteAnchor by remember { mutableStateOf<Offset?>(null) }
    val focus = LocalFocusManager.current
    LaunchedEffect(active) { if (active) focus.clearFocus(force = true) }

    Box(Modifier.fillMaxSize().onGloballyPositioned { sceneOrigin = it.positionInRoot() }) {
        NewNoteScreen(
            active = active,
            modifier = Modifier.graphicsLayer { alpha = (travel.value * 1.6f).coerceIn(0f, 1f) },
            onOrbPositioned = { noteAnchor = it },
            onStop = onStop,
            readout = readout,
        )
        if (recordAnchor != null || noteAnchor != null) RecordingSignal(
            recording = recording,
            readAmplitude = readAmplitude,
            readVerticalDrift = readVerticalDrift,
            travel = travel,
            modifier = Modifier.absoluteOffset {
                val from = recordAnchor ?: noteAnchor ?: sceneOrigin
                val to = noteAnchor ?: from
                val center = lerp(from, to, travel.value.coerceIn(0f, 1f)) - sceneOrigin
                IntOffset((center.x - 28.dp.toPx()).roundToInt(), (center.y - 28.dp.toPx()).roundToInt())
            },
        )
    }
}

@Composable
private fun NewNoteScreen(
    active: Boolean,
    modifier: Modifier,
    onOrbPositioned: (Offset) -> Unit,
    onStop: () -> Unit,
    readout: @Composable () -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val haptic = LocalHapticFeedback.current
    val hapticsOn = LocalRinHaptics.current
    val accessibility = if (active) Modifier.semantics { paneTitle = "New note" }
        else Modifier.clearAndSetSemantics { hideFromAccessibility() }
    Column(modifier.fillMaxSize().background(colors.surface).then(accessibility)
        // Own hit-testing so taps outside Stop do not reach the library, including during the return.
        .pointerInput(Unit) { awaitPointerEventScope { while (true) awaitPointerEvent() } }
        .windowInsetsPadding(WindowInsets.safeDrawing).padding(horizontal = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Text("New note", Modifier.align(Alignment.Start).padding(vertical = 16.dp).semantics { heading() },
            style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        readout()
        Box(Modifier.weight(1f).fillMaxWidth().onGloballyPositioned {
            onOrbPositioned(it.positionInRoot() + Offset(it.size.width / 2f, it.size.height / 2f))
        })
        Column(Modifier.padding(bottom = 24.dp), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Recording", Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            RinButton("Stop recording", {
                if (hapticsOn) haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onStop()
            }, enabled = active)
        }
    }
}

@Composable
internal fun RecordingMicBadge(travel: State<Float>? = null, disabled: Boolean = false) {
    val fill = if (rinDark()) {
        if (disabled) Color(0xFF554F47) else Color(0xFF71695F)
    } else {
        if (disabled) Color(0xFF69635B) else MaterialTheme.colorScheme.onSurface
    }
    Box(Modifier.size(56.dp), contentAlignment = Alignment.Center) {
        Box(Modifier.matchParentSize().graphicsLayer {
            val scale = 1f - (travel?.value?.coerceIn(0f, 1f) ?: 0f) * (22f / 56f)
            scaleX = scale
            scaleY = scale
        }.background(fill, CircleShape))
        Glyph("mic", tint = Color.White)
    }
}
