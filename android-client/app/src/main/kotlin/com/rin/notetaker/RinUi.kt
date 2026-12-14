package com.rin.notetaker

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateDp
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

private val settle = CubicBezierEasing(.23f, 1f, .32f, 1f)

/** A Reicon glyph on its 24 dp grid. Outline by default; the filled weight marks the current destination. */
@Composable
internal fun Glyph(
    name: String, label: String? = null, tint: Color = MaterialTheme.colorScheme.onSurface,
    size: Dp = 24.dp, filled: Boolean = false,
) {
    val icon = remember(name) { RinIcons.named(name) }
    val shapes = if (filled) icon.filled else icon.outline
    val paths = remember(shapes) {
        shapes.map { shape -> PathParser().parsePathString(shape.d).toPath().also { if (shape.evenOdd) it.fillType = PathFillType.EvenOdd } }
    }
    Canvas(Modifier.size(size).then(if (label == null) Modifier else Modifier.semantics { contentDescription = label })) {
        val unit = this.size.width / 24f
        scale(unit, unit, pivot = Offset.Zero) {
            shapes.forEachIndexed { i, shape ->
                withTransform({ scale(shape.scale, shape.scale, Offset.Zero) }) {
                    if (shape.stroke) drawPath(paths[i], tint, style = Stroke(shape.strokeWidth, cap = StrokeCap.Round, join = StrokeJoin.Round))
                    else drawPath(paths[i], tint)
                }
            }
        }
    }
}

/** Screen header: a quiet wordmark or title, with a soft round back control when the screen is a subpage. */
@Composable
internal fun RinHeader(title: String, onBack: (() -> Unit)?, actions: @Composable () -> Unit = {}) {
    val colors = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().statusBarsPadding().height(64.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        if (onBack != null) {
            Box(Modifier.size(44.dp).clip(CircleShape).background(colors.surfaceContainer)
                .clickable(role = Role.Button, onClickLabel = "Back", onClick = onBack), contentAlignment = Alignment.Center) {
                Glyph("back", "Back", size = 22.dp)
            }
            Spacer(Modifier.width(12.dp))
        }
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, maxLines = 1,
            overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
        actions()
    }
}

/** A pill field set into the page like a paper slot: no outline, it only lifts a little when focused. */
@Composable
internal fun RinSearchField(value: String, onValueChange: (String) -> Unit, placeholder: String, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    var focused by remember { mutableStateOf(false) }
    val fill by animateColorAsState(if (focused) colors.surfaceContainerHigh else colors.surfaceContainer, tween(180, easing = settle), label = "Search fill")
    Row(modifier.height(52.dp).clip(CircleShape).background(fill).padding(start = 18.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Glyph("search", tint = colors.onSurfaceVariant, size = 20.dp)
        Spacer(Modifier.width(12.dp))
        Box(Modifier.weight(1f)) {
            if (value.isEmpty()) Text(placeholder, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge, maxLines = 1)
            BasicTextField(value, onValueChange, Modifier.fillMaxWidth().onFocusChanged { focused = it.isFocused }
                .semantics { contentDescription = placeholder }, singleLine = true,
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = colors.onSurface), cursorBrush = SolidColor(colors.primary))
        }
        if (value.isNotEmpty()) Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClickLabel = "Clear search") { onValueChange("") },
            contentAlignment = Alignment.Center) { Glyph("close", "Clear search", tint = colors.onSurfaceVariant, size = 18.dp) }
    }
}

