package io.github.drzdez.podcastz.android

import android.text.format.DateUtils
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp

/** How the list looks; the shared OneDrive folder: its link, how often it is checked, and a check at once. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(app: App, onManage: () -> Unit, onBack: () -> Unit) {
    val folder by app.folder.collectAsState()
    val adding by app.adding.collectAsState()
    var text by rememberSaveable { mutableStateOf(folder.link) }
    val link = if (text.isBlank()) "" else OneDriveFolder.link(text)
    Scaffold(topBar = {
        TopAppBar({ Text(stringResource(R.string.app_settings)) }, navigationIcon = { TextButton(onBack) { Text(stringResource(R.string.back)) } })
    }) { inner ->
        Column(
            Modifier.padding(inner).fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
            Arrangement.spacedBy(16.dp),
        ) {
            val view by app.view.collectAsState()
            Text(stringResource(R.string.view_title), style = MaterialTheme.typography.titleLarge)
            Text(stringResource(R.string.view_show), style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((show, label) in listOf(ListShow.PICTURE to R.string.view_picture, ListShow.ICON to R.string.view_icon, ListShow.NONE to R.string.view_none))
                    FilterChip(view.show == show, { app.setView(view.copy(show = show)) }, { Text(stringResource(label)) })
            }
            SwitchRow(R.string.view_descriptions, view.descriptions) { app.setView(view.copy(descriptions = it)) }
            SwitchRow(R.string.view_open_text, view.openText) { app.setView(view.copy(openText = it)) }
            Text(stringResource(R.string.view_open_text_hint), style = MaterialTheme.typography.bodySmall)
            OutlinedButton(onManage) { Text(stringResource(R.string.manage)) }
            HorizontalDivider()
            Text(stringResource(R.string.folder_title), style = MaterialTheme.typography.titleLarge)
            Text(stringResource(R.string.folder_text))
            OutlinedTextField(
                text, { text = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.link_label)) }, singleLine = true, isError = link == null,
                supportingText = if (link == null) ({ Text(stringResource(R.string.link_bad)) }) else null,
            )
            if (link != folder.link) Button({ link?.let { text = it; app.setFolder(folder.copy(link = it)) } }, enabled = link != null && !adding) {
                Text(stringResource(R.string.save_link))
            }
            if (folder.link.isNotEmpty()) {
                DownloadChoice(app, folder)
                Text(stringResource(R.string.check_every), style = MaterialTheme.typography.titleSmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (minutes in FolderSettings.INTERVALS) FilterChip(folder.minutes == minutes, { app.setFolder(folder.copy(minutes = minutes)) }, {
                        Text(when {
                            minutes == 0 -> stringResource(R.string.check_by_hand)
                            minutes < 60 -> stringResource(R.string.minutes, minutes)
                            else -> stringResource(R.string.hours, minutes / 60)
                        })
                    })
                }
                SwitchRow(R.string.mobile_data, folder.mobileData) { app.setFolder(folder.copy(mobileData = it)) }
                Button(app::checkNow, enabled = !adding) { Text(stringResource(R.string.check_now)) }
                if (adding) LinearProgressIndicator(Modifier.fillMaxWidth())
                val checked = remember(adding, folder) { app.store.settingNow(App.FOLDER_CHECKED)?.toLongOrNull() }
                if (checked != null) Text(
                    stringResource(R.string.checked, DateUtils.formatDateTime(app, checked, DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_SHOW_TIME)),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
    Messages(app)
}

@Composable
private fun SwitchRow(@StringRes label: Int, on: Boolean, onChange: (Boolean) -> Unit) = Row(
    Modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = onChange), Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
) {
    Text(stringResource(label), Modifier.weight(1f))
    Switch(on, null)
}

/** What the last import or check brought. */
@Composable
fun Messages(app: App) {
    val message by app.message.collectAsState()
    message?.let { text ->
        AlertDialog({ app.message.value = null }, { TextButton({ app.message.value = null }) { Text(stringResource(R.string.done)) } }, text = { Text(text) })
    }
}
