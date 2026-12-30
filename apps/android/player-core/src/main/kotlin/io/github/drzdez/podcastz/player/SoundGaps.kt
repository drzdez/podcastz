package io.github.drzdez.podcastz.player

/**
 * Counts places where the listener heard no sound though the episode was playing: [dropouts] = the audio output ran
 * out of data (the phone was too slow), [interruptions] = another app took the sound for a moment. Dropouts on the way
 * to Bluetooth headphones or a car cannot be seen here. Kept in [PlayerSettings.SOUND_GAPS] as
 * `dropouts|interruptions|episodeId|positionMs|epochMs`; the last three describe the last dropout.
 */
data class SoundGaps(
    val dropouts: Int = 0,
    val interruptions: Int = 0,
    val lastEpisodeId: String = "",
    val lastPositionMs: Long = 0,
    val lastAtMs: Long = 0,
) {
    fun withDropout(episodeId: String, positionMs: Long, atMs: Long) =
        copy(dropouts = dropouts + 1, lastEpisodeId = episodeId, lastPositionMs = positionMs, lastAtMs = atMs)

    fun withInterruption() = copy(interruptions = interruptions + 1)

    fun format(): String = listOf(dropouts, interruptions, lastEpisodeId, lastPositionMs, lastAtMs).joinToString("|")

    companion object {
        fun parse(value: String?): SoundGaps {
            val p = value?.split("|")?.takeIf { it.size == 5 } ?: return SoundGaps()
            return SoundGaps(p[0].toIntOrNull() ?: 0, p[1].toIntOrNull() ?: 0, p[2], p[3].toLongOrNull() ?: 0, p[4].toLongOrNull() ?: 0)
        }
    }
}