/** A pill with a sliding thumb. The thumb follows the selection with a critically damped spring, so it can be interrupted. */
@Composable
internal fun RinSegmented(
    selected: Int, onSelect: (Int) -> Unit, descriptions: List<String>, itemWidth: Dp, modifier: Modifier = Modifier,
    itemHeight: Dp = 40.dp, item: @Composable (index: Int, selected: Boolean, ink: Color) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val thumb by animateDpAsState(itemWidth * selected, spring(dampingRatio = 1f, stiffness = 520f), label = "Thumb")
    Box(modifier.clip(CircleShape).background(colors.surfaceContainer).padding(3.dp).selectableGroup()) {
        Box(Modifier.offset(x = thumb).size(itemWidth, itemHeight).background(colors.onSurface, CircleShape))
        Row {
            descriptions.forEachIndexed { i, description ->
                val ink by animateColorAsState(if (i == selected) colors.surface else colors.onSurfaceVariant, tween(160), label = "Segment ink")
                Box(Modifier.size(itemWidth, itemHeight).clip(CircleShape)
                    .selectable(selected = i == selected, role = Role.RadioButton, onClick = { onSelect(i) })
                    .semantics { contentDescription = description }, contentAlignment = Alignment.Center) { item(i, i == selected, ink) }
            }
        }
    }
}

@Composable
internal fun RinViewToggle(listView: Boolean, onChange: (Boolean) -> Unit, modifier: Modifier = Modifier) {
    RinSegmented(if (listView) 1 else 0, { onChange(it == 1) }, listOf("Grid view", "List view"), 44.dp, modifier, itemHeight = 40.dp) { i, _, ink ->
        Glyph(if (i == 0) "grid" else "list", tint = ink, size = 20.dp)
    }
}

@Composable
internal fun RinTabs(labels: List<String>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    RinSegmented(selected, onSelect, labels, 116.dp, modifier, itemHeight = 40.dp) { i, _, ink ->
        Text(labels[i], color = ink, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
    }
}

internal enum class RinButtonKind { Primary, Soft, Text }

@Composable
internal fun RinButton(
    text: String, onClick: () -> Unit, modifier: Modifier = Modifier, kind: RinButtonKind = RinButtonKind.Primary,
    enabled: Boolean = true, icon: String? = null,
) {
    val colors = MaterialTheme.colorScheme
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val press by animateFloatAsState(if (pressed) .97f else 1f, spring(dampingRatio = 1f, stiffness = 700f), label = "Press")
    val fill = when (kind) { RinButtonKind.Primary -> colors.onSurface; RinButtonKind.Soft -> colors.surfaceContainerHigh; RinButtonKind.Text -> Color.Transparent }
    val ink = when (kind) { RinButtonKind.Primary -> colors.surface; RinButtonKind.Soft -> colors.onSurface; RinButtonKind.Text -> colors.primary }
    Row(modifier.heightIn(min = 48.dp).graphicsLayer { scaleX = press; scaleY = press; alpha = if (enabled) 1f else .4f }
        .clip(CircleShape).background(fill)
        .clickable(interactionSource = interaction, indication = null, enabled = enabled, role = Role.Button, onClick = onClick)
        .padding(horizontal = if (kind == RinButtonKind.Text) 12.dp else 24.dp),
        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) { Glyph(icon, tint = ink, size = 18.dp); Spacer(Modifier.width(8.dp)) }
        Text(text, color = ink, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
internal fun RinField(
    label: String, value: String, onValueChange: (String) -> Unit, modifier: Modifier = Modifier,
    keyboardType: KeyboardType = KeyboardType.Text, secret: Boolean = false,
) {
    val colors = MaterialTheme.colorScheme
    var focused by remember { mutableStateOf(false) }
    val fill by animateColorAsState(if (focused) colors.surfaceContainerHigh else colors.surfaceContainer, tween(180, easing = settle), label = "Field fill")
    Column(modifier) {
        Text(label, Modifier.padding(start = 4.dp, bottom = 6.dp), color = colors.onSurfaceVariant, style = MaterialTheme.typography.labelMedium)
        Box(Modifier.fillMaxWidth().heightIn(min = 52.dp).clip(RoundedCornerShape(16.dp)).background(fill).padding(horizontal = 16.dp),
            contentAlignment = Alignment.CenterStart) {
            BasicTextField(value, onValueChange, Modifier.fillMaxWidth().onFocusChanged { focused = it.isFocused }
                .semantics { contentDescription = label }, singleLine = true,
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = colors.onSurface), cursorBrush = SolidColor(colors.primary),
                keyboardOptions = KeyboardOptions(keyboardType = if (secret) KeyboardType.Password else keyboardType),
                visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None)
        }
    }
}

@Composable
internal fun RinChoiceRow(label: String, selected: Boolean, enabled: Boolean, onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val fill by animateColorAsState(if (selected) colors.primaryContainer else colors.surface, tween(180, easing = settle), label = "Choice fill")
    Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).clip(RoundedCornerShape(16.dp)).background(fill)
        .selectable(selected = selected, enabled = enabled, role = Role.RadioButton, onClick = onClick).padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), color = if (selected) colors.onPrimaryContainer else colors.onSurface, style = MaterialTheme.typography.bodyLarge)
        if (selected) Glyph("check", tint = colors.onPrimaryContainer, size = 20.dp)
    }
}

