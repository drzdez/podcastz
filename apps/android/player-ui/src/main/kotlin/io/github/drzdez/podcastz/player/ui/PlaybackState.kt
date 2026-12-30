package io.github.drzdez.podcastz.player.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.media3.common.Player
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive

/** What the player does now, for drawing. */
data class PlaybackState(
    val episodeId: String = "",
    val positionMs: Long = 0,
    val durationMs: Long = 0,
    val playing: Boolean = false,
    val speed: Float = 1f,
    val error: String? = null,
)

/** Follows [player] (a MediaController) four times a second while the composable is on the screen. */
@Composable
fun rememberPlaybackState(player: Player?): PlaybackState {
    var state by remember(player) { mutableStateOf(player?.read() ?: PlaybackState()) }
    LaunchedEffect(player) {
        while (player != null && isActive) {
            state = player.read()
            delay(250)
        }
    }
    return state
}

private fun Player.read() = PlaybackState(
    episodeId = currentMediaItem?.mediaId.orEmpty(),
    positionMs = currentPosition.coerceAtLeast(0),
    durationMs = duration.coerceAtLeast(0),
    playing = playWhenReady && playbackState != Player.STATE_ENDED && playbackState != Player.STATE_IDLE,
    speed = playbackParameters.speed,
    error = playerError?.errorCodeName,
)

fun clock(ms: Long): String {
    val s = ms / 1000
    return if (s >= 3600) "%d:%02d:%02d".format(s / 3600, s / 60 % 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
}
