package io.github.drzdez.podcastz.player

import java.text.Normalizer

/** What the player does when an episode ends ([PlayerSettings.AFTER_END]). */
enum class AfterEnd(val value: String) {
    NEXT("next"), STOP("stop"), REPEAT("repeat");

    companion object {
        val DEFAULT = NEXT
        fun parse(value: String?): AfterEnd = entries.firstOrNull { it.value == value } ?: DEFAULT
    }
}

/** Order of episodes, search and pages of a list. */
object Series {
    /** The episodes of the podcast that [episodeId] belongs to, empty when it is unknown. */
    fun of(episodes: List<Episode>, episodeId: String): List<Episode> {
        val podcast = episodes.firstOrNull { it.id == episodeId }?.podcastId ?: return emptyList()
        return episodes.filter { it.podcastId == podcast }
    }

    /** Null at the end of the podcast or when unknown. */
    fun next(episodes: List<Episode>, episodeId: String): Episode? = neighbour(episodes, episodeId, 1)

    /** Null at the start of the podcast or when unknown. */
    fun previous(episodes: List<Episode>, episodeId: String): Episode? = neighbour(episodes, episodeId, -1)

    private fun neighbour(episodes: List<Episode>, episodeId: String, step: Int): Episode? {
        val series = of(episodes, episodeId)
        val i = series.indexOfFirst { it.id == episodeId }
        return if (i < 0) null else series.getOrNull(i + step)
    }

    /** The episode autoplay continues with; null = playback stops. */
    fun autoplay(episodes: List<Episode>, episodeId: String, playOptional: Boolean): Episode? {
        val series = of(episodes, episodeId)
        return series.drop(series.indexOfFirst { it.id == episodeId } + 1).firstOrNull { playOptional || !it.optional }
    }

    /** The episode to start when none was named: the last played one, otherwise the first. */
    fun toResume(episodes: List<Episode>, lastId: String?): Episode? =
        episodes.firstOrNull { it.id == lastId } ?: episodes.firstOrNull()

    /** Episodes containing every word of [query] (case and diacritics ignored), title matches first. */
    fun search(episodes: List<Episode>, query: String): List<Episode> {
        val words = plain(query).split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }
        if (words.isEmpty()) return emptyList()
        val (inTitle, rest) = episodes.partition { e -> plain(e.title).let { t -> words.all { it in t } } }
        return inTitle + rest.filter { e -> plain(e.title + " " + e.description).let { t -> words.all { it in t } } }
    }

    fun <T> page(items: List<T>, page: Int, pageSize: Int): List<T> {
        val from = page.toLong() * pageSize
        return if (page < 0 || pageSize <= 0 || from >= items.size) emptyList() else items.drop(from.toInt()).take(pageSize)
    }

    private fun plain(s: String): String =
        Normalizer.normalize(s.lowercase(), Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")
}
