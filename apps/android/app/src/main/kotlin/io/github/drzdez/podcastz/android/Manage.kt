package io.github.drzdez.podcastz.android

/** Where a podcast is, as the overview shows it. */
enum class Place { AVAILABLE, PHONE, HIDDEN, DELETED, REFUSED }

/** A file of the shared folder as the last check saw it. */
data class Listed(val name: String, val size: Long)

/**
 * What the app remembers of a file of the shared folder: the [version] downloaded last and the [id] it became here
 * (both empty when never downloaded), its [title], and the listener's [wish]: true = download, false = do not, null = not said.
 */
data class Remembered(val version: String = "", val id: String = "", val title: String = "", val wish: Boolean? = null)

/** One line of the overview. [podcast] when it is on the phone, [file] when it is in the shared folder. */
data class Managed(val place: Place, val title: String, val podcast: Podcast? = null, val file: Listed? = null)

object Manage {
    /**
     * What is on the phone is kept up to date, also when hidden. What is not there comes by itself only when [all] are
     * to be downloaded, otherwise when the listener asked for it; what the listener deleted or refused never returns by itself.
     */
    fun shouldDownload(version: String, known: Remembered, onPhone: Boolean, all: Boolean): Boolean = when {
        known.wish == false -> false
        onPhone -> known.version != version
        else -> all || known.wish == true
    }

    fun overview(stored: List<Podcast>, hidden: Set<String>, files: List<Listed>, known: Map<String, Remembered>): List<Managed> {
        val ids = stored.flatMapTo(hashSetOf()) { p -> p.episodes.map { it.id } + p.id }
        /** Also a podcast added by hand has the name of its file. */
        fun idOf(file: Listed) = known[file.name]?.id?.ifEmpty { null } ?: stem(file.name)
        val here = stored.map { p ->
            Managed(if (p.id in hidden) Place.HIDDEN else Place.PHONE, p.title, p, files.firstOrNull { idOf(it).let { id -> id == p.id || id.startsWith("${p.id}/") } })
        }
        val away = files.filter { idOf(it) !in ids }.map { file ->
            val k = known[file.name] ?: Remembered()
            Managed(if (k.wish != false) Place.AVAILABLE else if (k.version.isEmpty()) Place.REFUSED else Place.DELETED, k.title.ifEmpty { readable(file.name) }, file = file)
        }
        return (here + away).sortedWith(compareBy({ it.place }, { it.title.lowercase() }))
    }

    fun stem(name: String) = name.substringBeforeLast('.').removeSuffix(".podcast")

    /** "how-dns-works.podcast.zip" as "How dns works": the title is known only after the download. */
    fun readable(name: String) = stem(name).replace('-', ' ').replace('_', ' ').trim().replaceFirstChar { it.uppercase() }.ifEmpty { name }
}
