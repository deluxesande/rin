package com.rin.notetaker

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import org.commonmark.ext.gfm.strikethrough.Strikethrough
import org.commonmark.ext.gfm.strikethrough.StrikethroughExtension
import org.commonmark.ext.gfm.tables.TableBlock
import org.commonmark.ext.gfm.tables.TableCell
import org.commonmark.ext.gfm.tables.TablesExtension
import org.commonmark.node.BlockQuote
import org.commonmark.node.BulletList
import org.commonmark.node.Code
import org.commonmark.node.Emphasis
import org.commonmark.node.FencedCodeBlock
import org.commonmark.node.HardLineBreak
import org.commonmark.node.Heading
import org.commonmark.node.HtmlBlock
import org.commonmark.node.HtmlInline
import org.commonmark.node.IndentedCodeBlock
import org.commonmark.node.Link
import org.commonmark.node.Node
import org.commonmark.node.OrderedList
import org.commonmark.node.Paragraph
import org.commonmark.node.SoftLineBreak
import org.commonmark.node.StrongEmphasis
import org.commonmark.node.Text as MarkdownText
import org.commonmark.node.ThematicBreak
import org.commonmark.parser.Parser
import java.net.URI

private val noteParser = Parser.builder()
    .extensions(listOf(TablesExtension.create(), StrikethroughExtension.create()))
    .build()

private fun Node.children() = generateSequence(firstChild) { it.next }
private val previewWhitespace = Regex("\\s+")

internal fun notePreviewText(markdown: String): String {
    if (markdown.isBlank()) return ""
    return buildString { appendPreview(noteParser.parse(markdown)) }
        .replace(previewWhitespace, " ").trim()
}

private fun StringBuilder.appendPreview(node: Node) {
    when (node) {
        is MarkdownText -> append(node.literal)
        is Code -> append(node.literal)
        is FencedCodeBlock -> append(node.literal).append(' ')
        is IndentedCodeBlock -> append(node.literal).append(' ')
        is SoftLineBreak, is HardLineBreak -> append(' ')
        else -> node.children().forEach { appendPreview(it) }
    }
    if (node is Heading || node is Paragraph || node is TableCell) append(' ')
}

@Composable
internal fun NoteMarkdown(markdown: String, modifier: Modifier = Modifier) {
    val document = remember(markdown) { noteParser.parse(markdown) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        document.children().forEach { NoteBlock(it) }
    }
}

@Composable
private fun NoteBlock(node: Node) {
    val type = MaterialTheme.typography
    val colors = MaterialTheme.colorScheme
    when (node) {
        is Heading -> Text(
            inlineText(node),
            Modifier.padding(top = 6.dp).semantics { heading() },
            style = when (node.level) { 1 -> type.headlineSmall; 2 -> type.titleLarge; else -> type.titleMedium },
            fontWeight = FontWeight.SemiBold,
        )
        is Paragraph -> Text(inlineText(node), style = type.bodyLarge)
        is BulletList -> NoteList(node)
        is OrderedList -> NoteList(node, node.markerStartNumber ?: 1)
        is BlockQuote -> Column(
            Modifier.fillMaxWidth().background(colors.surfaceContainer, RoundedCornerShape(12.dp)).padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) { node.children().forEach { NoteBlock(it) } }
        is FencedCodeBlock -> NoteCode(node.literal)
        is IndentedCodeBlock -> NoteCode(node.literal)
        is ThematicBreak -> HorizontalDivider(color = colors.outlineVariant)
        is TableBlock -> NoteTable(node)
        // Model output is untrusted. HTML never becomes a view or loads resources.
        is HtmlBlock -> Text(node.literal.trimEnd(), style = type.bodyLarge)
        else -> node.children().forEach { NoteBlock(it) }
    }
}

@Composable
private fun NoteList(node: Node, start: Int? = null) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        node.children().forEachIndexed { index, item ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(if (start == null) "•" else "${start + index}.", style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    item.children().forEach { NoteBlock(it) }
                }
            }
        }
    }
}

@Composable
private fun NoteCode(literal: String) {
    Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceContainer, RoundedCornerShape(12.dp))) {
        Text(literal.trimEnd('\n'), Modifier.horizontalScroll(rememberScrollState()).padding(12.dp),
            style = MaterialTheme.typography.bodyMedium, fontFamily = FontFamily.Monospace, softWrap = false)
    }
}

@Composable
private fun NoteTable(table: TableBlock) {
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
        table.children().flatMap { it.children() }.forEach { row ->
            val cells = row.children().filterIsInstance<TableCell>().toList()
            Row(Modifier.background(if (cells.firstOrNull()?.isHeader == true) colors.surfaceContainer else Color.Transparent)) {
                cells.forEach { cell ->
                    Text(inlineText(cell), Modifier.width(144.dp).padding(horizontal = 10.dp, vertical = 8.dp),
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = if (cell.isHeader) FontWeight.SemiBold else FontWeight.Normal,
                        textAlign = when (cell.alignment) {
                            TableCell.Alignment.CENTER -> TextAlign.Center
                            TableCell.Alignment.RIGHT -> TextAlign.End
                            else -> TextAlign.Start
                        })
                }
            }
            HorizontalDivider(Modifier.width(144.dp * cells.size), color = colors.outlineVariant)
        }
    }
}

@Composable
private fun inlineText(node: Node): AnnotatedString {
    val colors = MaterialTheme.colorScheme
    return remember(node, colors.onSurface, colors.surfaceContainerHigh) {
        buildAnnotatedString { appendInline(node, colors.onSurface, colors.surfaceContainerHigh) }
    }
}

private fun AnnotatedString.Builder.appendInline(parent: Node, ink: Color, codeSurface: Color) {
    var underline = false
    parent.children().forEach { node ->
        if (node is HtmlInline) {
            when (node.literal.lowercase()) {
                "<u>" -> underline = true
                "</u>" -> underline = false
                else -> append(node.literal)
            }
            return@forEach
        }
        fun appendNode() {
            when (node) {
                is MarkdownText -> append(node.literal)
                is SoftLineBreak -> append(' ')
                is HardLineBreak -> append('\n')
                is StrongEmphasis -> withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { appendInline(node, ink, codeSurface) }
                is Emphasis -> withStyle(SpanStyle(fontStyle = FontStyle.Italic)) { appendInline(node, ink, codeSurface) }
                is Strikethrough -> withStyle(SpanStyle(textDecoration = TextDecoration.LineThrough)) { appendInline(node, ink, codeSurface) }
                is Code -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeSurface)) { append(node.literal) }
                is Link -> {
                    val url = noteLink(node.destination)
                    if (url == null) appendInline(node, ink, codeSurface)
                    else withLink(LinkAnnotation.Url(url, TextLinkStyles(style = SpanStyle(color = ink, textDecoration = TextDecoration.Underline)))) {
                        appendInline(node, ink, codeSurface)
                    }
                }
                else -> appendInline(node, ink, codeSurface) // Image nodes show alt text only.
            }
        }
        if (underline) withStyle(SpanStyle(textDecoration = TextDecoration.Underline)) { appendNode() }
        else appendNode()
    }
}

private fun noteLink(destination: String): String? {
    val uri = runCatching { URI(destination) }.getOrNull() ?: return null
    val scheme = uri.scheme?.lowercase()
    if ((scheme != "https" && scheme != "http") || uri.host.isNullOrBlank() || uri.userInfo != null) return null
    return uri.toASCIIString()
}
