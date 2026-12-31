package io.github.drzdez.podcastz.player

/** An episode and the position in it. */
data class Place(val episodeId: String, val positionMs: Long)

/**
 * Where the skip buttons lead. Next: the beginning of the next episode. Previous: the beginning of this episode, and
 * when already there the previous one from its beginning; right after Next it returns to the place Next was pressed at.
 */
class EpisodeSkip {
    /** Places left by Next, the latest last; valid only while [arrivedId] is the current episode. */
    private val left = ArrayDeque<Place>()
    private var arrivedId: String? = null

    /** Null when [from] is the last episode (or unknown). */
    fun next(episodes: List<Episode>, from: Place): Place? {
        val next = Series.next(episodes, from.episodeId) ?: return null
        if (from.episodeId != arrivedId) left.clear()
        left.addLast(from)
        return Place(next.id, 0).also { arrivedId = it.episodeId }
    }

    fun previous(episodes: List<Episode>, from: Place): Place {
        if (from.episodeId != arrivedId || from.positionMs > AT_START_MS) left.clear()
        val start = Place(from.episodeId, 0)
        if (from.positionMs > AT_START_MS) return start
        val target = left.removeLastOrNull() ?: Series.previous(episodes, from.episodeId)?.let { Place(it.id, 0) } ?: start
        arrivedId = target.episodeId
        return target
    }

    companion object {
        /** Up to here the listener is still at the beginning of the episode. */
        const val AT_START_MS = 5_000L

        /** What the label of Previous says: true = another episode, false = this one from its beginning. */
        fun leavesEpisode(positionMs: Long, hasPrevious: Boolean): Boolean = hasPrevious && positionMs <= AT_START_MS
    }
}

/** What a held arrow does: the step grows after a while, a lost key release ends it. */
object HoldSeek {
    /** A next/previous key held this long moves inside the episode instead of skipping. */
    const val HOLD_MS = 600L
    const val INTERVAL_MS = 400L
    const val MAX_STEPS = 150
    private const val END_GAP_MS = 3_000L

    fun stepMs(step: Int): Long = if (step < 10) 10_000L else 30_000L

    /** The position after one step; never past the end, so holding does not start the next episode. */
    fun target(positionMs: Long, durationMs: Long, forward: Boolean, step: Int): Long {
        if (!forward) return (positionMs - stepMs(step)).coerceAtLeast(0L)
        val target = positionMs + stepMs(step)
        return if (durationMs > 0) target.coerceAtMost(maxOf(positionMs, durationMs - END_GAP_MS)) else target
    }
}
