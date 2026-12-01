package com.rin.notetaker

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val settle = CubicBezierEasing(.23f, 1f, .32f, 1f)

/** Soft folder colors. Decorative only; they never carry meaning on their own. */
internal val folderTints = listOf(Color(0xFFF1D5D2), Color(0xFFDCD0EC), Color(0xFFD3E2D5), Color(0xFFF2E4C6), Color(0xFFE9CDB9))

internal class SheetAction(
    val icon: String, val label: String, val destructive: Boolean = false, val enabled: Boolean = true,
    val onClick: (closeThen: (() -> Unit) -> Unit) -> Unit,
)

@Composable
internal fun RinIconButton(icon: String, description: String, onClick: () -> Unit, modifier: Modifier = Modifier, size: androidx.compose.ui.unit.Dp = 44.dp) {
    val colors = MaterialTheme.colorScheme
    Box(modifier.size(size).clip(CircleShape).background(colors.surfaceContainer)
        .clickable(role = Role.Button, onClickLabel = description, onClick = onClick), contentAlignment = Alignment.Center) {
        Glyph(icon, description, size = 20.dp)
    }
}

/**
 * A bottom panel that rises with a critically damped spring and leaves quickly. Actions run after the exit, so one
 * sheet hands over to the next instead of two panels fighting on screen.
 */
@Composable
internal fun RinSheet(onDismiss: () -> Unit, content: @Composable (closeThen: (() -> Unit) -> Unit) -> Unit) {
    var shown by remember { mutableStateOf(false) }
    var closing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val haptic = LocalHapticFeedback.current
    val hapticsOn = LocalRinHaptics.current
    LaunchedEffect(Unit) { shown = true; if (hapticsOn) haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
    val t by animateFloatAsState(if (shown && !closing) 1f else 0f, spring(dampingRatio = 1f, stiffness = 420f), label = "Sheet")
    val closeThen: (() -> Unit) -> Unit = { next -> if (!closing) { closing = true; scope.launch { delay(170); next() } } }
    val swallow = remember { MutableInteractionSource() }
    Dialog({ closeThen(onDismiss) }, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = .38f * t.coerceIn(0f, 1f)))
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { closeThen(onDismiss) },
            contentAlignment = Alignment.BottomCenter) {
            Column(Modifier.fillMaxWidth().graphicsLayer { translationY = (1f - t) * 96.dp.toPx(); alpha = t.coerceIn(0f, 1f) }
                .clip(RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp)).background(MaterialTheme.colorScheme.surface)
                .clickable(interactionSource = swallow, indication = null) {}
                .navigationBarsPadding().imePadding().padding(start = 20.dp, top = 22.dp, end = 20.dp, bottom = 16.dp)) {
                content(closeThen)
            }
        }
    }
}

@Composable
internal fun RinActionSheet(title: String, subtitle: String?, actions: List<SheetAction>, onDismiss: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    RinSheet(onDismiss) { closeThen ->
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (subtitle != null) Text(subtitle, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium, maxLines = 1)
        Spacer(Modifier.height(14.dp))
        actions.forEach { action ->
            val tone = if (action.destructive) colors.error else colors.onSurface
            Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).graphicsLayer { alpha = if (action.enabled) 1f else .4f }
                .clip(RoundedCornerShape(16.dp)).clickable(enabled = action.enabled, role = Role.Button) { action.onClick(closeThen) }
                .padding(horizontal = 4.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(48.dp).clip(RoundedCornerShape(14.dp)).background(if (action.destructive) colors.error.copy(alpha = .1f) else colors.surfaceContainer),
                    contentAlignment = Alignment.Center) { Glyph(action.icon, tint = tone, size = 22.dp) }
                Spacer(Modifier.width(16.dp))
                Text(action.label, color = tone, style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

/** Create a folder, or rename one: a name and a soft color. */
@Composable
internal fun RinFolderSheet(heading: String, confirm: String, initialName: String, initialTint: Int, onSubmit: (String, Int) -> Unit, onDismiss: () -> Unit, withColors: Boolean = true) {
    var name by remember { mutableStateOf(initialName) }
    var tint by remember { mutableIntStateOf(initialTint) }
    val colors = MaterialTheme.colorScheme
    RinSheet(onDismiss) { closeThen ->
        Text(heading, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(16.dp))
        RinField("Name", name, { name = it.take(60) }, Modifier.fillMaxWidth())
        if (withColors) Spacer(Modifier.height(18.dp))
        if (withColors) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
            folderTints.forEachIndexed { i, color ->
                val ring by animateColorAsState(if (i == tint) colors.onSurface else Color.Transparent, tween(160), label = "Swatch ring")
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.RadioButton, onClickLabel = "Folder color ${i + 1}") { tint = i }
                    .border(2.dp, ring, CircleShape).padding(5.dp).background(color, CircleShape), contentAlignment = Alignment.Center) {
                    if (i == tint) Glyph("check", tint = colors.onSurface, size = 18.dp)
                }
            }
        }
        Spacer(Modifier.height(22.dp))
        RinButton(confirm, { closeThen { onSubmit(name.trim(), tint) } }, Modifier.fillMaxWidth(), enabled = name.isNotBlank())
    }
}

