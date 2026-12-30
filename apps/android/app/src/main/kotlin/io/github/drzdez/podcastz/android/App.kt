package io.github.drzdez.podcastz.android

import android.app.Application
import android.content.Context
import android.content.SharedPreferences
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.OpenableColumns
import android.system.ErrnoException
import android.system.OsConstants
import androidx.core.content.edit
import io.github.drzdez.podcastz.player.Episode
import io.github.drzdez.podcastz.player.EpisodeSource
import io.github.drzdez.podcastz.player.Folder
import io.github.drzdez.podcastz.player.PlayerSettings
import io.github.drzdez.podcastz.player.PlayerStore
import io.github.drzdez.podcastz.player.service.PlayerConfig
import io.github.drzdez.podcastz.player.service.PlayerHost
import io.github.drzdez.podcastz.player.service.PodcastPlaybackService
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.io.IOException
import java.io.InputStream

class PlaybackService : PodcastPlaybackService()

class App : Application(), PlayerHost {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val changes = Mutex()
    val library by lazy { Library(File(filesDir, "podcasts")) }
    val store by lazy { PrefsStore(getSharedPreferences("player", Context.MODE_PRIVATE)) }

    /** Null until read from the disk. */
    private val _podcasts = MutableStateFlow<List<Podcast>?>(null)
    val podcasts: StateFlow<List<Podcast>?> = _podcasts

    private val _adding = MutableStateFlow(false)
    val adding: StateFlow<Boolean> = _adding

    /** The result of the last import, one line per file. */
    val message = MutableStateFlow<String?>(null)

    override fun onCreate() {
        super.onCreate()
        _folder.value = FolderSettings(
            store.settingNow(FOLDER_LINK).orEmpty(), store.settingNow(FOLDER_MINUTES)?.toIntOrNull() ?: FolderSettings().minutes, store.settingNow(FOLDER_MOBILE) == "1",
        )
        _view.value = ViewSettings(
            ListShow.entries.find { it.name == store.settingNow(VIEW_SHOW) } ?: ViewSettings().show,
            store.settingNow(VIEW_DESCRIPTIONS) != "0", store.settingNow(VIEW_OPEN_TEXT) == "1",
        )
        FolderWorker.schedule(this, _folder.value, changed = false)
        scope.launch { changes.withLock { reload() } }
    }

    private suspend fun reload() { _podcasts.value = kotlinx.coroutines.withContext(Dispatchers.IO) { library.podcasts() } }

    /** Runs in the app, so it goes on when the screen is turned or left. */
    fun import(uris: List<Uri>) {
        if (uris.isEmpty()) return
        scope.launch {
            changes.withLock {
                _adding.value = true
                val results = uris.map { uri -> kotlinx.coroutines.withContext(Dispatchers.IO) { add(uri) } }
                reload()
                _adding.value = false
                message.value = results.joinToString("\n")
            }
        }
    }

    private val _view = MutableStateFlow(ViewSettings())
    val view: StateFlow<ViewSettings> = _view

    fun setView(new: ViewSettings) {
        _view.value = new
        store.saveSetting(VIEW_SHOW, new.show.name)
        store.saveSetting(VIEW_DESCRIPTIONS, if (new.descriptions) "1" else "0")
        store.saveSetting(VIEW_OPEN_TEXT, if (new.openText) "1" else "0")
    }

    private fun changeLook(change: () -> Unit) {
        scope.launch {
            changes.withLock {
                try { kotlinx.coroutines.withContext(Dispatchers.IO) { change() } }
                catch (e: CancellationException) { throw e }
                catch (_: Exception) { message.value = getString(R.string.error_picture) } // a provider or a decoder may throw anything
                reload()
            }
        }
    }

    fun setIcon(podcast: Podcast, icon: String) = changeLook { library.setLook(podcast.id, icon = icon) }
    fun setPicture(podcast: Podcast, uri: Uri) = changeLook { library.setLook(podcast.id, cover = squarePicture(this, uri)) }
    fun resetLook(podcast: Podcast) = changeLook { library.resetLook(podcast.id) }

    fun delete(podcast: Podcast) {
        scope.launch {
            changes.withLock {
                kotlinx.coroutines.withContext(Dispatchers.IO) { library.delete(podcast.id) }
                store.forget(podcast.episodes.map { it.id })
                reload()
            }
        }
    }

