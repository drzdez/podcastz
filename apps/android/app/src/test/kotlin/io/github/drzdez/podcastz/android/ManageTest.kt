package io.github.drzdez.podcastz.android

import org.junit.Assert.*
import org.junit.Test
import java.io.File

class ManageTest {
    private fun podcast(id: String) = Podcast(id, id.uppercase(), listOf(Podcast.Item("$id/01", "One", File("x"), null, 0, false)))

    @Test fun downloadsWhatTheListenerWants() {
        fun should(known: Remembered, onPhone: Boolean, all: Boolean) = Manage.shouldDownload("2", known, onPhone, all)
        val old = Remembered("1", "dns")
        for (all in listOf(true, false)) {
            assertTrue(should(old, true, all)) // a new version of what is here
            assertFalse(should(old.copy(version = "2"), true, all))
            assertFalse(should(old.copy(wish = false), false, all)) // deleted: not even a new version
            assertFalse(should(Remembered(wish = false), false, all))
            assertTrue(should(old.copy(version = "2", wish = true), false, all)) // deleted and wanted again
        }
        assertTrue(should(Remembered(), false, true))
        assertFalse(should(Remembered(), false, false))
    }

    @Test fun showsEveryPodcastOnce() {
        val files = listOf("dns", "tls", "old", "never", "new-one", "hand").map { Listed("$it.podcast.zip", 5) } + Listed("song.mp3", 1)
        val known = mapOf(
            "dns.podcast.zip" to Remembered("1", "dns"), "tls.podcast.zip" to Remembered("1", "tls"),
            "old.podcast.zip" to Remembered("1", "old", "The old one", false), "never.podcast.zip" to Remembered(wish = false),
            "song.mp3" to Remembered("1", "${Library.OTHERS}/song.mp3"),
        )
        val others = Podcast(Library.OTHERS, "Other", listOf(Podcast.Item("${Library.OTHERS}/song.mp3", "song", File("x"), null, 0, false)))
        val rows = Manage.overview(listOf(podcast("dns"), podcast("tls"), podcast("hand"), podcast("mine"), others), setOf("tls"), files, known)
        assertEquals(
            listOf("AVAILABLE New one", "PHONE DNS", "PHONE HAND", "PHONE MINE", "PHONE Other", "HIDDEN TLS", "DELETED The old one", "REFUSED Never"),
            rows.map { "${it.place} ${it.title}" },
        )
        assertEquals(listOf("MINE"), rows.filter { it.file == null }.map { it.title }) // not in the folder
    }
}