/** A library row: a paper-colored tile for the icon, then title and detail. */
@Composable
internal fun RinListRow(icon: String, title: String, detail: String, onMore: (() -> Unit)? = null, onOpen: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).combinedClickable(role = Role.Button, onClick = onOpen, onLongClick = onMore).padding(vertical = 8.dp, horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(48.dp).clip(RoundedCornerShape(14.dp)).background(colors.surfaceContainer), contentAlignment = Alignment.Center) {
            Glyph(icon, tint = colors.onSurface, size = 22.dp)
        }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            Text(detail, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodySmall, maxLines = 1,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
        }
        if (onMore != null) Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClickLabel = "More actions", onClick = onMore),
            contentAlignment = Alignment.Center) { Glyph("more", "More actions", tint = colors.onSurfaceVariant, size = 22.dp) }
    }
}

@Composable
internal fun RinProgress(modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    val travel by rememberInfiniteTransition(label = "Progress").animateFloat(0f, 1f,
        infiniteRepeatable(tween(1300, easing = LinearEasing), RepeatMode.Restart), label = "Progress travel")
    Canvas(modifier.fillMaxWidth().height(3.dp)) {
        drawRect(colors.surfaceContainerHigh)
        val segment = size.width * .35f
        drawRoundRect(colors.onSurface, Offset(-segment + (size.width + segment) * travel, 0f), androidx.compose.ui.geometry.Size(segment, size.height),
            androidx.compose.ui.geometry.CornerRadius(size.height / 2))
    }
}

/** A pill switch whose thumb slides on a critically damped spring. */
@Composable
internal fun RinSwitch(checked: Boolean, onChange: (Boolean) -> Unit, label: String) {
    val colors = MaterialTheme.colorScheme
    val travel by animateDpAsState(if (checked) 22.dp else 0.dp, spring(dampingRatio = 1f, stiffness = 600f), label = "Switch thumb")
    val track by animateColorAsState(if (checked) colors.onSurface else colors.surfaceContainerHigh, tween(180), label = "Switch track")
    Box(Modifier.size(width = 52.dp, height = 30.dp).clip(CircleShape).background(track)
        .selectable(selected = checked, role = Role.Switch, onClick = { onChange(!checked) })
        .semantics { contentDescription = label }.padding(3.dp)) {
        Box(Modifier.offset(x = travel).size(24.dp).background(if (checked) colors.surface else colors.onSurfaceVariant, CircleShape))
    }
}

