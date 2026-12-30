package io.github.drzdez.podcastz.player.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.DragInteraction
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.drzdez.podcastz.player.EpisodeManifest

private sealed interface Row {
    data class Chapter(val index: Int) : Row
    data class Line(val index: Int) : Row
}

/** After the listener scrolls, the text stays there this long before it follows the voice again. */
private const val LOOK_AROUND_MS = 8_000L

/** Chapters and replicas with the spoken one highlighted and kept in view; a tap plays from there. */
@Composable
fun Transcript(manifest: EpisodeManifest?, positionMs: Long, onSeek: (Long) -> Unit, modifier: Modifier = Modifier) {
    if (manifest == null || manifest.lines.isEmpty()) {
        Box(modifier) { Text(stringResource(R.string.podcastz_no_text), Modifier.padding(16.dp)) }
        return
    }
    val rows = remember(manifest) {
        val chapters = manifest.chapters.withIndex().groupBy { it.value.firstLine }
        manifest.lines.flatMapIndexed { i, line -> chapters[line.index].orEmpty().map { Row.Chapter(it.index) } + Row.Line(i) }
    }
    val current = manifest.lineAt(positionMs)
    val list = rememberLazyListState()
    var touchedAt by remember(manifest) { mutableLongStateOf(-LOOK_AROUND_MS) }
    LaunchedEffect(list) { list.interactionSource.interactions.collect { if (it is DragInteraction) touchedAt = System.nanoTime() / 1_000_000 } }
    LaunchedEffect(manifest, current) {
        val row = rows.indexOf(Row.Line(current))
        if (row < 0 || System.nanoTime() / 1_000_000 - touchedAt < LOOK_AROUND_MS) return@LaunchedEffect
        val third = list.layoutInfo.viewportSize.height / 3
        // a long way (the start, a jump) is not animated
        if (list.layoutInfo.visibleItemsInfo.any { it.index == row }) list.animateScrollToItem(row, -third) else list.scrollToItem(row, -third)
    }
    LazyColumn(modifier, list, PaddingValues(vertical = 8.dp)) {
        items(rows.size) { i ->
            when (val row = rows[i]) {
                is Row.Chapter -> {
                    val chapter = manifest.chapters[row.index]
                    Text(
                        chapter.title, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.fillMaxWidth().clickable { onSeek((chapter.start * 1000).toLong()) }
                            .semantics { heading() }.padding(start = 16.dp, end = 16.dp, top = 18.dp, bottom = 6.dp),
                    )
                }
                is Row.Line -> {
                    val line = manifest.lines[row.index]
                    val now = row.index == current
                    Column(
                        Modifier.fillMaxWidth()
                            .background(if (now) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent)
                            .clickable { touchedAt = -LOOK_AROUND_MS; onSeek(line.startMs) }
                            .semantics { selected = now }.padding(horizontal = 16.dp, vertical = 6.dp),
                    ) {
                        Text(line.speaker, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(line.text, style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
        }
    }
}
