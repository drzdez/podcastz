package io.github.drzdez.podcastz.player.service

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.view.KeyEvent
import androidx.annotation.OptIn
import androidx.core.content.IntentCompat
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.analytics.AnalyticsListener
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.AudioTrackAudioOutputProvider
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.audio.DefaultAudioTrackBufferSizeProvider
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.extractor.DefaultExtractorsFactory
import androidx.media3.session.CommandButton
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import androidx.media3.session.SessionError
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.SettableFuture
import io.github.drzdez.podcastz.player.AfterEnd
import io.github.drzdez.podcastz.player.Episode
import io.github.drzdez.podcastz.player.EpisodeSkip
import io.github.drzdez.podcastz.player.HoldSeek
import io.github.drzdez.podcastz.player.Place
import io.github.drzdez.podcastz.player.PlayerSettings
import io.github.drzdez.podcastz.player.Resume
import io.github.drzdez.podcastz.player.Series
import io.github.drzdez.podcastz.player.SoundGaps
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * Playback in the background: one ExoPlayer with a media session, so the notification, the lock screen, headphones and
 * a car control it; a media library for Android Auto. The position is saved every 5 s while playing, on pause, when the
 * app is swiped away and when the service ends. The app declares a subclass in its manifest and its Application
 * implements [PlayerHost].
 */
@OptIn(UnstableApi::class)
open class PodcastPlaybackService : MediaLibraryService() {

    private var session: MediaLibrarySession? = null

    /** The real player; the session and its controllers use it through [SkippingPlayer]. */
    private var player: ExoPlayer? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var ticker: Job? = null

    /** Requests to start an episode finish in the order they came, so the last choice wins. */
    private val startOrder = Mutex()

    private val episodeSkip = EpisodeSkip()

    private val gapWrites = Mutex()

    /** When (elapsed time) the playback was paused; null while it plays and after a jump elsewhere. */
    private var pausedAt: Long? = null

    /** An arrow key being held: moves inside the episode until it is released. */
    private var hold: Job? = null
    private var holdMoved = false

    private val host get() = application as? PlayerHost ?: error("the Application must implement PlayerHost")
    private val source get() = host.episodeSource
    private val store get() = host.playerStore
    private val config get() = host.playerConfig