/** A centred empty state: an icon tile that floats gently, a title, and at most one short line. */
@Composable
internal fun RinEmptyState(icon: String, title: String, body: String? = null, action: @Composable () -> Unit = {}) {
    val colors = MaterialTheme.colorScheme
    val float by rememberInfiniteTransition(label = "Empty float").animateFloat(0f, 1f,
        infiniteRepeatable(tween(2800, easing = androidx.compose.animation.core.FastOutSlowInEasing), RepeatMode.Reverse), label = "Empty float value")
    Column(Modifier.fillMaxWidth().heightIn(min = 340.dp).padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center) {
        Box(Modifier.graphicsLayer { translationY = -6.dp.toPx() * float }.size(96.dp).clip(RoundedCornerShape(30.dp)).background(colors.surfaceContainer),
            contentAlignment = Alignment.Center) {
            Box(Modifier.size(64.dp).clip(CircleShape).background(colors.surfaceContainerHigh), contentAlignment = Alignment.Center) {
                Glyph(icon, tint = colors.onSurface, size = 30.dp)
            }
        }
        Spacer(Modifier.height(22.dp))
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        if (body != null) {
            Spacer(Modifier.height(6.dp))
            Text(body, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
        Spacer(Modifier.height(18.dp))
        action()
    }
}

/** The theme the app is actually using (the phone's, or the one chosen in Settings). */
internal val LocalRinDark = androidx.compose.runtime.compositionLocalOf { false }
internal val LocalRinHaptics = androidx.compose.runtime.compositionLocalOf { true }

@Composable
internal fun rinDark(): Boolean = LocalRinDark.current

@Composable
internal fun RinProfileMenu(name: String?, onProfile: () -> Unit, onActivity: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    var expanded by remember { mutableStateOf(false) }
    Box {
        Box(Modifier.size(48.dp).clip(CircleShape).background(colors.surfaceContainer)
            .clickable(role = Role.Button) { expanded = true }
            .semantics { contentDescription = "Profile menu" }, contentAlignment = Alignment.Center) {
            val initial = name?.trim()?.firstOrNull()?.uppercaseChar()
            if (initial != null) Text(initial.toString(), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            else Glyph("account", size = 22.dp)
        }
        DropdownMenu(expanded, { expanded = false }, Modifier.widthIn(min = 164.dp), offset = DpOffset(0.dp, 6.dp),
            shape = RoundedCornerShape(16.dp), containerColor = colors.surfaceContainer, tonalElevation = 0.dp) {
            val dark = rinDark()
            DropdownMenuItem(
                text = { Text("Profile") },
                leadingIcon = { ProfileMenuIcon("account", colors.surfaceContainerHigh, colors.onSurface) },
                onClick = { expanded = false; onProfile() },
            )
            DropdownMenuItem(
                text = { Text("Activity") },
                leadingIcon = {
                    ProfileMenuIcon("activity", if (dark) Color(0xFF435641) else Color(0xFFD3DFC5),
                        if (dark) Color(0xFFE1F1D5) else Color(0xFF385634))
                },
                onClick = { expanded = false; onActivity() },
            )
        }
    }
}

@Composable
private fun ProfileMenuIcon(icon: String, background: Color, ink: Color) {
    Box(Modifier.size(32.dp).background(background, RoundedCornerShape(9.dp)), contentAlignment = Alignment.Center) {
        Glyph(icon, tint = ink, size = 19.dp)
    }
}

/** A titled group of settings rows on one soft card. */
@Composable
internal fun RinSettingsGroup(title: String, content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit) {
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth()) {
        Text(title, Modifier.padding(start = 6.dp, bottom = 8.dp), color = colors.onSurfaceVariant, style = MaterialTheme.typography.labelLarge)
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(colors.surfaceContainer).padding(horizontal = 16.dp, vertical = 4.dp), content = content)
    }
}

/** One row: label, optional detail, and a control on the right. */
@Composable
internal fun RinSettingRow(label: String, detail: String? = null, onClick: (() -> Unit)? = null, trailing: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
        .padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodyLarge)
            if (detail != null) Text(detail, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall, maxLines = 2)
        }
        Spacer(Modifier.width(12.dp))
        trailing()
    }
}

private class ProcessingPalette(val highlight: Color, val light: Color, val body: Color, val edge: Color)