/** Pick a folder to file a note into. */
@Composable
internal fun RinMoveSheet(folders: List<Course>, onPick: (Course) -> Unit, onDismiss: () -> Unit, heading: String = "Move to folder", confirm: String = "Move", skip: String? = null) {
    var picked by remember { mutableStateOf<String?>(null) }
    RinSheet(onDismiss) { closeThen ->
        Text(heading, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(14.dp))
        Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            folders.forEach { folder -> RinChoiceRow(folder.name, picked == folder.id, true) { picked = folder.id } }
        }
        Spacer(Modifier.height(18.dp))
        RinButton(confirm, { closeThen { folders.firstOrNull { it.id == picked }?.let(onPick) ?: onDismiss() } }, Modifier.fillMaxWidth(), enabled = picked != null)
        if (skip != null) RinButton(skip, { closeThen(onDismiss) }, Modifier.fillMaxWidth(), kind = RinButtonKind.Text)
    }
}

internal enum class ToastKind { Success, Error, Undo }

internal class RinToast(val id: Long, val kind: ToastKind, val text: String?, val action: String? = null, val onAction: (() -> Unit)? = null)

/**
 * Toasts live at the top, clear of the nav bar and the orb. Successes are a check that draws itself, with no words;
 * errors and undo carry the few words they need. They arrive with a light spring and leave fast.
 */
