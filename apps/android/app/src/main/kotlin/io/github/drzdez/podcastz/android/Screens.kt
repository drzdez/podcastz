package io.github.drzdez.podcastz.android

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import io.github.drzdez.podcastz.player.AfterEnd
import io.github.drzdez.podcastz.player.EpisodeManifest
import io.github.drzdez.podcastz.player.PlayerSettings
import io.github.drzdez.podcastz.player.ui.AfterEndChoice
import io.github.drzdez.podcastz.player.ui.PlayButton
import io.github.drzdez.podcastz.player.ui.PlaybackState
import io.github.drzdez.podcastz.player.ui.PlayerControls
import io.github.drzdez.podcastz.player.ui.SpeedChoice
import io.github.drzdez.podcastz.player.ui.Transcript
import io.github.drzdez.podcastz.player.ui.clock
import io.github.drzdez.podcastz.player.ui.rememberPlaybackState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun Screens(app: App, controller: MediaController?) {
    val podcasts by app.podcasts.collectAsState()
    val state = rememberPlaybackState(controller)
    var inPlayer by rememberSaveable { mutableStateOf(false) }
    val playing = podcasts?.firstNotNullOfOrNull { p -> p.episodes.firstOrNull { it.id == state.episodeId }?.let { p to it } }
    var inSettings by rememberSaveable { mutableStateOf(false) }
    if (inSettings) {
        BackHandler { inSettings = false }
        SettingsScreen(app) { inSettings = false }
    } else if (inPlayer && playing != null && controller != null) {
        BackHandler { inPlayer = false }
        PlayerScreen(app, controller, state, playing.first, playing.second) { inPlayer = false }
    } else {
        LibraryScreen(app, controller, state, podcasts, playing?.second, { inSettings = true }) { id ->
            // only the id: the service starts the episode where the listener stopped
            if (id != state.episodeId) controller?.run { setMediaItem(MediaItem.Builder().setMediaId(id).build()); prepare(); play() }
            inPlayer = true
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LibraryScreen(app: App, controller: Player?, state: PlaybackState, podcasts: List<Podcast>?, playing: Podcast.Item?, onSettings: () -> Unit, onOpen: (String) -> Unit) {
    val adding by app.adding.collectAsState()
    var deleting by remember { mutableStateOf<Podcast?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments(), app::import)
    val pick = { picker.launch(arrayOf("application/zip", "application/x-zip-compressed", "application/octet-stream", "audio/*")) }
    Scaffold(
        topBar = {
            TopAppBar({ Text(stringResource(R.string.app_name)) }, actions = {
                TextButton(onSettings) { Text(stringResource(R.string.app_settings)) }
                if (!podcasts.isNullOrEmpty()) TextButton(pick, enabled = !adding) { Text(stringResource(R.string.import_button)) }
            })
        },
        bottomBar = {
            val last = remember(podcasts) { app.store.settingNow(PlayerSettings.LAST_EPISODE) }
            val shown = playing ?: podcasts?.firstNotNullOfOrNull { p -> p.episodes.firstOrNull { it.id == last } }
            if (shown != null && controller != null) Surface(tonalElevation = 3.dp) {
                Row(
                    Modifier.fillMaxWidth().clickable { onOpen(shown.id) }.navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp),
                    Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
                ) {
                    Text(
                        if (playing == null) stringResource(R.string.continue_listening, shown.title) else shown.title,
                        Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis,
                    )
                    if (playing != null) PlayButton(controller, state)
                }
            }
        },
    ) { inner ->
        Column(Modifier.padding(inner).fillMaxSize()) {
            if (adding) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
                Text(stringResource(R.string.importing), Modifier.padding(16.dp))
            }
            if (podcasts != null && podcasts.isEmpty() && !adding) Column(Modifier.padding(24.dp), Arrangement.spacedBy(16.dp)) {
                Text(stringResource(R.string.empty_title), style = MaterialTheme.typography.headlineSmall)
                Text(stringResource(R.string.empty_text))
                Button(pick) { Text(stringResource(R.string.import_button)) }
                OutlinedButton(onSettings) { Text(stringResource(R.string.folder_title)) }
            }
            LazyColumn(Modifier.fillMaxSize()) {
                for (p in podcasts.orEmpty()) {
                    item(p.id) {
                        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(p.title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
                            TextButton({ deleting = p }) { Text(stringResource(R.string.delete)) }
                        }
                    }
                    items(p.episodes.size, { p.episodes[it].id }) { i ->
                        val e = p.episodes[i]
                        val position = if (e.id == state.episodeId) state.positionMs else app.store.positionNow(e.id)
                        val minutes = (e.durationMs + 30_000) / 60_000
                        Column(Modifier.fillMaxWidth().clickable(enabled = controller != null) { onOpen(e.id) }.padding(horizontal = 16.dp, vertical = 10.dp)) {
                            Text(
                                e.title, style = MaterialTheme.typography.bodyLarge,
                                color = if (e.id == state.episodeId) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                            )
                            val length = if (position >= 1000) stringResource(R.string.row_started, i + 1, minutes, clock(position)) else stringResource(R.string.row, i + 1, minutes)
                            Text(
                                if (e.optional) "$length · ${stringResource(R.string.optional)}" else length,
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        }
    }
    Messages(app)
    deleting?.let { p ->
        AlertDialog(
            { deleting = null },
            {
                TextButton({
                    if (p.episodes.any { it.id == state.episodeId }) controller?.run { stop(); clearMediaItems() }
                    app.delete(p)
                    deleting = null
                }) { Text(stringResource(R.string.delete)) }
            },
            dismissButton = { TextButton({ deleting = null }) { Text(stringResource(R.string.cancel)) } },
            text = { Text(stringResource(R.string.delete_question, p.title)) },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PlayerScreen(app: App, controller: Player, state: PlaybackState, podcast: Podcast, episode: Podcast.Item, onBack: () -> Unit) {
    val manifest by produceState<EpisodeManifest?>(null, episode) {
        value = null
        value = withContext(Dispatchers.IO) { app.library.manifest(episode) }
    }
    var settings by rememberSaveable { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar(
                { Text(podcast.title, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.titleMedium) },
                navigationIcon = { TextButton(onBack) { Text(stringResource(R.string.back)) } },
                actions = { TextButton({ settings = true }) { Text("${state.speed}× · ${stringResource(R.string.options)}") } },
            )
        },
        bottomBar = {
            Surface(tonalElevation = 3.dp) {
                PlayerControls(controller, state, Modifier.navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp))
            }
        },
    ) { inner ->
        Column(Modifier.padding(inner).fillMaxSize()) {
            Text(episode.title, Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            state.error?.let { Text(stringResource(R.string.error_play, it), Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error) }
            Transcript(manifest, state.positionMs, { controller.seekTo(it); controller.play() }, Modifier.weight(1f).fillMaxWidth())
        }
    }
    if (settings) {
        var mode by remember { mutableStateOf(AfterEnd.parse(app.store.settingNow(PlayerSettings.AFTER_END))) }
        AlertDialog(
            { settings = false }, { TextButton({ settings = false }) { Text(stringResource(R.string.done)) } },
            title = { Text(stringResource(R.string.settings)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    SpeedChoice(state.speed, { controller.setPlaybackSpeed(it); app.store.saveSetting(PlayerSettings.SPEED, it.toString()) })
                    AfterEndChoice(mode, { mode = it; app.store.saveSetting(PlayerSettings.AFTER_END, it.value) })
                }
            },
        )
    }
}