// A calm warm disc shaded like the orb. The glyph is a standard Reicon, so the state reads at a glance.
private class FailureDisc(val palette: ProcessingPalette, val glyph: Color)
private val failureLight = FailureDisc(ProcessingPalette(Color(0xFFFFF0E9), Color(0xFFFBD9CB), Color(0xFFF1B9A4), Color(0xFFD98F75)), Color(0xFF6E2F20))
private val failureDark = FailureDisc(ProcessingPalette(Color(0xFF8A5042), Color(0xFF6D392D), Color(0xFF572C23), Color(0xFF3D1F19)), Color(0xFFFFDCCF))

@Composable
private fun RinFailureMark(work: LectureWork) {
    val motionScale = rememberCoroutineScope().coroutineContext[MotionDurationScale]
    val arrival = remember(work) { Animatable(0f) }
    LaunchedEffect(arrival) {
        if (motionScale?.scaleFactor == 0f) arrival.snapTo(1f)
        else arrival.animateTo(1f, tween(240, easing = settle))
    }
    val disc = if (rinDark()) failureDark else failureLight
    val icon = when (work) {
        LectureWork.UploadFailed -> "cloudError"
        LectureWork.NotesFailed -> "documentError"
        else -> "warning"
    }
    Box(Modifier.size(96.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(96.dp)) {
            val p = if (motionScale?.scaleFactor == 0f) 1f else arrival.value
            val r = (26f + 2f * p).dp.toPx()
            val halo = (46f - 6f * p).dp.toPx()
            drawCircle(Brush.radialGradient(0f to disc.palette.body.copy(alpha = .30f * p), 1f to Color.Transparent,
                center = center, radius = halo), halo, center)
            val lit = Offset(center.x - .3f * r, center.y - .34f * r)
            drawCircle(Brush.radialGradient(0f to disc.palette.highlight, .35f to disc.palette.light, .7f to disc.palette.body,
                1f to disc.palette.edge, center = lit, radius = 1.5f * r), r * (.94f + .06f * p), center)
        }
        Box(Modifier.graphicsLayer {
            val p = if (motionScale?.scaleFactor == 0f) 1f else arrival.value
            alpha = p
            translationY = 4.dp.toPx() * (1f - p)
        }) { Glyph(icon, tint = disc.glyph, size = 28.dp) }
    }
}