    private fun add(uri: Uri): String {
        val name = runCatching {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: uri.lastPathSegment.orEmpty()
        val (text, id) = add(name) { contentResolver.openInputStream(uri) ?: throw IOException(name) }
        // added by hand: it no longer depends on the shared folder
        if (id != null) store.folderFiles().filterValues { it == if (id == Library.OTHERS) "$id/$name" else id }.keys.forEach { store.forgetFolderFile(it) }
        return text
    }

    /** What to tell the listener, and the id of the podcast (null when it was not added). */
    private fun add(name: String, open: () -> InputStream): Pair<String, String?> {
        val failure = try {
            open().buffered().use {
                it.mark(4)
                val zip = it.read() == 'P'.code && it.read() == 'K'.code
                it.reset()
                if (zip) return library.importPackage(it).let { p -> getString(R.string.imported, p.title) to p.id }
                library.importAudio(it, name, getString(R.string.other_recordings), ::duration)
                return getString(R.string.imported, name) to Library.OTHERS
            }
        } catch (e: ImportError) {
            when (e.kind) {
                ImportError.Kind.NOT_A_PACKAGE -> getString(R.string.error_package, "$name (${e.detail})")
                ImportError.Kind.DAMAGED -> getString(R.string.error_damaged, "$name (${e.detail})")
            }
        } catch (e: Exception) { // IOException, SecurityException and whatever a document provider throws
            if ((e.cause as? ErrnoException)?.errno == OsConstants.ENOSPC) getString(R.string.error_space) else getString(R.string.error_read, name)
        }
        return failure to null
    }

    /** The shared folder the podcasts are taken from and how it is checked. */
    private val _folder = MutableStateFlow(FolderSettings())
    val folder: StateFlow<FolderSettings> = _folder

    fun setFolder(new: FolderSettings) {
        val old = _folder.value
        _folder.value = new
        store.saveSetting(FOLDER_LINK, new.link)
        store.saveSetting(FOLDER_MINUTES, new.minutes.toString())
        store.saveSetting(FOLDER_MOBILE, if (new.mobileData) "1" else "0")
        FolderWorker.schedule(this, new, changed = true)
        if (new.link.isNotEmpty() && new.link != old.link) checkNow()
    }

    fun checkNow() { scope.launch { check(asked = true) } }

    /**
     * Downloads what is new or changed in the shared folder and takes away what is no longer in it; podcasts added by
     * hand stay. Not [asked] = the regular check: silent about problems,
     * a podcast deleted from the phone does not come back and the one being played is left for the next time.
     */
    suspend fun check(asked: Boolean) {
        val link = _folder.value.link
        if (link.isEmpty()) return
        changes.withLock {
            _adding.value = true
            try {
                val results = kotlinx.coroutines.withContext(Dispatchers.IO) { download(link, asked) }
                reload()
                if (asked || results.isNotEmpty()) message.value = results.ifEmpty { listOf(getString(R.string.nothing_new)) }.joinToString("\n")
            } finally { _adding.value = false }
        }
    }

    private fun download(link: String, asked: Boolean): List<String> {
        val folder = OneDriveFolder()
        val files = try { folder.list(link).filter { PLAYABLE.containsMatchIn(it.name) } } catch (e: Exception) {
            if (e is CancellationException) throw e
            return if (!asked) emptyList() else listOf(getString(if (e is HttpError) R.string.error_link else R.string.error_network))
        }
        store.saveSetting(FOLDER_CHECKED, System.currentTimeMillis().toString())
        val have = library.podcasts().flatMapTo(hashSetOf()) { p -> p.episodes.map { it.id } + p.id }
        val news = files.mapNotNull { file ->
            // "version|id of what it became"
            val key = "$FOLDER_FILE${file.name}"
            val (version, id) = store.settingNow(key).orEmpty().let { it.substringBeforeLast('|') to it.substringAfterLast('|') }
            if (version == file.version && (!asked || id in have)) return@mapNotNull null
            if (!asked && store.isPlaying(id)) return@mapNotNull null
            val (text, added) = add(file.name) { folder.open(file) }
            if (added != null) store.saveSetting(key, "${file.version}|${if (added == Library.OTHERS) "$added/${file.name}" else added}")
            // a problem is told only to who asked; the next check tries again
            text.takeIf { asked || added != null }
        }
        return news + Library.gone(store.folderFiles(), files.mapTo(hashSetOf()) { it.name }).mapNotNull { (name, id) ->
            if (id != null && store.isPlaying(id)) return@mapNotNull null // next time
            // the positions stay, for the case that it comes back
            val title = id?.let(library::takeAway)
            store.forgetFolderFile(name)
            title?.let { getString(R.string.taken_away, it) }
        }
    }

    /** 0 when Android cannot play the file. */
    private fun duration(file: File): Long = MediaMetadataRetriever().run {
        try {
            setDataSource(file.path)
            if (extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == null) 0 else extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0
        } catch (_: RuntimeException) { 0 } finally { release() }
    }

    companion object {
        private const val VIEW_SHOW = "view_show"
        private const val VIEW_DESCRIPTIONS = "view_descriptions"
        private const val VIEW_OPEN_TEXT = "view_open_text"
        private const val FOLDER_LINK = "folder_link"
        private const val FOLDER_MINUTES = "folder_minutes"
        private const val FOLDER_MOBILE = "folder_mobile_data"
        const val FOLDER_FILE = "folder:"
        /** When the folder was last read, epoch milliseconds. */
        const val FOLDER_CHECKED = "folder_checked"
        private val PLAYABLE = Regex("\\.(zip|mp3|m4a|aac|ogg|opus|flac|wav)$", RegexOption.IGNORE_CASE)
    }

    override val playerStore: PlayerStore get() = store
    override val playerConfig by lazy { PlayerConfig(MainActivity::class.java, getString(R.string.app_name)) }
    override val episodeSource = object : EpisodeSource {
        private suspend fun all() = podcasts.filterNotNull().first()

        override suspend fun episodes() = all().flatMap { p ->
            p.episodes.map { Episode(it.id, it.title, Uri.fromFile(it.audio).toString(), "", it.durationMs, store.positionNow(it.id), p.id, p.title, it.optional) }
        }

        override suspend fun folders() = all().map { p -> Folder("podcast:${p.id}", p.title, p.episodes.map { it.id }) }
    }
}

/** Positions and settings. SharedPreferences keep the order of the writes and finish them when the service ends. */
class PrefsStore(private val prefs: SharedPreferences) : PlayerStore {
    fun positionNow(episodeId: String): Long = prefs.getLong("position:$episodeId", 0)
    fun settingNow(key: String): String? = prefs.getString("setting:$key", null)
    /** Files taken from the shared folder: name to the id of what it became. */
    fun folderFiles(): Map<String, String> = prefs.all.filterKeys { it.startsWith("setting:${App.FOLDER_FILE}") }.entries.associate { (key, value) ->
        key.removePrefix("setting:${App.FOLDER_FILE}") to value.toString().substringAfterLast('|')
    }
    fun forgetFolderFile(name: String) = prefs.edit { remove("setting:${App.FOLDER_FILE}$name") }

