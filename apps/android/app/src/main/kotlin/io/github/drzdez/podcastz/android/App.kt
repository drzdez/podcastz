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

    /** The podcasts to listen to, without the hidden ones. Null until read from the disk. */
    private val _podcasts = MutableStateFlow<List<Podcast>?>(null)
    val podcasts: StateFlow<List<Podcast>?> = _podcasts

    /** Everything on the phone and in the shared folder (as the last check saw it), with its place. */
    private val _managed = MutableStateFlow<List<Managed>>(emptyList())
    val managed: StateFlow<List<Managed>> = _managed

    private val _adding = MutableStateFlow(false)
    val adding: StateFlow<Boolean> = _adding

    /** The result of the last import, one line per file. */
    val message = MutableStateFlow<String?>(null)

    override fun onCreate() {
        super.onCreate()
        _folder.value = FolderSettings(
            store.settingNow(FOLDER_LINK).orEmpty(), store.settingNow(FOLDER_MINUTES)?.toIntOrNull() ?: FolderSettings().minutes, store.settingNow(FOLDER_MOBILE) == "1", store.settingNow(FOLDER_ALL) != "0",
        )
        _view.value = ViewSettings(
            ListShow.entries.find { it.name == store.settingNow(VIEW_SHOW) } ?: ViewSettings().show,
            store.settingNow(VIEW_DESCRIPTIONS) != "0", store.settingNow(VIEW_OPEN_TEXT) == "1",
        )
        FolderWorker.schedule(this, _folder.value, changed = false)
        scope.launch { changes.withLock { kotlinx.coroutines.withContext(Dispatchers.IO) { rememberDeleted() }; reload() } }
    }

    private suspend fun reload() {
        val stored = kotlinx.coroutines.withContext(Dispatchers.IO) { library.podcasts() }
        val hidden = store.hidden()
        _podcasts.value = stored.filter { it.id !in hidden }
        _managed.value = Manage.overview(stored, hidden, store.listing(), store.folderFiles())
    }

    /** Up to 0.2.2 a podcast deleted from the phone was known only by its absence. */
    private fun rememberDeleted() {
        if (store.settingNow(WISHES) != null) return
        val have = library.podcasts().flatMapTo(hashSetOf()) { p -> p.episodes.map { it.id } + p.id }
        // settings restored on another phone come without the recordings
        if (have.isNotEmpty()) for ((name, k) in store.folderFiles()) if (k.id.isNotEmpty() && k.id !in have) store.setWish(name, false)
        store.saveSetting(WISHES, "1")
    }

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

    private fun change(what: () -> Unit) {
        scope.launch { changes.withLock { kotlinx.coroutines.withContext(Dispatchers.IO) { what() }; reload() } }
    }

    /** Stays on the phone and up to date, but out of the lists, the car and the search. */
    fun hide(podcast: Podcast, hidden: Boolean) = change { store.setHidden(podcast.id, hidden) }

    /**
     * Frees the space. A podcast of the shared folder does not come back by itself; its positions and look stay for the
     * case that the listener downloads it again.
     */
    fun delete(podcast: Podcast) = change {
        val files = store.folderFiles().filterValues { it.id == podcast.id || it.id.startsWith("${podcast.id}/") }.keys
        files.forEach { store.setWish(it, false) }
        _managed.value.firstOrNull { it.podcast?.id == podcast.id }?.file?.let { store.setWish(it.name, false) } // added by hand, but the folder has it too
        val inFolder = files.isNotEmpty()
        library.delete(podcast.id, keepLook = inFolder)
        store.setHidden(podcast.id, false)
        if (!inFolder) store.forget(podcast.episodes.map { it.id })
    }

    /** Download a podcast of the shared folder now. */
    fun download(file: Listed) {
        scope.launch {
            changes.withLock { store.setWish(file.name, true) }
            check(asked = true)
        }
    }

    fun refuse(file: Listed) = change { store.setWish(file.name, false) }

    private fun add(uri: Uri): String {
        val name = runCatching {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: uri.lastPathSegment.orEmpty()
        val (text, id) = add(name) { contentResolver.openInputStream(uri) ?: throw IOException(name) }
        // added by hand: it no longer depends on the shared folder
        if (id != null) {
            store.folderFiles().filterValues { it.id == if (id == Library.OTHERS) "$id/$name" else id }.keys.forEach { store.setWish(it, null); store.forgetFolderFile(it) }
            store.listing().filter { Manage.stem(it.name) == id }.forEach { store.setWish(it.name, null) }
            store.setHidden(id, false)
        }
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
        if (new.link != old.link) store.saveListing(emptyList())
        // from now on only the chosen ones: those here now are
        if (old.all && !new.all) _managed.value.forEach { m -> if (m.podcast != null) m.file?.let { store.setWish(it.name, true) } }
        store.saveSetting(FOLDER_ALL, if (new.all) "1" else "0")
        if (new.copy(all = old.all) != old) FolderWorker.schedule(this, new, changed = true)
        if (new.link.isNotEmpty() && (new.link != old.link || (new.all && !old.all))) checkNow()
    }

    fun checkNow() { scope.launch { check(asked = true) } }

    /**
     * Downloads what is new or changed in the shared folder and takes away what is no longer in it; podcasts added by
     * hand stay. Which ones: [Manage.shouldDownload]. Not [asked] = the
     * regular check: silent about problems, and the podcast being played is left for the next time.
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
        store.saveListing(files.map { Listed(it.name, it.size) })
        val remembered = store.folderFiles()
        val all = _folder.value.all
        val news = files.mapNotNull { file ->
            val known = remembered[file.name] ?: Remembered()
            if (!Manage.shouldDownload(file.version, known, known.id in have, all)) return@mapNotNull null
            if (!asked && store.isPlaying(known.id)) return@mapNotNull null
            val (text, added) = add(file.name) { folder.open(file) }
            if (added != null) store.saveFolderFile(file.name, file.version, if (added == Library.OTHERS) "$added/${file.name}" else added,
                library.podcasts().firstOrNull { it.id == added && added != Library.OTHERS }?.title.orEmpty())
            // a problem is told only to who asked; the next check tries again
            text.takeIf { asked || added != null }
        }
        return news + Library.gone(store.folderFiles().filterValues { it.id.isNotEmpty() }.mapValues { it.value.id }, files.mapTo(hashSetOf()) { it.name }).mapNotNull { (name, id) ->
            if (id != null && store.isPlaying(id)) return@mapNotNull null // next time
            // the positions stay, for the case that it comes back
            val title = id?.let(library::takeAway)
            store.forgetFolderFile(name)
            if (id != null) store.setHidden(id, false)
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
        private const val FOLDER_ALL = "folder_all"
        private const val WISHES = "folder_wishes"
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
    /** What is remembered of the files of the shared folder, by file name. */
    fun folderFiles(): Map<String, Remembered> {
        val all = prefs.all
        fun named(prefix: String) = all.filterKeys { it.startsWith(prefix) }.entries.associate { (key, value) -> key.removePrefix(prefix) to value.toString() }
        val files = named(FILE)
        val wishes = named(WISH)
        val titles = named(TITLE)
        return (files.keys + wishes.keys).associateWith { name ->
            val f = files[name].orEmpty() // "version|id of what it became"
            Remembered(f.substringBeforeLast('|', ""), f.substringAfterLast('|', ""), titles[name].orEmpty(), wishes[name]?.let { it == "yes" })
        }
    }
    fun saveFolderFile(name: String, version: String, id: String, title: String) = prefs.edit { putString(FILE + name, "$version|$id"); putString(TITLE + name, title) }

    /** A refusal stays: the file may only be away for a while. */
    fun forgetFolderFile(name: String) = prefs.edit {
        remove(FILE + name)
        if (prefs.getString(WISH + name, null) != "no") { remove(WISH + name); remove(TITLE + name) }
    }
    fun setWish(name: String, wish: Boolean?) = prefs.edit { if (wish == null) remove(WISH + name) else putString(WISH + name, if (wish) "yes" else "no") }

    fun hidden(): Set<String> = prefs.all.keys.filter { it.startsWith(HIDDEN) }.mapTo(hashSetOf()) { it.removePrefix(HIDDEN) }
    fun setHidden(podcastId: String, hidden: Boolean) = prefs.edit { if (hidden) putString(HIDDEN + podcastId, "1") else remove(HIDDEN + podcastId) }

    /** The shared folder as the last check saw it; '/' cannot be in a file name. */
    fun saveListing(files: List<Listed>) = prefs.edit { putString(LISTING, files.joinToString("/") { "${it.size}:${it.name}" }) }
    fun listing(): List<Listed> = prefs.getString(LISTING, null).orEmpty().split('/').filter { ':' in it }
        .map { Listed(it.substringAfter(':'), it.substringBefore(':').toLongOrNull() ?: 0) }

    private companion object {
        const val FILE = "setting:folder:"
        const val WISH = "wish:"
        const val TITLE = "title:"
        const val HIDDEN = "hidden:"
        const val LISTING = "listing"
    }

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