/** One quiet line under the working orb. Changes only on real stage or stall changes, cross-fading with a small rise and a hint of blur. */
@Composable
private fun RinProcessingLine(step: Int?, uploadProgress: Float?) {
    val reduced = rememberCoroutineScope().coroutineContext[MotionDurationScale]?.scaleFactor == 0f
    // New upload bytes or a new stage restart the stall clock, so the reassurance only follows a real standstill.
    val stallKey = step to uploadProgress?.let { (it * 100).toInt() }
    var stalled by remember(stallKey) { mutableStateOf(false) }
    LaunchedEffect(stallKey) { stallAfterMs(step)?.let { delay(it); stalled = true } }
    val line = processingLine(step, stalled)
    val breath = remember(step) { Animatable(0f) }
    LaunchedEffect(step, reduced) {
        if (reduced || step == null) return@LaunchedEffect
        repeat(ORB_BREATH_CYCLES) {
            breath.animateTo(1f, tween(ORB_BREATH_MS, easing = androidx.compose.animation.core.FastOutSlowInEasing))
            breath.animateTo(0f, tween(ORB_BREATH_MS, easing = androidx.compose.animation.core.FastOutSlowInEasing))
        }
    }
    val rise = with(androidx.compose.ui.platform.LocalDensity.current) { 6.dp.roundToPx() }
    Box(Modifier.widthIn(max = 320.dp).graphicsLayer { alpha = if (reduced || step == null) 1f else .82f + .18f * breath.value }
        .clearAndSetSemantics {
            liveRegion = LiveRegionMode.Polite
            contentDescription = processingAnnouncement(step, stalled)
        }, contentAlignment = Alignment.Center) {
        androidx.compose.animation.AnimatedContent(line, transitionSpec = {
            if (reduced) androidx.compose.animation.fadeIn(tween(160)) togetherWith androidx.compose.animation.fadeOut(tween(120))
            else (androidx.compose.animation.fadeIn(tween(220, easing = settle)) + androidx.compose.animation.slideInVertically(tween(220, easing = settle)) { rise })
                .togetherWith(androidx.compose.animation.fadeOut(tween(140, easing = settle)) + androidx.compose.animation.slideOutVertically(tween(140, easing = settle)) { -rise })
                .using(androidx.compose.animation.SizeTransform(clip = false))
        }, label = "Processing line") { text ->
            val blur by transition.animateDp(label = "Line blur") { if (it == androidx.compose.animation.EnterExitState.Visible) 0.dp else 2.dp }
            Text(text, Modifier.then(if (!reduced && blur > 0.dp) Modifier.blur(blur, androidx.compose.ui.draw.BlurredEdgeTreatment.Unbounded) else Modifier),
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
    }
}

@Composable
internal fun RinLectureStatus(
    work: LectureWork, known: Boolean, transcriptComplete: Boolean, hasTranscript: Boolean, retry: (() -> Unit)?, enabled: Boolean,
    uploadProgress: Float? = null,
) {
    val step = processingStep(work, known, transcriptComplete)
    val working = work == LectureWork.Uploading || work == LectureWork.Processing
    Column(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (working) {
            ProcessingOrb(orbMotion(step, uploadProgress.takeIf { work == LectureWork.Uploading }), rinDark(), Modifier.size(96.dp))
            Spacer(Modifier.height(6.dp))
            RinProcessingLine(step, uploadProgress.takeIf { work == LectureWork.Uploading })
            return@Column
        }
        RinFailureMark(work)
        val copy = lectureStatusCopy(work, hasTranscript, retry != null, known)
        // One announcement per change: the headline and detail, read as a single live string.
        Column(Modifier.widthIn(max = 320.dp).clearAndSetSemantics {
            liveRegion = LiveRegionMode.Polite
            contentDescription = listOf(copy.heading, copy.detail).joinToString(". ")
        }, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(copy.heading, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            Text(copy.detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
        if (retry != null) {
            Spacer(Modifier.height(8.dp))
            RinButton("Try again", retry, kind = RinButtonKind.Text, enabled = enabled)
        }
    }
}

/** Where a note lives. Tapping it opens the folder picker, so filing a note is one tap from the note itself. */
@Composable
internal fun RinFolderBadge(name: String, onClick: (() -> Unit)?) {
    val colors = MaterialTheme.colorScheme
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val press by animateFloatAsState(if (pressed) .96f else 1f, spring(dampingRatio = 1f, stiffness = 700f), label = "Badge press")
    val action = if (onClick == null) Modifier else Modifier
        .clickable(interactionSource = interaction, indication = null, role = Role.Button, onClickLabel = "Change folder", onClick = onClick)
        .semantics { contentDescription = "Folder: $name. Change folder" }
    Row(Modifier.graphicsLayer { scaleX = press; scaleY = press }.heightIn(min = 40.dp).clip(CircleShape).background(colors.surfaceContainer)
        .then(action).padding(start = 12.dp, end = 10.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Glyph("folder", tint = colors.onSurface, size = 18.dp)
        Spacer(Modifier.width(8.dp))
        Text(name, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, maxLines = 1,
            overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.widthIn(max = 180.dp))
        if (onClick != null) {
            Spacer(Modifier.width(2.dp))
            Box(Modifier.graphicsLayer { rotationZ = -90f }) { Glyph("back", tint = colors.onSurfaceVariant, size = 16.dp) }
        }
    }
}
