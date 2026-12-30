package io.github.drzdez.podcastz.player

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

private val json = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

/** Text and times of an episode (schemas/episode-manifest.schema.json); times are seconds. */
@Serializable
data class EpisodeManifest(
    val schema: Int = 1,
    val episode: String,
    val title: String,
    val duration: Double,
    val chapters: List<Chapter> = emptyList(),
    val lines: List<Line> = emptyList(),
) {
    @Serializable
    data class Chapter(val title: String, val start: Double, @SerialName("first_line") val firstLine: Int)

    @Serializable
    data class Line(val index: Int, val speaker: String, val start: Double, val end: Double, val text: String) {
        val startMs: Long get() = (start * 1000).toLong()
    }

    /** Index in [lines] of the replica spoken at [positionMs] (between two replicas the earlier one), -1 before the first. */
    fun lineAt(positionMs: Long): Int = lastStarted(lines.size, positionMs) { lines[it].start }

    /** Index in [chapters], -1 before the first. */
    fun chapterAt(positionMs: Long): Int = lastStarted(chapters.size, positionMs) { chapters[it].start }

    private inline fun lastStarted(size: Int, positionMs: Long, start: (Int) -> Double): Int {
        var low = 0
        var high = size
        while (low < high) {
            val mid = (low + high) / 2
            if ((start(mid) * 1000).toLong() <= positionMs) low = mid + 1 else high = mid
        }
        return low - 1
    }

    companion object {
        /** Throws IllegalArgumentException for a text that is not a manifest or has a newer schema. */
        fun parse(text: String): EpisodeManifest = json.decodeFromString<EpisodeManifest>(text)
            .also { require(it.schema == 1) { "episode manifest of schema ${it.schema} needs a newer player" } }
    }
}

/** podcast.json of a package (schemas/podcast-package.schema.json). */
@Serializable
data class PodcastPackage(
    val schema: Int,
    val id: String,
    val title: String,
    val language: String? = null,
    val episodes: List<Entry>,
    val description: String = "",
    /** An emoji or a letter or two. */
    val icon: String = "",
    /** File name of a square picture in the package. */
    val cover: String? = null,
) {
    @Serializable
    data class Entry(
        val id: String,
        val title: String,
        val audio: String,
        val sha256: String,
        val manifest: String? = null,
        val duration: Double? = null,
        val group: String = "",
        val optional: Boolean = false,
    )

    fun format(): String = json.encodeToString(this)

    companion object {
        /** Throws IllegalArgumentException when the package cannot be used. File names never lead out of the package. */
        fun parse(text: String): PodcastPackage {
            val p = json.decodeFromString<PodcastPackage>(text)
            require(p.schema == 1) { "podcast package of schema ${p.schema} needs a newer player" }
            require(Regex("[a-z0-9][a-z0-9-]*").matches(p.id)) { "bad podcast id" }
            require(p.episodes.isNotEmpty()) { "no episodes" }
            require(p.episodes.map { it.id }.toSet().size == p.episodes.size) { "an episode is listed twice" }
            for (name in p.episodes.flatMap { listOfNotNull(it.id, it.audio, it.manifest) } + listOfNotNull(p.cover)) {
                require(name.isNotBlank() && name != "." && name != ".." && name.none { it == '/' || it == '\\' || it < ' ' }) { "bad file name" }
            }
            return p
        }
    }
}