    fun forget(episodeIds: List<String>) = prefs.edit { episodeIds.forEach { remove("position:$it") } }

    override suspend fun position(episodeId: String) = positionNow(episodeId)
    override suspend fun setting(key: String) = settingNow(key)
    override fun savePosition(episodeId: String, positionMs: Long) {
        saved = episodeId to System.nanoTime()
        prefs.edit { putLong("position:$episodeId", positionMs) }
    }

    @Volatile private var saved = "" to 0L

    /** The position of a playing episode is saved every 5 s. [id] is a podcast or an episode. */
    fun isPlaying(id: String) = System.nanoTime() - saved.second < 12_000_000_000 && (saved.first == id || saved.first.startsWith("$id/"))
    override fun saveSetting(key: String, value: String) = prefs.edit {
        putString("setting:$key", value)
        // each podcast goes on with its own last episode
        if (key == PlayerSettings.LAST_EPISODE) putString("last:${value.substringBefore('/')}", value)
    }

    /** The episode to go on with: the last played one of the podcast, otherwise its first. */
    fun toResume(podcast: Podcast): Podcast.Item? {
        val last = listOf(prefs.getString("last:${podcast.id}", null), settingNow(PlayerSettings.LAST_EPISODE))
        return last.firstNotNullOfOrNull { id -> podcast.episodes.firstOrNull { it.id == id } } ?: podcast.episodes.firstOrNull()
    }
}
