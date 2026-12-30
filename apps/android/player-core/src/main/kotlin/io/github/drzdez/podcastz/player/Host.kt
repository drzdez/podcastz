package io.github.drzdez.podcastz.player

/**
 * One episode as the player sees it. [id] is unique in the whole app. Episodes with the same [podcastId] are one
 * series: next, previous and autoplay stay inside it. [uri] is anything the player can open (file, content, asset, https).
 */
data class Episode(
    val id: String,
    val title: String,
    val uri: String,
    val description: String = "",
    val durationMs: Long = 0,
    /** Where the listener stopped, for the progress shown in lists. */
    val positionMs: Long = 0,
    val podcastId: String = "",
    /** Shown under the title in the notification and the car; empty = the artist of the player configuration. */
    val podcastTitle: String = "",
    /** The listener may leave it out; autoplay skips it when [PlayerSettings.PLAY_OPTIONAL] is off. */
    val optional: Boolean = false,
)

/** A folder shown by a car or another media browser. [id] must not equal the id of an episode. */
data class Folder(val id: String, val title: String, val episodeIds: List<String>)

/** Where the episodes come from. The functions may wait until the app has loaded its data. */
interface EpisodeSource {
    /** All episodes; those of one podcast in the order of playing. */
    suspend fun episodes(): List<Episode>

    suspend fun folders(): List<Folder>
}

/** Where positions and settings are kept. The player itself stores nothing. */
interface PlayerStore {
    suspend fun position(episodeId: String): Long

    /**
     * Returns at once; the app writes in the order of the calls, also when the service is being destroyed
     * (so not in a scope that ends with it).
     */
    fun savePosition(episodeId: String, positionMs: Long)

    /** Sees every [saveSetting] called before it, also one that is still waiting to be written. */
    suspend fun setting(key: String): String?

    /** Returns at once, like [savePosition]. */
    fun saveSetting(key: String, value: String)
}

/** Names of the settings in [PlayerStore], the same in every podcastz player. */
object PlayerSettings {
    const val AFTER_END = "podcast_after_end"
    const val PLAY_OPTIONAL = "podcast_play_optional"
    const val LAST_EPISODE = "podcast_last_episode"
    const val SPEED = "podcast_speed"
    const val SOUND_GAPS = "podcast_sound_gaps"

    fun playOptional(value: String?): Boolean = value != "0"

    /** A usable speed, null when nothing usable is stored. */
    fun speed(value: String?): Float? = value?.toFloatOrNull()?.takeIf { it in 0.25f..4f }
}
