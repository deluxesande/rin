package com.rin.notetaker

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import java.text.NumberFormat
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.time.temporal.ChronoUnit
import java.util.Locale

internal val lightActivity = listOf(Color(0xFFEAE7DF), Color(0xFFD3DFC5), Color(0xFFA3BC90), Color(0xFF719263), Color(0xFF405F3E))
internal val darkActivity = listOf(Color(0xFF353731), Color(0xFF435641), Color(0xFF577650), Color(0xFF77A06A), Color(0xFFA8CC96))

@Composable
internal fun ActivityScreen(app: MainActivity, day: Long?, year: Int?, onDay: (Long) -> Unit, onRange: (Int?) -> Unit) {
    val zone = remember { ZoneId.systemDefault() }
    val today = remember(zone) { LocalDate.now(zone) }
    val range = activityRange(today, year)
    val local = app.lectures
    val lectures = remember(local, app.account, today) {
        local.filter(app::visible).filter { !it.recordedOn(zone).isAfter(today) }
    }
    val month = remember(lectures, today) { lectures.filter { YearMonth.from(it.recordedOn(zone)) == YearMonth.from(today) } }
    val years = remember(lectures, today) { (lectures.map { it.recordedOn(zone).year } + today.year).distinct().sortedDescending() }
    val ranged = remember(lectures, range) { lectures.filter { it.recordedOn(zone) in range.firstDay..range.lastDay } }
    val byDay = remember(ranged, zone) { ranged.groupBy { it.recordedOn(zone) } }
    val measuredItems = remember(ranged, month) { (ranged + month).distinctBy { it.id } }
    val durations by produceState<Map<String, Long?>?>(null, measuredItems) {
        value = null
        value = app.activityDurations(measuredItems)
    }
    val submitted = remember(month) { month.filter { it.submitted } }
    val checked by produceState<Map<String, LectureContent?>?>(null, submitted, app.account) {
        value = null
        value = submitted.associate { it.id to app.activityContent(it) }
    }
    val savedPreviews = app.libraryContent
    val palette = if (rinDark()) darkActivity else lightActivity
    val locale = Locale.getDefault()
    val fullDay = remember(locale, year) { DateTimeFormatter.ofPattern(if (year == null) "EEEE, MMM d" else "EEE, MMM d, uuuu", locale) }
    val number = remember(locale) { NumberFormat.getIntegerInstance(locale) }
    val selected = day?.let(LocalDate::ofEpochDay)?.coerceIn(range.firstDay, range.lastDay) ?: byDay.keys.maxOrNull() ?: range.lastDay
    val dayItems = byDay[selected].orEmpty()
    val timeByDay = remember(byDay, durations) {
        byDay.mapValues { (_, items) -> items.sumOf { durations?.get(it.id) ?: 0L } }
    }
    val monthlyCheck = checked
    val finished = monthlyCheck?.values?.filterNotNull()?.filter { it.transcriptComplete }.orEmpty()
    val words = remember(finished) { finished.sumOf { transcriptWordCount(it.transcript).toLong() } }
    val ready = submitted.count { (monthlyCheck?.get(it.id) ?: savedPreviews[it.id])?.status == "done" }
    val knownStatus = submitted.count { monthlyCheck?.get(it.id) != null || savedPreviews[it.id]?.status?.isNotBlank() == true }
    val monthDuration = durations?.let { measured -> month.mapNotNull { measured[it.id] } }
    val colors = MaterialTheme.colorScheme

    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = 600.dp).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp)) {
            Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.weight(1f)) { ActivityHeading("Recording activity") }
                ActivityRangePicker(year, years, onRange)
            }
            val displayRange = if (year == null) range else activityYearRange(range.firstDay.year)
            CalendarGrid(displayRange, selected, timeByDay, palette, locale, range.lastDay) { onDay(it.toEpochDay()) }
            Row(Modifier.fillMaxWidth().padding(top = 10.dp), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                Text("Less time", style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
                Row(Modifier.padding(horizontal = 8.dp), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                    palette.forEach { Box(Modifier.size(10.dp).background(it, RoundedCornerShape(2.dp))) }
                }
                Text("More time", style = MaterialTheme.typography.labelMedium, color = colors.onSurfaceVariant)
            }
            Row(Modifier.fillMaxWidth().padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(selected.format(fullDay), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    val measured = durations?.let { map -> dayItems.mapNotNull { map[it.id] } }
                    val count = if (dayItems.size == 1) "1 lecture" else "${dayItems.size} lectures"
                    Text(when {
                        dayItems.isEmpty() -> "No recordings"
                        measured.isNullOrEmpty() -> count
                        else -> "$count · ${activityDuration(measured.sum())}"
                    }, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
                }
                DayArrow("Previous day", selected > range.firstDay) { onDay(selected.minusDays(1).toEpochDay()) }
                DayArrow("Next day", selected < range.lastDay, forward = true) { onDay(selected.plusDays(1).toEpochDay()) }
            }
            dayItems.forEach { lecture ->
                val result = savedPreviews[lecture.id]
                RinListRow("notes", title(lecture, result), courseName(lecture, app.libraryCourses)) { app.openLecture(lecture) }
            }

            Spacer(Modifier.height(28.dp))
            HorizontalDivider(color = colors.outlineVariant)
            Spacer(Modifier.height(22.dp))
            ActivityHeading("This month")
            Text(today.month.getDisplayName(TextStyle.FULL, locale), Modifier.padding(top = 4.dp, bottom = 12.dp),
                style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                ActivityMetric(when {
                    month.isEmpty() -> "0m"
                    monthDuration.isNullOrEmpty() -> "—"
                    else -> activityDuration(monthDuration.sum())
                }, "Recording time", Modifier.weight(1f))
                ActivityMetric(number.format(month.size), "Lectures recorded", Modifier.weight(1f))
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                ActivityMetric(when {
                    submitted.isEmpty() -> "0"
                    monthlyCheck == null || monthlyCheck.values.all { it == null } -> "—"
                    else -> number.format(words)
                }, "Words transcribed", Modifier.weight(1f))
                ActivityMetric(if (submitted.isNotEmpty() && knownStatus == 0) "—" else number.format(ready), "Notes ready", Modifier.weight(1f))
            }
            val footnote = when {
                submitted.isNotEmpty() && monthlyCheck == null -> "Checking transcripts…"
                monthlyCheck?.values?.any { it == null } == true -> "Some transcripts couldn’t be checked. Totals may be incomplete."
                monthDuration != null && monthDuration.size < month.size -> "Some recording durations are unavailable."
                else -> null
            }
            if (footnote != null) Text(footnote, Modifier.padding(top = 4.dp), style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)

            Spacer(Modifier.height(24.dp))
            ActivityHeading("By course")
            Spacer(Modifier.height(8.dp))
            CourseActivity(month, app.libraryCourses, durations, palette[3])
            Spacer(Modifier.height(NAV_CLEARANCE))
        }
    }
}

