package io.github.drzdez.podcastz.player.service

import android.app.Activity
import io.github.drzdez.podcastz.player.EpisodeSource
import io.github.drzdez.podcastz.player.PlayerStore

/** What the player needs from the app. Android creates the service itself, so the Application class hands this over. */
interface PlayerHost {
    val episodeSource: EpisodeSource
    val playerStore: PlayerStore
    val playerConfig: PlayerConfig
}

/** [activity] opens from the notification; [name] is the title of the library in a car. */
class PlayerConfig(
    val activity: Class<out Activity>,
    val name: String,
    /** Shown under the title of the episode, for example the name of the podcast. */
    val artist: String = name,
    /** PNG or JPEG; null = the icon of the app. */
    val artwork: ByteArray? = null,
)
