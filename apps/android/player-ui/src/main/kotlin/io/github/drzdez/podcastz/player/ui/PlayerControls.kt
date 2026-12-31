package io.github.drzdez.podcastz.player.ui

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.media3.common.Player
import io.github.drzdez.podcastz.player.AfterEnd
import io.github.drzdez.podcastz.player.EpisodeSkip

/** Titles for the labels of the skip buttons; null = there is no such episode. */
data class SkipTitles(val previous: String?, val current: String, val next: String?)

/**
 * Seek bar with times, previous, −15 s, play, +30 s, next. A skip here also starts a paused player; in a car and on
 * headphones, which talk to the service directly, a pause stays.
 */
@Composable
fun PlayerControls(player: Player, state: PlaybackState, modifier: Modifier = Modifier, titles: SkipTitles? = null) {
    Column(modifier) {
        // while the thumb is held it follows the finger, the player seeks when it is released
        var dragged by remember(state.episodeId) { mutableStateOf<Float?>(null) }
        val end = state.durationMs.coerceAtLeast(1).toFloat()
        val shown = dragged ?: state.positionMs.toFloat().coerceIn(0f, end)
        Slider(
            value = shown, valueRange = 0f..end, enabled = state.durationMs > 0,
            onValueChange = { dragged = it },
            onValueChangeFinished = { dragged?.let { player.seekTo(it.toLong()) }; dragged = null },
        )
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
            Text(clock(shown.toLong()), style = MaterialTheme.typography.labelMedium)
            Text(clock(state.durationMs), style = MaterialTheme.typography.labelMedium)
        }
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly, Alignment.CenterVertically) {
            val leaves = EpisodeSkip.leavesEpisode(state.positionMs, titles == null || titles.previous != null)
            SkipButton(R.drawable.podcastz_previous, if (leaves) R.string.podcastz_previous else R.string.podcastz_from_start, if (leaves) titles?.previous else titles?.current) {
                player.seekToPrevious()
                player.play()
            }
            SeekButton(R.string.podcastz_back, R.string.podcastz_back_long) { player.seekBack() }
            PlayButton(player, state, Modifier.size(64.dp))
            SeekButton(R.string.podcastz_forward, R.string.podcastz_forward_long) { player.seekForward() }
            SkipButton(R.drawable.podcastz_next, R.string.podcastz_next, titles?.next, enabled = titles == null || titles.next != null) {
                player.seekToNext()
                player.play()
            }
        }
    }
}

@Composable
fun PlayButton(player: Player, state: PlaybackState, modifier: Modifier = Modifier) {
    FilledIconButton(onClick = { if (state.playing) player.pause() else player.start() }, modifier = modifier) {
        Icon(
            painterResource(if (state.playing) R.drawable.podcastz_pause else R.drawable.podcastz_play),
            stringResource(if (state.playing) R.string.podcastz_pause else R.string.podcastz_play),
        )
    }
}

/** Play also after the end (from the beginning) and after an error. */
private fun Player.start() {
    if (playbackState == Player.STATE_ENDED) seekTo(0)
    if (playbackState == Player.STATE_IDLE) prepare()
    play()
}

@Composable
private fun SkipButton(@DrawableRes icon: Int, @StringRes label: Int, title: String?, enabled: Boolean = true, onClick: () -> Unit) =
    IconButton(onClick, enabled = enabled) { Icon(painterResource(icon), listOfNotNull(stringResource(label), title).joinToString(": ")) }

@Composable
private fun SeekButton(@StringRes text: Int, @StringRes label: Int, onClick: () -> Unit) {
    val description = stringResource(label)
    TextButton(onClick, Modifier.semantics { contentDescription = description }) { Text(stringResource(text)) }
}

val SPEEDS = listOf(0.8f, 0.9f, 1f, 1.1f, 1.2f, 1.35f, 1.5f, 1.75f, 2f)

@Composable
fun SpeedChoice(speed: Float, onSpeed: (Float) -> Unit, modifier: Modifier = Modifier) =
    Choice(R.string.podcastz_speed, SPEEDS, { kotlin.math.abs(it - speed) < 0.01f }, { "$it×" }, onSpeed, modifier)

@Composable
fun AfterEndChoice(mode: AfterEnd, onMode: (AfterEnd) -> Unit, modifier: Modifier = Modifier) =
    Choice(R.string.podcastz_after_end, AfterEnd.entries, { it == mode }, {
        stringResource(when (it) {
            AfterEnd.NEXT -> R.string.podcastz_after_next
            AfterEnd.STOP -> R.string.podcastz_after_stop
            AfterEnd.REPEAT -> R.string.podcastz_after_repeat
        })
    }, onMode, modifier)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun <T> Choice(@StringRes title: Int, items: List<T>, selected: (T) -> Boolean, label: @Composable (T) -> String, onPick: (T) -> Unit, modifier: Modifier) {
    Column(modifier) {
        Text(stringResource(title), style = MaterialTheme.typography.titleSmall)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (item in items) FilterChip(selected(item), { onPick(item) }, { Text(label(item)) })
        }
    }
}
