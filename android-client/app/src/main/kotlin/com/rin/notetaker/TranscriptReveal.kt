package com.rin.notetaker

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.coroutines.coroutineContext

private const val MAX_ITEMS = 6
private const val GROUP_CHARS = 220
private const val ITEM_MS = 220
private const val STAGGER_MS = 30L
private val arrive = CubicBezierEasing(.23f, 1f, .32f, 1f)

/**
 * Splits real transcript text into stable reading blocks: paragraphs first, then sentence groups.
 * Joining the blocks with a space restores the original words, so nothing is added or dropped.
 */
internal fun transcriptItems(text: String): List<String> {
    // Split only on whitespace that follows a sentence end, so ellipses and stray punctuation stay in the text.
    val sentenceGap = Regex("(?<=[.!?][\"”’)]{0,2})\\s+")
    val blocks = text.split(Regex("\\n+")).map(String::trim).filter(String::isNotEmpty).flatMap { paragraph ->
        buildList {
            var group = ""
            for (sentence in paragraph.split(sentenceGap).filter(String::isNotEmpty)) {
                group = if (group.isEmpty()) sentence else if (group.length + sentence.length < GROUP_CHARS) "$group $sentence" else { add(group); sentence }
            }
            if (group.isNotEmpty()) add(group)
        }
    }
    if (blocks.size <= MAX_ITEMS) return blocks
    // Keep the entrance short on long transcripts by folding neighbours together.
    val size = (blocks.size + MAX_ITEMS - 1) / MAX_ITEMS
    return blocks.chunked(size).map { it.joinToString(" ") }
}

/** Blocks arrive from the bottom upward, each fading from low opacity while rising 10 dp. */
@Composable
internal fun RevealedTranscript(text: String, key: Any?, played: Boolean, onPlayed: () -> Unit, modifier: Modifier = Modifier) {
    val items = remember(text) { transcriptItems(text) }
    val progress = remember(key, items.size) { List(items.size) { Animatable(if (played) 1f else 0f) } }
    LaunchedEffect(progress) {
        if (progress.all { it.value == 1f }) return@LaunchedEffect
        if (coroutineContext[MotionDurationScale]?.scaleFactor == 0f) {
            progress.forEach { it.snapTo(1f) }
            onPlayed()
            return@LaunchedEffect
        }
        onPlayed() // Leaving mid-entrance must not replay it on return.
        coroutineScope {
            progress.forEachIndexed { index, item ->
                launch {
                    delay((progress.lastIndex - index) * STAGGER_MS)
                    item.animateTo(1f, tween(ITEM_MS, easing = arrive))
                }
            }
        }
    }
    SelectionContainer(modifier.fillMaxWidth()) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            items.forEachIndexed { index, item ->
                Text(item, Modifier.fillMaxWidth().graphicsLayer {
                    val p = progress[index].value
                    translationY = 10.dp.toPx() * (1f - p)
                    alpha = .28f + .72f * p
                }, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurface)
            }
        }
    }
}
