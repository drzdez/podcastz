package io.github.drzdez.podcastz.player

/**
 * Bluetooth headphones, amplifiers and cars fall asleep while nothing plays and swallow the first words after it, so
 * playback goes on a second before the place where it stopped.
 */
object Resume {
    const val BACK_MS = 1_000L

    /** After a shorter pause the output is still awake. */
    const val ASLEEP_AFTER_MS = 3_000L

    fun afterPause(positionMs: Long, pausedMs: Long): Long = if (pausedMs < ASLEEP_AFTER_MS) positionMs else fromSaved(positionMs)

    fun fromSaved(positionMs: Long): Long = (positionMs - BACK_MS).coerceAtLeast(0L)
}