@Composable
private fun ActivityHeading(label: String) {
    Text(label, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
}

@Composable
private fun ActivityMetric(value: String, label: String, modifier: Modifier = Modifier) {
    Column(modifier.padding(vertical = 8.dp)) {
        Text(value, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun DayArrow(label: String, enabled: Boolean, forward: Boolean = false, onClick: () -> Unit) {
    val ink = MaterialTheme.colorScheme.onSurface
    Box(Modifier.size(48.dp).graphicsLayer { if (forward) rotationZ = 180f }, contentAlignment = Alignment.Center) {
        if (enabled) RinIconButton("back", label, onClick, size = 48.dp)
        else Glyph("back", tint = ink.copy(alpha = .28f), size = 20.dp)
    }
}

@Composable
private fun ActivityRangePicker(year: Int?, years: List<Int>, onRange: (Int?) -> Unit) {
    val colors = MaterialTheme.colorScheme
    var expanded by remember { mutableStateOf(false) }
    Box {
        Row(Modifier.heightIn(min = 48.dp).clip(RoundedCornerShape(24.dp)).background(colors.surfaceContainer)
            .clickable(role = Role.Button, onClickLabel = "Change time range") { expanded = true }.padding(horizontal = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(year?.toString() ?: "12 weeks", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
            Box(Modifier.graphicsLayer { rotationZ = -90f }) { Glyph("back", size = 16.dp) }
        }
        DropdownMenu(expanded, { expanded = false }, offset = DpOffset(0.dp, 6.dp), shape = RoundedCornerShape(16.dp),
            containerColor = colors.surfaceContainer, tonalElevation = 0.dp) {
            (listOf(null) + years).forEach { option ->
                val label = when (option) {
                    null -> "Last 12 weeks"
                    years.firstOrNull() -> "$option · This year"
                    else -> option.toString()
                }
                DropdownMenuItem(text = { Text(label) }, leadingIcon = { if (option == year) Glyph("check", "Selected", size = 18.dp) },
                    onClick = { expanded = false; if (option != year) onRange(option) })
            }
        }
    }
}

@Composable
private fun CalendarGrid(
    range: ActivityRange, selected: LocalDate, timeByDay: Map<LocalDate, Long>,
    palette: List<Color>, locale: Locale, selectableThrough: LocalDate, onDay: (LocalDate) -> Unit,
) {
    val ink = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val labelWidth = 32.dp
    val tickHeight = 22.dp
    val labelStyle = MaterialTheme.typography.labelSmall
    val labelHeight = with(LocalDensity.current) { labelStyle.lineHeight.toDp() }
    val rows = DAYS_PER_WEEK
    val start = range.gridStart
    val firstIndex = ChronoUnit.DAYS.between(start, range.firstDay).toInt()
    val lastIndex = ChronoUnit.DAYS.between(start, range.lastDay).toInt()
    val selectedIndex = ChronoUnit.DAYS.between(start, selected).toInt()
    val lastSelectableIndex = ChronoUnit.DAYS.between(start, minOf(range.lastDay, selectableThrough)).toInt()
    val firstMonth = range.firstDay.month.getDisplayName(TextStyle.FULL, locale)
    val lastMonth = range.lastDay.month.getDisplayName(TextStyle.FULL, locale)
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val cell = ((maxWidth - labelWidth).coerceAtLeast(1.dp) / range.weeks).coerceAtMost(28.dp)
        val rowHeight = maxOf(cell, labelHeight / 2)
        val chartWidth = cell * range.weeks
        Row {
            Column(Modifier.width(labelWidth)) {
                Spacer(Modifier.height(tickHeight))
                Box(Modifier.height(rowHeight * rows)) {
                    listOf(DayOfWeek.MONDAY, DayOfWeek.WEDNESDAY, DayOfWeek.FRIDAY).forEach { weekday ->
                        Text(weekday.getDisplayName(TextStyle.SHORT, locale),
                            Modifier.offset(y = rowHeight * (weekday.value - 1) + (rowHeight - labelHeight) / 2),
                            style = labelStyle, color = muted, maxLines = 1)
                    }
                }
            }
            Column(Modifier.width(chartWidth)) {
                Box(Modifier.width(chartWidth).height(tickHeight)) {
                    val ticks = generateSequence(range.firstDay) { it.plusMonths(1).withDayOfMonth(1) }
                        .takeWhile { it <= range.lastDay }
                    ticks.forEach { date ->
                        val week = ChronoUnit.DAYS.between(start, date).toInt() / rows
                        Text(date.month.getDisplayName(TextStyle.SHORT, locale), Modifier.offset(x = cell * week),
                            style = MaterialTheme.typography.labelSmall, color = muted, maxLines = 1)
                    }
                }
                Canvas(Modifier.size(chartWidth, rowHeight * rows)
                    .semantics { contentDescription = "$firstMonth to $lastMonth recording activity. Use Previous day and Next day to browse." }
                    .pointerInput(range, lastSelectableIndex, cell, rowHeight, onDay) {
                        detectTapGestures { tap ->
                            val side = cell.toPx()
                            val week = (tap.x / side).toInt()
                            val weekday = (tap.y / rowHeight.toPx()).toInt()
                            val index = week * rows + weekday
                            if (week in 0 until range.weeks && weekday in 0 until rows && index in firstIndex..lastSelectableIndex) {
                                onDay(start.plusDays(index.toLong()))
                            }
                        }
                    }) {
                    val side = cell.toPx()
                    val inset = minOf(2.dp.toPx(), side * .11f)
                    val radius = CornerRadius(minOf(3.dp.toPx(), side * .17f))
                    val square = Size(side - 2 * inset, side - 2 * inset)
                    val stepY = rowHeight.toPx()
                    val topInset = (stepY - square.height) / 2
                    for (index in firstIndex..lastIndex) {
                        val day = start.plusDays(index.toLong())
                        val origin = Offset((index / rows) * side + inset, (index % rows) * stepY + topInset)
                        val shade = if (index <= lastSelectableIndex) palette[activityLevel(timeByDay[day] ?: 0L)] else palette[0].copy(alpha = .35f)
                        drawRoundRect(shade, origin, square, radius)
                        if (index == selectedIndex) drawRoundRect(ink, origin, square, radius, style = Stroke(minOf(1.5.dp.toPx(), side * .24f)))
                    }
                }
            }
        }
    }
}

private fun courseId(lecture: Lecture): String = lecture.folder.ifBlank { lecture.unit.ifBlank { INBOX } }
private fun courseName(lecture: Lecture, courses: List<Course>): String = courseName(courseId(lecture), courses)
private fun courseName(id: String, courses: List<Course>): String = if (id == INBOX) "Inbox" else courses.firstOrNull { it.id == id }?.name ?: id

@Composable
private fun CourseActivity(lectures: List<Lecture>, courses: List<Course>, durations: Map<String, Long?>?, accent: Color) {
    val colors = MaterialTheme.colorScheme
    if (lectures.isEmpty()) {
        Text("No recordings this month.", style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
        return
    }
    val groups = remember(lectures, durations) {
        lectures.groupBy(::courseId).map { (id, items) ->
            val measured = items.mapNotNull { durations?.get(it.id) }
            Triple(id, items.size, measured.takeIf { it.isNotEmpty() }?.sum())
        }.sortedWith(compareByDescending<Triple<String, Int, Long?>> { it.third ?: 0L }.thenByDescending { it.second })
    }
    val maxDuration = groups.maxOf { it.third ?: 0L }
    groups.forEach { (id, count, duration) ->
        Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(courseName(id, courses), style = MaterialTheme.typography.titleSmall)
                    Text(if (count == 1) "1 lecture" else "$count lectures", style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                }
                Text(duration?.let(::activityDuration) ?: "—", style = MaterialTheme.typography.labelLarge)
            }
            if (duration != null && duration > 0 && maxDuration > 0) {
                Box(Modifier.padding(top = 8.dp).fillMaxWidth().height(3.dp).background(colors.surfaceContainerHigh, RoundedCornerShape(2.dp))) {
                    Box(Modifier.fillMaxWidth(duration.toFloat() / maxDuration).fillMaxHeight().background(accent, RoundedCornerShape(2.dp)))
                }
            }
        }
    }
}
