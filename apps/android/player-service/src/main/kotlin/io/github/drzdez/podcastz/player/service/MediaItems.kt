package io.github.drzdez.podcastz.player.service

import android.content.Context
import android.graphics.Bitmap
import android.os.Bundle
import androidx.annotation.OptIn
import androidx.core.graphics.drawable.toBitmap
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaConstants
import io.github.drzdez.podcastz.player.Episode
import io.github.drzdez.podcastz.player.Folder
import io.github.drzdez.podcastz.player.Series
import java.io.ByteArrayOutputStream

/** The playable item of an episode; for the screens of the app, which send it to the service over a MediaController. */
fun Episode.toMediaItem(context: Context, config: PlayerConfig): MediaItem {
    val artwork = config.artwork ?: appIcon(context)
    val metadata = MediaMetadata.Builder()
        .setTitle(title)
        .setArtist(podcastTitle.ifEmpty { config.artist })
        .setDescription(description)
        .apply { if (artwork != null) setArtworkData(artwork, MediaMetadata.PICTURE_TYPE_FRONT_COVER) }
        .build()
    return MediaItem.Builder().setMediaId(id).setUri(uri).setMediaMetadata(metadata).build()
}

private fun appIcon(context: Context): ByteArray? = runCatching {
    val bmp = context.packageManager.getApplicationIcon(context.packageName).toBitmap(256, 256)
    ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
}.getOrNull()

/**
 * The library for Android Auto and other media browsers: the root with the folders of the app, in them the episodes.
 * The rows carry no artwork and no address (the service finds the episode by its id), so a list fits one transaction.
 */
internal object LibraryItems {
    const val ROOT = "root"

    fun root(config: PlayerConfig): MediaItem = folder(ROOT, config.name, MediaMetadata.MEDIA_TYPE_FOLDER_MIXED)

    fun folder(folder: Folder): MediaItem = folder(folder.id, folder.title, MediaMetadata.MEDIA_TYPE_FOLDER_PODCASTS)

    private fun folder(id: String, title: String, type: Int) = MediaItem.Builder()
        .setMediaId(id)
        .setMediaMetadata(MediaMetadata.Builder().setTitle(title).setIsBrowsable(true).setIsPlayable(false).setMediaType(type).build())
        .build()

    /** A list row: title, place in the podcast with the length and, for a started episode, its progress. */
    @OptIn(UnstableApi::class)
    fun row(context: Context, episode: Episode, all: List<Episode>): MediaItem {
        val series = Series.of(all, episode.id)
        val number = series.indexOfFirst { it.id == episode.id } + 1
        val metadata = MediaMetadata.Builder()
            .setTitle(episode.title)
            .setSubtitle(context.getString(R.string.podcastz_player_row, number, series.size, (episode.durationMs + 30_000) / 60_000))
            .setIsBrowsable(false)
            .setIsPlayable(true)
            .setMediaType(MediaMetadata.MEDIA_TYPE_PODCAST_EPISODE)
        if (episode.durationMs > 0 && episode.positionMs > 0) {
            metadata.setExtras(Bundle().apply {
                putInt(MediaConstants.EXTRAS_KEY_COMPLETION_STATUS, MediaConstants.EXTRAS_VALUE_COMPLETION_STATUS_PARTIALLY_PLAYED)
                putDouble(MediaConstants.EXTRAS_KEY_COMPLETION_PERCENTAGE, (episode.positionMs.toDouble() / episode.durationMs).coerceIn(0.0, 1.0))
            })
        }
        return MediaItem.Builder().setMediaId(episode.id).setMediaMetadata(metadata.build()).build()
    }
}
