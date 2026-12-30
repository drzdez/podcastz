package io.github.drzdez.podcastz.player.service

import androidx.annotation.OptIn
import androidx.media3.common.ForwardingSimpleBasePlayer
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture

/**
 * The player given to the media session. The real one holds a single episode, so it offers no next/previous; this one
 * always does and hands them to [onSkip]. [beforePlay] is called when a stopped player is asked to play.
 */
@OptIn(UnstableApi::class)
internal class SkippingPlayer(
    player: Player,
    private val beforePlay: () -> Unit,
    private val onSkip: (forward: Boolean) -> Unit,
) : ForwardingSimpleBasePlayer(player) {

    override fun getState(): State {
        val state = super.getState()
        val commands = state.availableCommands.buildUpon().addAll(*NEXT, *PREVIOUS).build()
        return state.buildUpon().setAvailableCommands(commands).build()
    }

    override fun handleSetPlayWhenReady(playWhenReady: Boolean): ListenableFuture<*> {
        if (playWhenReady && !player.playWhenReady) beforePlay()
        return super.handleSetPlayWhenReady(playWhenReady)
    }

    override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int): ListenableFuture<*> {
        val forward = when (seekCommand) {
            in NEXT -> true
            in PREVIOUS -> false
            else -> return super.handleSeek(mediaItemIndex, positionMs, seekCommand)
        }
        onSkip(forward)
        return Futures.immediateVoidFuture()
    }

    private companion object {
        val NEXT = intArrayOf(Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM)
        val PREVIOUS = intArrayOf(Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM)
    }
}