@Composable
internal fun RinToastHost(toast: RinToast?, onDismiss: (Long) -> Unit, modifier: Modifier = Modifier) {
    var shown by remember { mutableStateOf<RinToast?>(null) }
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(toast?.id) {
        if (toast == null) { visible = false; return@LaunchedEffect }
        if (shown != null && shown?.id != toast.id) { visible = false; delay(140) }
        shown = toast
        visible = true
        delay(when { toast.action != null -> 5200L; toast.text != null -> 3200L; else -> 1500L })
        visible = false
        delay(220)
        onDismiss(toast.id)
    }
    val t by animateFloatAsState(if (visible) 1f else 0f, if (visible) spring(dampingRatio = .78f, stiffness = 380f) else tween(160), label = "Toast")
    val current = shown
    if (current != null && t > 0.001f) {
        val colors = MaterialTheme.colorScheme
        Row(modifier.graphicsLayer {
            alpha = t.coerceIn(0f, 1f); translationY = -(1f - t) * 28.dp.toPx(); scaleX = .92f + .08f * t; scaleY = .92f + .08f * t
        }.heightIn(min = 48.dp).clip(CircleShape).background(colors.onSurface)
            .padding(start = if (current.text == null) 14.dp else 16.dp, end = if (current.action != null) 6.dp else if (current.text == null) 14.dp else 20.dp),
            verticalAlignment = Alignment.CenterVertically) {
            val pop by animateFloatAsState(if (visible) 1f else 0f, spring(dampingRatio = .6f, stiffness = 520f), label = "Toast icon")
            Box(Modifier.graphicsLayer { scaleX = pop; scaleY = pop }) {
                Glyph(if (current.kind == ToastKind.Error) "warning" else if (current.kind == ToastKind.Undo) "trash" else "done",
                    if (current.text == null) "Done" else null, tint = colors.surface, size = 22.dp)
            }
            if (current.text != null) {
                Spacer(Modifier.width(10.dp))
                Text(current.text, color = colors.surface, style = MaterialTheme.typography.labelLarge, maxLines = 2,
                    modifier = Modifier.padding(vertical = 12.dp).semantics { liveRegion = LiveRegionMode.Polite })
            }
            if (current.action != null) {
                Spacer(Modifier.width(8.dp))
                Box(Modifier.heightIn(min = 44.dp).clip(CircleShape).clickable(role = Role.Button) { current.onAction?.invoke(); visible = false }
                    .padding(horizontal = 14.dp), contentAlignment = Alignment.Center) {
                    Text(current.action, color = colors.surface, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

/** Where a lecture is in its life, shown as a line that fills as it goes: saved, sent, processing, ready. */
@Composable
internal fun RinStatusTrack(stage: Int, working: Boolean, failed: Boolean, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    val labels = listOf("Saved", "Sent", "Processing", "Ready")
    val pulse by rememberInfiniteTransition(label = "Status pulse").animateFloat(.55f, 1f,
        infiniteRepeatable(tween(850, easing = androidx.compose.animation.core.FastOutSlowInEasing), RepeatMode.Reverse), label = "Status pulse value")
    Column(modifier.semantics(mergeDescendants = true) { contentDescription = if (failed) "Failed" else labels[stage]; liveRegion = LiveRegionMode.Polite }) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            labels.forEachIndexed { i, _ ->
                val done = i < stage || (i == stage && stage == labels.lastIndex && !failed)
                val here = i == stage
                val fill by animateFloatAsState(if (done) 1f else 0f, spring(dampingRatio = 1f, stiffness = 300f), label = "Dot fill")
                Box(Modifier.size(26.dp).clip(CircleShape).background(colors.surfaceContainerHigh), contentAlignment = Alignment.Center) {
                    Box(Modifier.size(26.dp).graphicsLayer { scaleX = fill; scaleY = fill }.background(colors.onSurface, CircleShape))
                    if (done) Glyph("check", tint = colors.surface, size = 16.dp)
                    else if (here) Box(Modifier.size(10.dp).graphicsLayer { val s = if (working) pulse else 1f; scaleX = s; scaleY = s; alpha = if (working) pulse else 1f }
                        .background(if (failed) colors.error else colors.onSurface, CircleShape))
                }
                if (i < labels.lastIndex) {
                    val line by animateFloatAsState(if (i < stage) 1f else 0f, tween(420, easing = settle), label = "Line fill")
                    Box(Modifier.weight(1f).height(3.dp).padding(horizontal = 6.dp).clip(CircleShape).background(colors.surfaceContainerHigh)) {
                        Box(Modifier.fillMaxSize().graphicsLayer { scaleX = line; transformOrigin = androidx.compose.ui.graphics.TransformOrigin(0f, .5f) }.background(colors.onSurface))
                    }
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        Text(if (failed) "Failed" else labels[stage], color = if (failed) colors.error else colors.onSurfaceVariant, style = MaterialTheme.typography.labelLarge)
    }
}

/** Choose which microphone Rin records with. Asked once; changeable later in Account. */
@Composable
internal fun RinMicSheet(choices: List<MicChoice>, current: String?, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    var picked by remember { mutableStateOf(current ?: choices.firstOrNull { it.key != "auto" }?.key ?: "auto") }
    RinSheet(onDismiss) { closeThen ->
        Text("Choose a microphone", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        Text("You only choose once. Change it any time in Account.", color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.height(14.dp))
        Column(Modifier.heightIn(max = 380.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            choices.forEach { choice ->
                val selected = picked == choice.key
                val fill by animateColorAsState(if (selected) colors.primaryContainer else colors.surfaceContainer, tween(180, easing = settle), label = "Mic row")
                Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).clip(RoundedCornerShape(16.dp)).background(fill)
                    .clickable(role = Role.RadioButton) { picked = choice.key }.padding(horizontal = 16.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Glyph("mic", tint = if (selected) colors.onPrimaryContainer else colors.onSurface, size = 22.dp)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(choice.label, style = MaterialTheme.typography.titleMedium, color = if (selected) colors.onPrimaryContainer else colors.onSurface)
                        if (choice.detail.isNotBlank()) Text(choice.detail, style = MaterialTheme.typography.bodySmall, maxLines = 1,
                            color = if (selected) colors.onPrimaryContainer else colors.onSurfaceVariant, overflow = TextOverflow.Ellipsis)
                    }
                    if (selected) Glyph("check", tint = colors.onPrimaryContainer, size = 20.dp)
                }
            }
        }
        Spacer(Modifier.height(18.dp))
        RinButton("Use this microphone", { closeThen { onPick(picked) } }, Modifier.fillMaxWidth())
    }
}
