package io.github.drzdez.podcastz.android

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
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
import io.github.drzdez.podcastz.player.ui.SkipTitles
import io.github.drzdez.podcastz.player.ui.SpeedChoice
import io.github.drzdez.podcastz.player.ui.Transcript
import io.github.drzdez.podcastz.player.ui.rememberPlaybackState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** What the screens share: the app, the player and what it plays. */
private class Playing(val app: App, val controller: MediaController?, val state: PlaybackState, val podcast: Podcast?, val episode: Podcast.Item?) {
    /** Only the id: the service starts the episode where the listener stopped. An episode already loaded goes on. */
    fun play(id: String) {
        val player = controller ?: return
        if (id != state.episodeId) { player.setMediaItem(MediaItem.Builder().setMediaId(id).build()); player.prepare() }
        else if (player.playbackState == Player.STATE_ENDED) player.seekTo(0)
        else if (player.playbackState == Player.STATE_IDLE) player.prepare()
        player.play()
    }
}

@Composable
fun Screens(app: App, controller: MediaController?) {
    val podcasts by app.podcasts.collectAsState()
    val view by app.view.collectAsState()
    val state = rememberPlaybackState(controller)
    val at = podcasts?.firstNotNullOfOrNull { p -> p.episodes.firstOrNull { it.id == state.episodeId }?.let { p to it } }
    val playing = Playing(app, controller, state, at?.first, at?.second)
    var opened by rememberSaveable { mutableStateOf<String?>(null) }
    // a flag, not the episode: the text follows the player to the next episode
    var inText by rememberSaveable { mutableStateOf(false) }
    var inSettings by rememberSaveable { mutableStateOf(false) }
    var inManage by rememberSaveable { mutableStateOf(false) }
    val podcast = podcasts?.firstOrNull { it.id == opened }
    // the app opened from the notification while it plays shows what is playing, not the list
    var started by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(podcasts != null, controller != null, at?.first?.id) {
        if (started || podcasts == null || controller == null) return@LaunchedEffect
        if (opened == null && controller.isPlaying) opened = at?.first?.id ?: return@LaunchedEffect
        started = true
    }
    // what is hidden or deleted does not go on playing
    val stop = { p: Podcast -> if (at?.first?.id == p.id) controller?.run { stop(); clearMediaItems() } }
    if (inManage) {
        BackHandler { inManage = false }
        ManageScreen(app, stop) { inManage = false }
    } else if (inSettings) {
        BackHandler { inSettings = false }
        SettingsScreen(app, { inManage = true }) { inSettings = false }
    } else if (inText && at != null && controller != null) {
        BackHandler { inText = false }
        PlayerScreen(app, controller, state, at.first, at.second) { inText = false }
    } else if (podcast != null) {
        // leaving for the list ends the listening; leaving the app or a dark screen does not
        val home = { controller?.pause(); opened = null }
        BackHandler(onBack = home)
        PodcastScreen(playing, podcast, home, stop, { inText = true }) { id, text ->
            playing.play(id)
            if (text || view.openText) inText = true
        }
    } else {
        LibraryScreen(playing, podcasts, view, stop, { inManage = true }, { inSettings = true }) { id ->
            opened = id
            // opening a podcast goes on where the listener stopped in it
            if (at?.first?.id == id) playing.play(state.episodeId)
            else podcasts?.firstOrNull { it.id == id }?.let(app.store::toResume)?.let { playing.play(it.id) }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LibraryScreen(playing: Playing, podcasts: List<Podcast>?, view: ViewSettings, onLeave: (Podcast) -> Unit, onManage: () -> Unit, onSettings: () -> Unit, onOpen: (String) -> Unit) {
    val app = playing.app
    val managed by app.managed.collectAsState()
    var removing by rememberSaveable { mutableStateOf<String?>(null) }
    val adding by app.adding.collectAsState()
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
            val before = podcasts?.firstNotNullOfOrNull { p -> p.episodes.firstOrNull { it.id == last } }
            val shown = playing.episode ?: before
            // the list does not play by itself; only headphones or a car can start it here
            if (shown != null && playing.controller != null) BottomBar {
                Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                    Text(
                        if (playing.state.playing) shown.title else stringResource(R.string.continue_listening, shown.title),
                        Modifier.weight(1f).clickable { onOpen(shown.id.substringBefore('/')) }.padding(vertical = 12.dp), maxLines = 2, overflow = TextOverflow.Ellipsis,
                    )
                    if (playing.state.playing) PlayButton(playing.controller, playing.state)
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
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                val waiting = managed.count { it.place == Place.AVAILABLE }
                // something to decide about comes first, otherwise the overview waits at the end
                if (waiting > 0 && !adding) item("new") { Button(onManage) { Text(pluralStringResource(R.plurals.waiting, waiting, waiting)) } }
                items(podcasts.orEmpty(), { it.id }) { p -> PodcastCard(p, view, p.id == playing.podcast?.id, { removing = p.id }) { onOpen(p.id) } }
                if (managed.isNotEmpty()) item("manage") {
                    val away = managed.count { it.place != Place.PHONE && it.place != Place.AVAILABLE }
                    TextButton(onManage) { Text(stringResource(R.string.manage) + if (away > 0) " · " + stringResource(R.string.not_shown, away) else "") }
                }
            }
        }
    }
    managed.firstOrNull { it.podcast != null && it.podcast.id == removing }?.let { RemoveDialog(app, it, canHide = true, onLeave) { removing = null } }
    Messages(app)
}

@Composable
private fun PodcastCard(podcast: Podcast, view: ViewSettings, playing: Boolean, onRemove: () -> Unit, onOpen: () -> Unit) {
    OutlinedCard(onOpen, Modifier.fillMaxWidth(), border = if (playing) BorderStroke(2.dp, MaterialTheme.colorScheme.primary) else CardDefaults.outlinedCardBorder()) {
        Row(Modifier.padding(12.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            if (view.show != ListShow.NONE) Tile(podcast, view.show, if (view.show == ListShow.PICTURE) 88.dp else 56.dp)
            Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
                Text(podcast.title, style = MaterialTheme.typography.titleLarge, maxLines = 3, overflow = TextOverflow.Ellipsis)
                if (view.descriptions && podcast.description.isNotEmpty()) Text(
                    podcast.description, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3, overflow = TextOverflow.Ellipsis,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(info(podcast), Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TextButton(onRemove) { Text(stringResource(R.string.remove)) }
                }
            }
        }
    }
}

/** "12 episodes · 95 min" */
@Composable
internal fun info(podcast: Podcast): String {
    val minutes = (podcast.episodes.sumOf { it.durationMs } + 30_000) / 60_000
    return stringResource(R.string.podcast_info, pluralStringResource(R.plurals.episodes, podcast.episodes.size, podcast.episodes.size), minutes)
}

@Composable
private fun BottomBar(content: @Composable () -> Unit) = Surface(tonalElevation = 3.dp) {
    Column(Modifier.navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp)) { content() }
}

/** One podcast: only the names of its episodes. A tap plays; a double tap also opens the text. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PodcastScreen(playing: Playing, podcast: Podcast, onBack: () -> Unit, onLeave: (Podcast) -> Unit, onText: () -> Unit, onPlay: (id: String, text: Boolean) -> Unit) {
    val app = playing.app
    val state = playing.state
    val controller = playing.controller
    var deleting by rememberSaveable { mutableStateOf(false) }
    var look by rememberSaveable { mutableStateOf(false) }
    var options by rememberSaveable { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar({}, navigationIcon = { FilledTonalButton(onBack, Modifier.padding(start = 12.dp)) { Text(stringResource(R.string.to_podcasts)) } }, actions = {
                if (controller != null) TextButton({ options = true }) { Text("${state.speed}× · ${stringResource(R.string.options)}") }
            })
        },
        bottomBar = {
            if (playing.episode != null && controller != null) BottomBar {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(playing.episode.title, Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis)
                    TextButton(onText) { Text(stringResource(R.string.text)) }
                }
                state.error?.let { Text(stringResource(R.string.error_play, it), color = MaterialTheme.colorScheme.error) }
                PlayerControls(controller, state, titles = playing.podcast?.skipTitles(state.episodeId))
            }
        },
    ) { inner ->
        val list = rememberLazyListState()
        val row = podcast.episodes.indexOfFirst { it.id == state.episodeId } + 1 // row 0 is about the podcast
        // the playing episode stays on the screen: at the start, after a change, and a while after the listener scrolled away
        LaunchedEffect(row) {
            if (row == 0) return@LaunchedEffect
            withFrameNanos {}
            while (true) {
                list.bringIn(row)
                val scrolling = snapshotFlow { list.isScrollInProgress }
                scrolling.first { it }
                do { scrolling.first { !it } } while (withTimeoutOrNull(RETURN_MS) { scrolling.first { it } } != null)
            }
        }
        LazyColumn(Modifier.padding(inner).fillMaxSize(), list) {
            item("about") {
                Column(Modifier.padding(horizontal = 16.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        Tile(podcast, ListShow.PICTURE, 104.dp)
                        Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
                            Text(podcast.title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
                            Text(info(podcast), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    if (podcast.description.isNotEmpty()) Text(podcast.description, Modifier.padding(top = 12.dp), style = MaterialTheme.typography.bodyMedium)
                    Row {
                        TextButton({ look = true }) { Text(stringResource(R.string.look)) }
                        TextButton({ deleting = true }) { Text(stringResource(R.string.remove)) }
                    }
                    HorizontalDivider()
                }
            }
            items(podcast.episodes, { it.id }) { e ->
                val current = e.id == state.episodeId
                val position = if (current) state.positionMs else app.store.positionNow(e.id)
                val nowPlaying = stringResource(R.string.now_playing)
                Column(
                    Modifier.fillMaxWidth().background(if (current) MaterialTheme.colorScheme.primary else Color.Transparent)
                        .semantics { if (current) stateDescription = nowPlaying }.combinedClickable(
                        enabled = controller != null, onClickLabel = stringResource(R.string.play_episode),
                        onLongClickLabel = stringResource(R.string.open_text), onLongClick = { onPlay(e.id, true) },
                        onDoubleClick = { onPlay(e.id, true) },
                    ) { onPlay(e.id, false) }.padding(horizontal = 16.dp, vertical = 14.dp),
                    Arrangement.spacedBy(6.dp),
                ) {
                    val color = if (current) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface
                    Text(if (current) "▶ ${e.title}" else e.title, style = MaterialTheme.typography.titleMedium, fontWeight = if (current) FontWeight.Bold else FontWeight.Normal, color = color)
                    if (e.optional) Text(stringResource(R.string.optional), style = MaterialTheme.typography.bodySmall, color = color)
                    if (position >= 1000 && e.durationMs > 0) LinearProgressIndicator(
                        { (position.toFloat() / e.durationMs).coerceIn(0f, 1f) }, Modifier.fillMaxWidth(), drawStopIndicator = {},
                        color = if (current) color else MaterialTheme.colorScheme.primary, trackColor = if (current) color.copy(alpha = 0.3f) else MaterialTheme.colorScheme.secondaryContainer,
                    )
                }
                HorizontalDivider(Modifier.padding(horizontal = 16.dp))
            }
        }
    }
    Messages(app)
    if (options && controller != null) Options(app, controller, state) { options = false }
    if (look) LookDialog(app, podcast) { look = false }
    val managed by app.managed.collectAsState()
    if (deleting) managed.firstOrNull { it.podcast?.id == podcast.id }?.let { RemoveDialog(app, it, canHide = true, onLeave) { deleting = false } }
}

/** Scrolls only when the row is not whole on the screen; a finger on the list has precedence. */
private suspend fun LazyListState.bringIn(row: Int) {
    val item = layoutInfo.visibleItemsInfo.firstOrNull { it.index == row }
    if (item != null && item.offset >= layoutInfo.viewportStartOffset && item.offset + item.size <= layoutInfo.viewportEndOffset) return
    try { animateScrollToItem(row, -(layoutInfo.viewportSize.height / 3)) } catch (_: CancellationException) { currentCoroutineContext().ensureActive() }
}

/** How long after scrolling the list goes back to the playing episode. */
private const val RETURN_MS = 4_000L

/** Another icon or picture for this phone. */
@Composable
private fun LookDialog(app: App, podcast: Podcast, onClose: () -> Unit) {
    var icon by rememberSaveable { mutableStateOf(podcast.icon) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) app.setPicture(podcast, uri) }
    AlertDialog(
        onClose,
        { TextButton({ if (icon.trim() != podcast.icon) app.setIcon(podcast, icon); onClose() }) { Text(stringResource(R.string.done)) } },
        dismissButton = if (podcast.ownLook) ({ TextButton({ app.resetLook(podcast); onClose() }) { Text(stringResource(R.string.look_reset)) } }) else null,
        title = { Text(stringResource(R.string.look)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(12.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Tile(podcast, ListShow.PICTURE, 88.dp)
                    Tile(podcast.copy(icon = icon.trim()), ListShow.ICON, 88.dp)
                }
                OutlinedButton({ picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }) { Text(stringResource(R.string.look_picture)) }
                OutlinedTextField(icon, { icon = it.take(16) }, label = { Text(stringResource(R.string.look_icon)) }, singleLine = true)
            }
        },
    )
}

