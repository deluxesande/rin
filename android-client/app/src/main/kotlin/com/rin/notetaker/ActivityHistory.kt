package com.rin.notetaker

import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters

internal const val ACTIVITY_WEEKS = 12
internal const val DAYS_PER_WEEK = 7

internal fun activityStart(today: LocalDate): LocalDate = today
    .with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
    .minusWeeks((ACTIVITY_WEEKS - 1).toLong())

internal data class ActivityRange(val firstDay: LocalDate, val lastDay: LocalDate) {
    val gridStart: LocalDate = firstDay.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
    val weeks: Int = ChronoUnit.DAYS.between(gridStart, lastDay).toInt() / DAYS_PER_WEEK + 1
}

internal fun activityRange(today: LocalDate, year: Int?): ActivityRange = if (year == null) {
    ActivityRange(activityStart(today), today)
} else {
    val range = activityYearRange(year.coerceAtMost(today.year))
    range.copy(lastDay = minOf(today, range.lastDay))
}

internal fun activityYearRange(year: Int) = ActivityRange(LocalDate.of(year, 1, 1), LocalDate.of(year, 12, 31))

internal fun Lecture.recordedOn(zone: ZoneId): LocalDate = Instant.ofEpochMilli(createdAt).atZone(zone).toLocalDate()

internal fun activityLevel(durationMs: Long): Int = when {
    durationMs <= 0 -> 0
    durationMs < 5 * 60_000 -> 1
    durationMs < 15 * 60_000 -> 2
    durationMs < 30 * 60_000 -> 3
    else -> 4
}

private val transcriptWord = Regex("[\\p{L}\\p{N}][\\p{L}\\p{M}\\p{N}]*(?:['’\\p{Pd}][\\p{L}\\p{N}][\\p{L}\\p{M}\\p{N}]*)*")

internal fun transcriptWordCount(text: String): Int = transcriptWord.findAll(text).count()

internal fun activityDuration(durationMs: Long): String {
    val minutes = durationMs / 60_000
    return when {
        durationMs == 0L -> "0m"
        minutes == 0L -> "<1m"
        minutes < 60 -> "${minutes}m"
        minutes % 60 == 0L -> "${minutes / 60}h"
        else -> "${minutes / 60}h ${minutes % 60}m"
    }
}
