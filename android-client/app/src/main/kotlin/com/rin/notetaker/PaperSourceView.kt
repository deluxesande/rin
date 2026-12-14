package com.rin.notetaker

import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.isSpecified
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.CancellationException

private sealed interface SourcePreview {
    data object Loading : SourcePreview
    data object Failed : SourcePreview
    class Loaded(val page: PaperSourcePage, val exactMatch: Boolean, val noMatch: Boolean) : SourcePreview
}

@Composable
internal fun PaperSourceView(app: MainActivity, paper: PaperRow, question: TopicQuestion?, onClose: () -> Unit) {
    var selectedPage by remember { mutableStateOf<Int?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    val preview by produceState<SourcePreview>(SourcePreview.Loading, selectedPage, attempt) {
        value = SourcePreview.Loading
        try {
            val selected = selectedPage
            val match = if (selected == null && question != null) app.loadPaperSource(paper.id, 1, question.id) else null
            val page = match ?: checkNotNull(app.loadPaperSource(paper.id, selected ?: 1))
            value = SourcePreview.Loaded(page, exactMatch = match != null, noMatch = selected == null && question != null && match == null)
        } catch (error: CancellationException) {
            throw error
        } catch (_: Exception) {
            value = SourcePreview.Failed
        }
    }
    val loaded = preview as? SourcePreview.Loaded
    Dialog(onClose, DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxWidth().fillMaxHeight(.9f).padding(horizontal = 12.dp), shape = RoundedCornerShape(20.dp)) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(if (loaded?.exactMatch == true) "Original question page" else "Source page preview",
                        Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
                    RinButton("Close", onClose, kind = RinButtonKind.Text)
                }
                when (val state = preview) {
                    SourcePreview.Loading -> Text("Loading original page…")
                    SourcePreview.Failed -> {
                        Text("Couldn’t load this source page.")
                        RinButton("Try again", { attempt++ }, kind = RinButtonKind.Text)
                    }
                    is SourcePreview.Loaded -> {
                        if (state.noMatch) Text("No exact page match for this question. Browse the original paper below.",
                            style = MaterialTheme.typography.bodyMedium)
                        ZoomableSourcePage(state.page, Modifier.weight(1f))
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically) {
                            RinButton("Previous", { selectedPage = state.page.number - 1 }, enabled = state.page.number > 1,
                                kind = RinButtonKind.Text)
                            Text("${state.page.number} / ${state.page.count}", style = MaterialTheme.typography.labelLarge)
                            RinButton("Next", { selectedPage = state.page.number + 1 }, enabled = state.page.number < state.page.count,
                                kind = RinButtonKind.Text)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ZoomableSourcePage(page: PaperSourcePage, modifier: Modifier) {
    var zoom by remember(page) { mutableFloatStateOf(1f) }
    var offset by remember(page) { mutableStateOf(Offset.Zero) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth().clipToBounds()) {
            val density = LocalDensity.current
            val width = with(density) { maxWidth.toPx() }
            val height = with(density) { maxHeight.toPx() }
            val fit = minOf(width / page.image.width, height / page.image.height)
            val gestures = rememberTransformableState { centroid, scale, pan, _ ->
                val next = (zoom * scale).coerceIn(1f, 4f)
                val anchor = if (centroid.isSpecified) centroid - Offset(width / 2, height / 2) else Offset.Zero
                val translated = anchor + (offset - anchor) * (next / zoom) + pan
                zoom = next
                val x = ((page.image.width * fit * zoom - width) / 2f).coerceAtLeast(0f)
                val y = ((page.image.height * fit * zoom - height) / 2f).coerceAtLeast(0f)
                offset = Offset(translated.x.coerceIn(-x, x), translated.y.coerceIn(-y, y))
            }
            Image(remember(page) { page.image.asImageBitmap() }, "Original paper, page ${page.number}",
                Modifier.fillMaxSize().transformable(gestures).graphicsLayer {
                    scaleX = zoom
                    scaleY = zoom
                    translationX = offset.x
                    translationY = offset.y
                }, contentScale = ContentScale.Fit)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            RinButton("Zoom in", { zoom = (zoom + 1f).coerceAtMost(4f) }, enabled = zoom < 4f, kind = RinButtonKind.Text)
            RinButton("Reset zoom", { zoom = 1f; offset = Offset.Zero }, enabled = zoom > 1f, kind = RinButtonKind.Text)
        }
    }
}
