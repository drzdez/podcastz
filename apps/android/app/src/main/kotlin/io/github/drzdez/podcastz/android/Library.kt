package io.github.drzdez.podcastz.android

import io.github.drzdez.podcastz.player.EpisodeManifest
import io.github.drzdez.podcastz.player.PodcastPackage
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.zip.ZipException
import java.util.zip.ZipInputStream

/** Why a file could not be added; [detail] is for the listener to pass on. */
class ImportError(val kind: Kind, val detail: String = "") : Exception("$kind $detail") {
    enum class Kind { NOT_A_PACKAGE, DAMAGED }
}

data class Podcast(val id: String, val title: String, val episodes: List<Item>) {
    /** [id] is `podcast/episode`, unique in the app and the key of the saved position. */
    data class Item(val id: String, val title: String, val audio: File, val manifest: File?, val durationMs: Long, val optional: Boolean)
}

/**
 * The podcasts on the phone: one folder each in [root], with the content of its package. A package is unpacked beside
 * and takes the place of the older one only when all recordings are complete, so a failed import changes nothing.
 */
class Library(private val root: File) {

    init {
        root.mkdirs()
        // what an import cut off in the middle left behind
        for (f in root.listFiles().orEmpty()) when {
            f.name.startsWith(NEW) -> f.deleteRecursively()
            f.name.startsWith(OLD) -> File(root, f.name.removePrefix(OLD)).let { if (it.exists()) f.deleteRecursively() else f.renameTo(it) }
        }
    }

    fun podcasts(): List<Podcast> = root.listFiles { f -> f.isDirectory && !f.name.startsWith(".") }.orEmpty()
        .mapNotNull { dir -> runCatching { read(dir) }.getOrNull() }.sortedBy { it.title.lowercase() }

    private fun read(dir: File): Podcast {
        val p = PodcastPackage.parse(File(dir, INDEX).readText())
        return Podcast(p.id, p.title, p.episodes.map { e ->
            Podcast.Item("${p.id}/${e.id}", e.title, File(dir, e.audio), e.manifest?.let { File(dir, it) }?.takeIf { it.isFile },
                ((e.duration ?: 0.0) * 1000).toLong(), e.optional)
        })
    }

    /** Adds or updates a podcast from a package. */
    fun importPackage(input: InputStream): PodcastPackage {
        val new = File(root, "$NEW${System.nanoTime()}").apply { mkdirs() }
        try {
            val sums = HashMap<String, String>()
            try {
                ZipInputStream(input).use { zip ->
                    while (true) {
                        val entry = zip.nextEntry ?: break
                        // a package is flat; anything else in the ZIP is not ours
                        if (entry.isDirectory || entry.name.any { it == '/' || it == '\\' } || entry.name.startsWith(".")) continue
                        sums[entry.name] = copy(zip, File(new, entry.name))
                    }
                }
            } catch (e: ZipException) { throw ImportError(ImportError.Kind.DAMAGED, e.message.orEmpty()) }
            catch (e: java.io.EOFException) { throw ImportError(ImportError.Kind.DAMAGED, e.message.orEmpty()) }
            val index = File(new, INDEX)
            if (!index.isFile) throw ImportError(ImportError.Kind.NOT_A_PACKAGE, "no $INDEX")
            val p = try { PodcastPackage.parse(index.readText()) }
            catch (e: IllegalArgumentException) { throw ImportError(ImportError.Kind.NOT_A_PACKAGE, e.message.orEmpty().lineSequence().first()) }
            if (p.id == OTHERS) throw ImportError(ImportError.Kind.NOT_A_PACKAGE, "bad podcast id")
            for (e in p.episodes) if (sums[e.audio] != e.sha256) throw ImportError(ImportError.Kind.DAMAGED, e.audio)
            val listed = p.episodes.flatMapTo(hashSetOf(INDEX)) { listOfNotNull(it.audio, it.manifest) }
            new.listFiles().orEmpty().filter { it.name !in listed }.forEach { it.delete() }
            replace(p.id, new)
            return p
        } finally { new.deleteRecursively() }
    }

    /** Adds a single recording to the podcast of loose files; one of the same name is replaced. */
    fun importAudio(input: InputStream, fileName: String, podcastTitle: String, durationMs: (File) -> Long) {
        val name = fileName.map { if (it == '/' || it == '\\' || it < ' ') '_' else it }.joinToString("").trimStart('.').ifBlank { "audio" }
        val dir = File(root, OTHERS).apply { mkdirs() }
        val part = File(root, "$NEW${System.nanoTime()}")
        try {
            val sum = copy(input, part)
            val length = durationMs(part)
            if (length <= 0) throw ImportError(ImportError.Kind.DAMAGED, fileName)
            Files.move(part.toPath(), File(dir, name).toPath(), StandardCopyOption.REPLACE_EXISTING)
            val index = File(dir, INDEX)
            val old = if (index.isFile) PodcastPackage.parse(index.readText()).episodes else emptyList()
            val entry = PodcastPackage.Entry(id = name, title = name.substringBeforeLast('.'), audio = name, sha256 = sum, duration = length / 1000.0)
            val all = (old.filter { it.id != name } + entry).sortedBy { it.title.lowercase() }
            val next = File(dir, ".$INDEX").apply { writeText(PodcastPackage(1, OTHERS, podcastTitle, null, all).format()) }
            Files.move(next.toPath(), index.toPath(), StandardCopyOption.REPLACE_EXISTING)
        } finally { part.delete() }
    }

    fun manifest(item: Podcast.Item): EpisodeManifest? = item.manifest?.let { f -> runCatching { EpisodeManifest.parse(f.readText()) }.getOrNull() }

    fun delete(podcastId: String) { if (podcasts().any { it.id == podcastId }) File(root, podcastId).deleteRecursively() }

    private fun replace(id: String, new: File) {
        val dir = File(root, id)
        val old = File(root, OLD + id)
        old.deleteRecursively()
        if (dir.exists() && !dir.renameTo(old)) throw IOException("cannot replace $id")
        if (!new.renameTo(dir)) { old.renameTo(dir); throw IOException("cannot store $id") }
        old.deleteRecursively()
    }

    /** Copies and returns the SHA-256. */
    private fun copy(input: InputStream, to: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        to.outputStream().use { out ->
            val buffer = ByteArray(1 shl 16)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
                out.write(buffer, 0, n)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    companion object {
        /** The podcast of recordings added one by one; packages cannot use the name. */
        const val OTHERS = "other-recordings"
        private const val INDEX = "podcast.json"
        private const val NEW = ".new-"
        private const val OLD = ".old-"
    }
}