    override fun onCreate() {
        super.onCreate()
        // the episodes are MP3s of constant bitrate; seeking by it lands at the times in the manifest,
        // the seek table of an MP3 is only approximate
        val extractors = DefaultExtractorsFactory()
            .setConstantBitrateSeekingEnabled(true)
            .setConstantBitrateSeekingAlwaysEnabled(true)
        val player = ExoPlayer.Builder(this, renderers(), DefaultMediaSourceFactory(this, extractors))
            .setAudioAttributes(
                AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_SPEECH).build(),
                /* handleAudioFocus = */ true,
            )
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_LOCAL)
            .setSeekBackIncrementMs(SEEK_BACK_MS)
            .setSeekForwardIncrementMs(SEEK_FORWARD_MS)
            .build()
        this.player = player
        player.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (isPlaying) {
                    startTicker()
                    rememberEpisode()
                } else {
                    ticker?.cancel()
                    savePosition()
                }
            }

            override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
                pausedAt = if (playWhenReady) null else SystemClock.elapsedRealtime()
            }

            override fun onPositionDiscontinuity(oldPosition: Player.PositionInfo, newPosition: Player.PositionInfo, reason: Int) {
                pausedAt = null
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED) {
                    savePosition()
                    scope.launch { continueAfterEnd() }
                }
            }

            override fun onPlaybackSuppressionReasonChanged(reason: Int) {
                if (reason == Player.PLAYBACK_SUPPRESSION_REASON_TRANSIENT_AUDIO_FOCUS_LOSS) countGap { it.withInterruption() }
            }
        })
        player.addAnalyticsListener(object : AnalyticsListener {
            override fun onAudioUnderrun(eventTime: AnalyticsListener.EventTime, bufferSize: Int, bufferSizeMs: Long, elapsedSinceLastFeedMs: Long) {
                val id = player.currentMediaItem?.mediaId.orEmpty()
                val position = player.currentPosition
                // an output running empty after a pause or at the end of the episode is not a dropout
                if (!player.isPlaying || (player.duration > 0 && position > player.duration - END_MARGIN_MS)) return
                countGap { it.withDropout(id, position, System.currentTimeMillis()) }
            }
        })
        val activity = PendingIntent.getActivity(
            this, 0,
            Intent(this, config.activity).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        session = MediaLibrarySession.Builder(this, SkippingPlayer(player, ::goBackAfterPause, ::skip), LibraryCallback())
            .setSessionActivity(activity)
            .setMediaButtonPreferences(seekButtons())
            .build()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        savePosition()
        val player = player
        // Keep playing in the background when the user swipes the app away.
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0 ||
            player.playbackState == Player.STATE_ENDED
        ) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        savePosition()
        ticker?.cancel()
        scope.cancel()
        session?.run {
            player.release()
            release()
        }
        session = null
        player = null
        super.onDestroy()
    }

    /** The default renderers with a longer audio output buffer ([OUTPUT_BUFFER_US]). */
    private fun renderers() = object : DefaultRenderersFactory(this) {
        override fun buildAudioSink(context: Context, enableFloatOutput: Boolean, enableAudioOutputPlaybackParams: Boolean): AudioSink =
            DefaultAudioSink.Builder(context)
                .setEnableFloatOutput(enableFloatOutput)
                .setEnableAudioOutputPlaybackParameters(enableAudioOutputPlaybackParams)
                .setAudioOutputProvider(
                    AudioTrackAudioOutputProvider.Builder(context)
                        .setAudioTrackBufferSizeProvider(
                            DefaultAudioTrackBufferSizeProvider.Builder().setTargetPcmBufferDurationUs(OUTPUT_BUFFER_US).build(),
                        )
                        .build(),
                )
                .build()
    }

    /** Updates the [SoundGaps] counters, one change after another. */
    private fun countGap(change: (SoundGaps) -> SoundGaps) {
        scope.launch {
            gapWrites.withLock {
                // read every time: the app may have reset the counters
                store.saveSetting(PlayerSettings.SOUND_GAPS, change(SoundGaps.parse(setting(PlayerSettings.SOUND_GAPS))).format())
            }
        }
    }

    /** A setting that cannot be read counts as not set. */
    private suspend fun setting(key: String): String? = readOr(null) { store.setting(key) }

    private suspend fun <T> readOr(otherwise: T, read: suspend () -> T): T =
        try { read() } catch (e: CancellationException) { throw e } catch (_: Exception) { otherwise }

    /** After a longer pause goes on a little earlier ([Resume]), unless the listener moved elsewhere meanwhile. */
    private fun goBackAfterPause() {
        val player = player ?: return
        val since = pausedAt ?: return
        if (player.playbackState != Player.STATE_READY) return
        val target = Resume.afterPause(player.currentPosition, SystemClock.elapsedRealtime() - since)
        if (target != player.currentPosition) player.seekTo(target)
    }

    /** Next/previous episode ([EpisodeSkip]); quick presses are handled one after another. */
    private fun skip(forward: Boolean) {
        pausedAt = null // a play right after the skip must not move the place being left
        scope.launch {
            startOrder.withLock {
                val episodes = readOr(null) { source.episodes() } ?: return@withLock
                val player = player ?: return@withLock
                val id = player.currentMediaItem?.mediaId?.takeIf { it.isNotEmpty() } ?: return@withLock
                val from = Place(id, player.currentPosition.coerceAtLeast(0L))
                val target = (if (forward) episodeSkip.next(episodes, from) else episodeSkip.previous(episodes, from)) ?: return@withLock
                if (target.episodeId == id) {
                    player.seekTo(target.positionMs)
                } else {
                    val episode = episodes.firstOrNull { it.id == target.episodeId } ?: return@withLock
                    savePosition() // the episode being left
                    player.setMediaItem(episode.toMediaItem(this@PodcastPlaybackService, config), target.positionMs)
                }
                player.prepare()
            }
        }
    }

    /**
     * Arrow keys of a car or a headset: a click on next/previous skips when the key is released, a
     * held key moves inside the episode. Fast forward/rewind (what some cars send for a held
     * arrow) moves at once.
     */
    private fun onArrowKey(event: KeyEvent, forward: Boolean) {
        val skipKey = isSkip(event.keyCode)
        when (event.action) {
            KeyEvent.ACTION_DOWN -> if (event.repeatCount == 0) {
                hold?.cancel()
                holdMoved = false
                hold = scope.launch {
                    if (skipKey) delay(HoldSeek.HOLD_MS)
                    holdMoved = true
                    for (step in 0 until HoldSeek.MAX_STEPS) {
                        val player = player ?: break
                        player.seekTo(HoldSeek.target(player.currentPosition, player.duration, forward, step))
                        delay(HoldSeek.INTERVAL_MS)
                    }
                }
            }
            KeyEvent.ACTION_UP -> {
                val pressed = hold != null
                hold?.cancel()
                hold = null
                if (pressed && skipKey && !holdMoved) skip(forward)
            }
        }
    }

    /** The 15 s back / 30 s forward buttons stay next to the skip buttons in the notification and the car. */
    private fun seekButtons(): List<CommandButton> = listOf(
        CommandButton.Builder(CommandButton.ICON_SKIP_BACK_15)
            .setPlayerCommand(Player.COMMAND_SEEK_BACK)
            .setDisplayName(getString(R.string.podcastz_player_back))
            .setSlots(CommandButton.SLOT_BACK_SECONDARY, CommandButton.SLOT_OVERFLOW)
            .build(),
        CommandButton.Builder(CommandButton.ICON_SKIP_FORWARD_30)
            .setPlayerCommand(Player.COMMAND_SEEK_FORWARD)
            .setDisplayName(getString(R.string.podcastz_player_forward))
            .setSlots(CommandButton.SLOT_FORWARD_SECONDARY, CommandButton.SLOT_OVERFLOW)
            .build(),
    )

    private fun startTicker() {
        ticker?.cancel()
        ticker = scope.launch {
            while (isActive) {
                delay(SAVE_INTERVAL_MS)
                savePosition()
            }
        }
    }

    /**
     * Applies the [AfterEnd] setting when an episode has ended: play the next episode of the
     * podcast (always from its beginning, even when it was partly heard before; optional episodes only when enabled),
     * repeat the episode, or stay stopped.
     */
    private suspend fun continueAfterEnd() {
        val player = player ?: return
        val endedId = player.currentMediaItem?.mediaId?.takeIf { it.isNotEmpty() } ?: return
        val mode = AfterEnd.parse(setting(PlayerSettings.AFTER_END))
        // the user may have started something else meanwhile
        if (player.playbackState != Player.STATE_ENDED || player.currentMediaItem?.mediaId != endedId) return
        when (mode) {
            AfterEnd.STOP -> Unit
            AfterEnd.REPEAT -> {
                player.seekTo(0)
                player.play()
            }
            AfterEnd.NEXT -> {
                val optional = PlayerSettings.playOptional(setting(PlayerSettings.PLAY_OPTIONAL))
                val next = readOr(null) { Series.autoplay(source.episodes(), endedId, optional) } ?: return
                if (player.playbackState != Player.STATE_ENDED || player.currentMediaItem?.mediaId != endedId) return
                player.setMediaItem(next.toMediaItem(this, config), 0L)
                player.prepare()
                player.play()
            }
        }
    }

    /**
     * At the end of the episode the saved position is 0, whichever callback triggers the save.
     */
    private fun savePosition() {
        val player = player ?: return
        val episodeId = player.currentMediaItem?.mediaId?.takeIf { it.isNotEmpty() } ?: return
        val position = if (player.playbackState == Player.STATE_ENDED) 0L else player.currentPosition.coerceAtLeast(0L)
        store.savePosition(episodeId, position)
    }

    /** Keeps the id of the playing episode for [LibraryCallback.onPlaybackResumption]. */
    private fun rememberEpisode() {
        val id = player?.currentMediaItem?.mediaId?.takeIf { it.isNotEmpty() } ?: return
        store.saveSetting(PlayerSettings.LAST_EPISODE, id)
    }

    /** Runs [block] on the main thread (the player's) and hands its result to Media3. */
    private fun <T> future(block: suspend () -> T): ListenableFuture<T> {
        val result = SettableFuture.create<T>()
        scope.launch {
            try { result.set(block()) } catch (e: Exception) { result.setException(e) }
        }.invokeOnCompletion { if (!result.isDone) result.cancel(false) }
        return result
    }

    private fun <T> futureInOrder(block: suspend () -> T): ListenableFuture<T> = future { startOrder.withLock { block() } }

    /** The playable item of [episode] at its saved position, for a controller outside the app. */
    private suspend fun startOf(episode: Episode, positionMs: Long = C.TIME_UNSET): MediaSession.MediaItemsWithStartPosition {
        savePosition() // the episode being left
        val start = if (positionMs != C.TIME_UNSET) positionMs else Resume.fromSaved(readOr(0L) { store.position(episode.id) })
        player?.takeIf { it.mediaItemCount == 0 }?.let { player ->
            PlayerSettings.speed(setting(PlayerSettings.SPEED))?.let(player::setPlaybackSpeed)
        }
        return MediaSession.MediaItemsWithStartPosition(listOf(episode.toMediaItem(this, config)), 0, start)
    }

    private suspend fun episodeToResume(all: List<Episode>): Episode? = Series.toResume(all, setting(PlayerSettings.LAST_EPISODE))

    private fun row(episode: Episode, all: List<Episode>) = LibraryItems.row(this, episode, all)

    private inner class LibraryCallback : MediaLibrarySession.Callback {

        /** Only keys sent by the system: the notification's own intents name the component and have no release. */
        override fun onMediaButtonEvent(session: MediaSession, controllerInfo: MediaSession.ControllerInfo, intent: Intent): Boolean {
            val event = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_KEY_EVENT, KeyEvent::class.java) ?: return false
            val forward = isForward(event.keyCode) ?: return false
            if (intent.component != null || controllerInfo.controllerVersion != MediaSession.ControllerInfo.LEGACY_CONTROLLER_VERSION ||
                player?.currentMediaItem == null
            ) return false
            onArrowKey(event, forward)
            return true
        }

        override fun onGetLibraryRoot(
            session: MediaLibrarySession, browser: MediaSession.ControllerInfo, params: LibraryParams?,
        ): ListenableFuture<LibraryResult<MediaItem>> = future {
            LibraryResult.ofItem(LibraryItems.root(config), params)
        }

        override fun onGetItem(
            session: MediaLibrarySession, browser: MediaSession.ControllerInfo, mediaId: String,
        ): ListenableFuture<LibraryResult<MediaItem>> = future {
            val item = if (mediaId == LibraryItems.ROOT) LibraryItems.root(config) else {
                source.folders().firstOrNull { it.id == mediaId }?.let(LibraryItems::folder)
                    ?: source.episodes().let { all -> all.firstOrNull { it.id == mediaId }?.let { row(it, all) } }
            }
            if (item == null) LibraryResult.ofError(SessionError.ERROR_BAD_VALUE) else LibraryResult.ofItem(item, null)
        }

        override fun onGetChildren(
            session: MediaLibrarySession, browser: MediaSession.ControllerInfo,
            parentId: String, page: Int, pageSize: Int, params: LibraryParams?,
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = future {
            val items = if (parentId == LibraryItems.ROOT) source.folders().map(LibraryItems::folder) else {
                source.folders().firstOrNull { it.id == parentId }?.let { folder ->
                    val all = source.episodes()
                    val byId = all.associateBy { it.id }
                    // only the rows of the page are built
                    Series.page(folder.episodeIds.mapNotNull(byId::get), page, pageSize).map { row(it, all) }
                }
            }
            if (items == null) LibraryResult.ofError(SessionError.ERROR_BAD_VALUE)
            else LibraryResult.ofItemList(if (parentId == LibraryItems.ROOT) Series.page(items, page, pageSize) else items, params)
        }

        override fun onSearch(
            session: MediaLibrarySession, browser: MediaSession.ControllerInfo, query: String, params: LibraryParams?,
        ): ListenableFuture<LibraryResult<Void>> = future {
            session.notifySearchResultChanged(browser, query, Series.search(source.episodes(), query).size, params)
            LibraryResult.ofVoid()
        }

        override fun onGetSearchResult(
            session: MediaLibrarySession, browser: MediaSession.ControllerInfo,
            query: String, page: Int, pageSize: Int, params: LibraryParams?,
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = future {
            val all = source.episodes()
            val found = Series.page(Series.search(all, query), page, pageSize)
            LibraryResult.ofItemList(found.map { row(it, all) }, params)
        }

        /**
         * The app's own screens send complete items; Android Auto sends only the id of a list row or
         * a voice query, which becomes the episode at its saved position.
         */
        override fun onSetMediaItems(
            mediaSession: MediaSession, controller: MediaSession.ControllerInfo,
            mediaItems: List<MediaItem>, startIndex: Int, startPositionMs: Long,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            val request = mediaItems.getOrNull(if (startIndex == C.INDEX_UNSET) 0 else startIndex)
            if (request == null || mediaItems.all { it.localConfiguration != null }) {
                return super.onSetMediaItems(mediaSession, controller, mediaItems, startIndex, startPositionMs)
            }
            return futureInOrder {
                val all = source.episodes()
                val query = request.requestMetadata.searchQuery
                val episode = all.firstOrNull { it.id == request.mediaId }
                    ?: (if (query != null) Series.search(all, query).firstOrNull() ?: episodeToResume(all) else null)
                    ?: throw IllegalArgumentException("unknown episode ${request.mediaId}")
                startOf(episode, startPositionMs)
            }
        }

        /** Play without a chosen episode (car or headset button): go on where the listener stopped. */
        override fun onPlaybackResumption(
            mediaSession: MediaSession, controller: MediaSession.ControllerInfo, isForPlayback: Boolean,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> = futureInOrder {
            startOf(episodeToResume(source.episodes()) ?: throw IllegalStateException("no episodes"))
        }
    }

    companion object {
        /** The direction of an arrow key, null for other keys. */
        private fun isForward(keyCode: Int): Boolean? = when (keyCode) {
            KeyEvent.KEYCODE_MEDIA_NEXT, KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> true
            KeyEvent.KEYCODE_MEDIA_PREVIOUS, KeyEvent.KEYCODE_MEDIA_REWIND -> false
            else -> null
        }

        private fun isSkip(keyCode: Int) = keyCode == KeyEvent.KEYCODE_MEDIA_NEXT || keyCode == KeyEvent.KEYCODE_MEDIA_PREVIOUS

        /**
         * Sound prepared ahead in the audio output: 1 s, as music players use (foobar2000 default);
         * the Media3 default is 0.5 s. It covers a phone busy with something else.
         */
        const val OUTPUT_BUFFER_US = 1_000_000
        const val END_MARGIN_MS = 2_000L
        const val SAVE_INTERVAL_MS = 5_000L
        const val SEEK_BACK_MS = 15_000L
        const val SEEK_FORWARD_MS = 30_000L
    }
}