private fun Podcast.skipTitles(id: String): SkipTitles? {
    val i = episodes.indexOfFirst { it.id == id }
    return if (i < 0) null else SkipTitles(episodes.getOrNull(i - 1)?.title, episodes[i].title, episodes.getOrNull(i + 1)?.title)
}

/** Speed and what comes after an episode. */
@Composable
private fun Options(app: App, controller: Player, state: PlaybackState, onClose: () -> Unit) {
    var mode by remember { mutableStateOf(AfterEnd.parse(app.store.settingNow(PlayerSettings.AFTER_END))) }
    AlertDialog(
        onClose, { TextButton(onClose) { Text(stringResource(R.string.done)) } },
        title = { Text(stringResource(R.string.settings)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), Arrangement.spacedBy(16.dp)) {
                SpeedChoice(state.speed, { controller.setPlaybackSpeed(it); app.store.saveSetting(PlayerSettings.SPEED, it.toString()) })
                AfterEndChoice(mode, { mode = it; app.store.saveSetting(PlayerSettings.AFTER_END, it.value) })
            }
        },
    )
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
                PlayerControls(controller, state, Modifier.navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp), podcast.skipTitles(episode.id))
            }
        },
    ) { inner ->
        Column(Modifier.padding(inner).fillMaxSize()) {
            Text(episode.title, Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            state.error?.let { Text(stringResource(R.string.error_play, it), Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error) }
            Transcript(manifest, state.positionMs, { controller.seekTo(it); controller.play() }, Modifier.weight(1f).fillMaxWidth())
        }
    }
    if (settings) Options(app, controller, state) { settings = false }
}
