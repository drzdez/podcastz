package io.github.drzdez.podcastz.player

import org.junit.Assert.*
import org.junit.Test

class CoreTest {
    @Test fun goesBackAfterALongerPause() {
        assertEquals(60_000, Resume.afterPause(60_000, 2_999))
        assertEquals(59_000, Resume.afterPause(60_000, 3_000))
        assertEquals(0, Resume.afterPause(400, 60_000))
        assertEquals(59_000, Resume.fromSaved(60_000))
        assertEquals(0, Resume.fromSaved(0))
    }

    private fun manifest(schema: String = "\"schema\": 1,") = """{$schema "episode": "01-a", "title": "Áčko", "duration": 9.5, "new_field": {},
        "chapters": [{"title": "One", "start": 0.0, "first_line": 1}, {"title": "Two", "start": 5.25, "first_line": 3}],
        "lines": [{"index": 1, "speaker": "M", "start": 0.5, "end": 2.0, "text": "Hi."}, {"index": 2, "speaker": "G", "start": 2.5, "end": 5.0, "text": "Hello."},
                  {"index": 3, "speaker": "M", "start": 5.25, "end": 9.5, "text": "Bye."}]}"""

    @Test fun replicaAndChapterAtAPosition() {
        val m = EpisodeManifest.parse(manifest())
        assertEquals(listOf(-1, 0, 0, 1, 2, 2), listOf(0L, 500, 2200, 2500, 5250, 99_000).map(m::lineAt))
        assertEquals(listOf(0, 0, 1), listOf(0L, 5249, 5250).map(m::chapterAt))
        assertEquals(-1, EpisodeManifest("episode" to "x").lineAt(10))
    }

    private fun EpisodeManifest(e: Pair<String, String>) = EpisodeManifest(episode = e.second, title = "", duration = 0.0)

    @Test fun olderManifestHasNoSchemaAndANewerOneIsRefused() {
        assertEquals("Áčko", EpisodeManifest.parse(manifest("")).title)
        assertThrows(IllegalArgumentException::class.java) { EpisodeManifest.parse(manifest("\"schema\": 2,")) }
        assertThrows(IllegalArgumentException::class.java) { EpisodeManifest.parse("nonsense") }
    }

    private fun pack(id: String = "dns", audio: String = "01-a.mp3", more: String = "") =
        """{"schema": 1, "id": "$id", "title": "DNS", "language": null, "episodes": [{"id": "01-a", "title": "A", "audio": "$audio", "manifest": "01-a.json", "duration": null, "sha256": "0"}$more]}"""

    @Test fun packageNamesStayInside() {
        assertEquals("01-a.json", PodcastPackage.parse(pack()).episodes.single().manifest)
        for (bad in listOf(pack(audio = "../x.mp3"), pack(audio = "a\\\\x.mp3"), pack(audio = ".."), pack(audio = ""), pack(id = "../x"),
            pack(more = """, {"id": "01-a", "title": "B", "audio": "b.mp3", "sha256": "0"}"""))) {
            assertThrows(bad, IllegalArgumentException::class.java) { PodcastPackage.parse(bad) }
        }
    }

    @Test fun searchIgnoresCaseAndAccentsAndPrefersTitles() {
        val all = listOf(Episode("1", "Úvod", "", description = "Řeka a most"), Episode("2", "Most přes řeku", ""), Episode("3", "Jiné", ""))
        assertEquals(listOf("2", "1"), Series.search(all, "MOST rek").map { it.id })
        assertEquals(emptyList<Episode>(), Series.search(all, " ?"))
        assertEquals("2", Series.toResume(all, "2")?.id)
        assertEquals("1", Series.toResume(all, "gone")?.id)
        assertEquals(listOf(3), Series.page(listOf(1, 2, 3), 1, 2))
        assertEquals(emptyList<Int>(), Series.page(listOf(1), Int.MAX_VALUE, Int.MAX_VALUE))
    }

    @Test fun previousSaysWhereItLeads() {
        val all = listOf(Episode("1", "A", ""), Episode("2", "B", ""))
        for (at in listOf(0L, EpisodeSkip.AT_START_MS, EpisodeSkip.AT_START_MS + 1)) for ((i, e) in all.withIndex())
            assertEquals(EpisodeSkip.leavesEpisode(at, i > 0), EpisodeSkip().previous(all, Place(e.id, at)).episodeId != e.id)
    }

    @Test fun holdingNeverReachesTheEnd() {
        assertEquals(0, HoldSeek.target(4_000, 60_000, false, 0))
        assertEquals(57_000, HoldSeek.target(55_000, 60_000, true, 0))
        assertEquals(59_000, HoldSeek.target(59_000, 60_000, true, 0))
        assertEquals(40_000, HoldSeek.target(10_000, 0, true, 10))
    }

    @Test fun storedValues() {
        val gaps = SoundGaps().withDropout("01-a", 5, 6).withInterruption()
        assertEquals(gaps, SoundGaps.parse(gaps.format()))
        assertEquals(SoundGaps(), SoundGaps.parse("x"))
        assertEquals(listOf(1.5f, null, null, null), listOf("1.5", "0", "x", null).map(PlayerSettings::speed))
        assertEquals(listOf(true, true, false), listOf(null, "1", "0").map(PlayerSettings::playOptional))
    }
}
