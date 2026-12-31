package io.github.drzdez.podcastz.android

import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

private val PLACES = mapOf(
    Place.AVAILABLE to R.string.place_available, Place.PHONE to R.string.place_phone, Place.HIDDEN to R.string.place_hidden,
    Place.DELETED to R.string.place_deleted, Place.REFUSED to R.string.place_refused,
)

/** Everything on the phone and in the shared folder: what is where, and the ways between the places. [onLeave] stops a podcast that goes away. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ManageScreen(app: App, onLeave: (Podcast) -> Unit, onBack: () -> Unit) {
    val managed by app.managed.collectAsState()
    val folder by app.folder.collectAsState()
    val adding by app.adding.collectAsState()
    var removing by rememberSaveable { mutableStateOf<String?>(null) }
    Scaffold(topBar = {
        TopAppBar({ Text(stringResource(R.string.manage)) }, navigationIcon = { TextButton(onBack) { Text(stringResource(R.string.back)) } })
    }) { inner ->
        LazyColumn(Modifier.padding(inner).fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (folder.link.isNotEmpty()) item("folder") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    DownloadChoice(app, folder)
                    OutlinedButton(app::checkNow, enabled = !adding) { Text(stringResource(R.string.check_now)) }
                    if (adding) LinearProgressIndicator(Modifier.fillMaxWidth())
                }
            }
            for ((place, rows) in managed.groupBy { it.place }) {
                item(place) { Text(stringResource(PLACES.getValue(place)), Modifier.padding(top = 8.dp).semantics { heading() }, style = MaterialTheme.typography.titleMedium) }
                items(rows, { it.podcast?.id ?: "file:${it.file?.name}" }) { m ->
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(m.title, style = MaterialTheme.typography.bodyLarge)
                        val size = Formatter.formatShortFileSize(LocalContext.current, m.podcast?.bytes ?: m.file?.size ?: 0)
                        Text(
                            if (m.podcast != null) "${info(m.podcast)} · $size" + if (m.file == null) " · ${stringResource(R.string.by_hand)}" else "" else size,
                            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            when (place) {
                                Place.PHONE -> m.podcast?.let { p ->
                                    OutlinedButton({ onLeave(p); app.hide(p, true) }) { Text(stringResource(R.string.hide)) }
                                    TextButton({ removing = p.id }) { Text(stringResource(R.string.delete)) }
                                }
                                Place.HIDDEN -> m.podcast?.let { p ->
                                    Button({ app.hide(p, false) }) { Text(stringResource(R.string.show)) }
                                    TextButton({ removing = p.id }) { Text(stringResource(R.string.delete)) }
                                }
                                Place.AVAILABLE -> m.file?.let { f ->
                                    Button({ app.download(f) }, enabled = !adding) { Text(stringResource(R.string.download)) }
                                    TextButton({ app.refuse(f) }, enabled = !adding) { Text(stringResource(R.string.refuse)) }
                                }
                                Place.DELETED, Place.REFUSED -> m.file?.let { f ->
                                    OutlinedButton({ app.download(f) }, enabled = !adding) { Text(stringResource(R.string.download)) }
                                }
                            }
                        }
                        HorizontalDivider()
                    }
                }
            }
        }
    }
    managed.firstOrNull { it.podcast != null && it.podcast.id == removing }?.let { RemoveDialog(app, it, canHide = false, onLeave) { removing = null } }
    Messages(app)
}

/** Download everything in the folder, or only what the listener chooses. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DownloadChoice(app: App, folder: FolderSettings) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Text(stringResource(R.string.download_which), style = MaterialTheme.typography.titleSmall)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((all, label) in listOf(true to R.string.download_all, false to R.string.download_chosen))
            FilterChip(folder.all == all, { app.setFolder(folder.copy(all = all)) }, { Text(stringResource(label)) })
    }
    Text(stringResource(if (folder.all) R.string.download_all_hint else R.string.download_chosen_hint), style = MaterialTheme.typography.bodySmall)
}

/** Hide (stays on the phone) or delete (frees the space). */
@Composable
fun RemoveDialog(app: App, managed: Managed, canHide: Boolean, onLeave: (Podcast) -> Unit, onClose: () -> Unit) {
    val podcast = managed.podcast ?: return
    val size = Formatter.formatShortFileSize(LocalContext.current, podcast.bytes)
    AlertDialog(
        onClose,
        { TextButton({ onLeave(podcast); app.delete(podcast); onClose() }) { Text(stringResource(R.string.delete_from_phone)) } },
        dismissButton = { TextButton(onClose) { Text(stringResource(R.string.cancel)) } },
        title = { Text(podcast.title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (canHide) {
                    Text(stringResource(R.string.hide_text))
                    OutlinedButton({ onLeave(podcast); app.hide(podcast, true); onClose() }) { Text(stringResource(R.string.hide)) }
                    HorizontalDivider()
                }
                Text(stringResource(if (managed.file != null) R.string.delete_text else R.string.delete_text_by_hand, size))
            }
        },
    )
}
