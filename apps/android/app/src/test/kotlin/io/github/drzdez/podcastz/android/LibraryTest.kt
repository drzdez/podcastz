package io.github.drzdez.podcastz.android

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class LibraryTest {
    @get:Rule val tmp = TemporaryFolder()
    private val root get() = File(tmp.root, "podcasts")

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
    private fun zip(vararg files: Pair<String, ByteArray>) = ByteArrayOutputStream().also { out ->
        ZipOutputStream(out).use { z -> for ((name, data) in files) { z.putNextEntry(ZipEntry(name)); z.write(data); z.closeEntry() } }
    }.toByteArray()
    private fun index(title: String, audio: ByteArray, id: String = "dns") =
        """{"schema":1,"id":"$id","title":"$title","episodes":[{"id":"01-a","title":"Names","audio":"01-a.mp3","manifest":"01-a.json","duration":61.5,"sha256":"${sha(audio)}"}]}""".toByteArray()
    private val text = """{"schema":1,"episode":"01-a","title":"Names","duration":61.5,"chapters":[],"lines":[]}""".toByteArray()

    @Test fun addsAndUpdatesAPackage() {
        val library = Library(root)
        assertEquals("DNS", library.importPackage(zip("podcast.json" to index("DNS", byteArrayOf(1)), "01-a.json" to text, "01-a.mp3" to byteArrayOf(1),
            "../../evil.txt" to byteArrayOf(9), "extra.bin" to byteArrayOf(9)).inputStream()).title)
        val item = library.podcasts().single().episodes.single()
        assertEquals("dns/01-a", item.id)
        assertEquals(61_500, item.durationMs)
        assertEquals("Names", library.manifest(item)?.title)
        assertEquals(setOf("podcast.json", "01-a.json", "01-a.mp3"), File(root, "dns").list()!!.toSet())
        assertEquals(setOf("podcasts"), tmp.root.list()!!.toSet())
        library.importPackage(zip("podcast.json" to index("DNS 2", byteArrayOf(2)), "01-a.mp3" to byteArrayOf(2)).inputStream())
        assertEquals("DNS 2", library.podcasts().single().title)
        assertEquals(listOf("dns"), root.list()!!.toList())
    }

    @Test fun aFailedImportChangesNothing() {
        val library = Library(root)
        val whole = kotlin.random.Random(1).nextBytes(5000) // does not compress, so the cut below is inside
        val good = zip("podcast.json" to index("DNS", byteArrayOf(1)), "01-a.mp3" to whole, "01-a.json" to text)
        library.importPackage(zip("podcast.json" to index("DNS", whole), "01-a.mp3" to whole).inputStream())
        fun fails(kind: ImportError.Kind, data: ByteArray) = assertEquals(kind, assertThrows(ImportError::class.java) { library.importPackage(data.inputStream()) }.kind)
        fails(ImportError.Kind.DAMAGED, good) // another checksum
        fails(ImportError.Kind.DAMAGED, zip("podcast.json" to index("X", whole), "01-a.mp3" to whole).copyOf(900))
        fails(ImportError.Kind.DAMAGED, zip("podcast.json" to index("X", whole)))
        fails(ImportError.Kind.NOT_A_PACKAGE, zip("a.txt" to byteArrayOf(1)))
        fails(ImportError.Kind.NOT_A_PACKAGE, zip("podcast.json" to "{}".toByteArray()))
        fails(ImportError.Kind.NOT_A_PACKAGE, zip("podcast.json" to index("X", whole, "other-recordings"), "01-a.mp3" to whole))
        assertEquals("DNS", library.podcasts().single().title)
        assertEquals(listOf("dns"), root.list()!!.toList())
    }

    @Test fun looseRecordingsAndDeleting() {
        val library = Library(root)
        for (name in listOf("b.mp3", "../a.mp3", "b.mp3")) library.importAudio(byteArrayOf(1).inputStream(), name, "Other") { 1000 }
        assertThrows(ImportError::class.java) { library.importAudio(byteArrayOf(1).inputStream(), "c.txt", "Other") { 0 } }
        assertEquals(listOf("_a", "b"), library.podcasts().single().episodes.map { it.title })
        library.delete("..")
        library.delete(Library.OTHERS)
        assertEquals(emptyList<Podcast>(), library.podcasts())
        assertTrue(root.isDirectory)
    }

    @Test fun lookOfThePackageAndOfTheListener() {
        val library = Library(root)
        fun add(icon: String) = library.importPackage(zip("podcast.json" to String(index("DNS", byteArrayOf(1)))
            .replaceFirst("{", "{\"description\":\"Names\",\"icon\":\"$icon\",\"cover\":\"cover.png\",").toByteArray(), "01-a.mp3" to byteArrayOf(1), "cover.png" to byteArrayOf(5)).inputStream())
        add("A")
        fun now() = library.podcasts().single()
        assertEquals(listOf("Names", "A", "cover.png", false), now().run { listOf(description, icon, cover?.name, ownLook) })
        library.setLook("dns", icon = " Z ")
        library.setLook("dns", cover = byteArrayOf(7))
        library.setLook("../x", icon = "Z")
        add("B") // an update keeps the choice of the listener
        assertEquals("Z", now().icon)
        assertArrayEquals(byteArrayOf(7), now().cover!!.readBytes())
        library.setLook("dns", icon = "")
        assertEquals("B", now().icon)
        library.resetLook("dns")
        assertEquals(listOf("B", "cover.png", false), now().run { listOf(icon, cover?.name, ownLook) })
        library.setLook("dns", icon = "Z")
        library.delete("dns")
        assertEquals(emptyList<String>(), File(tmp.root, "looks").list()!!.toList())
        assertEquals(listOf(1, 4), listOf(sample(500, 300, 200), sample(4000, 3000, 700)))
    }

    @Test fun finishesAfterAnInterruptedReplacement() {
        Library(root).importPackage(zip("podcast.json" to index("DNS", byteArrayOf(1)), "01-a.mp3" to byteArrayOf(1)).inputStream())
        File(root, "dns").renameTo(File(root, ".old-dns"))
        File(root, ".new-1").mkdirs()
        assertEquals("DNS", Library(root).podcasts().single().title)
        assertEquals(listOf("dns"), root.list()!!.toList())
    }

    @Test fun takesAwayWhatIsNoLongerInTheFolder() {
        val library = Library(root)
        val audio = byteArrayOf(1)
        for (id in listOf("dns", "tls")) library.importPackage(zip("podcast.json" to index(id.uppercase(), audio, id), "01-a.mp3" to audio).inputStream())
        for (name in listOf("a.mp3", "b.mp3")) library.importAudio(audio.inputStream(), name, "Other") { 1000 }
        library.setLook("dns", icon = "X")
        assertEquals("DNS", library.takeAway("dns"))
        assertNull(library.takeAway("dns"))
        assertEquals("a", library.takeAway("${Library.OTHERS}/a.mp3"))
        assertEquals(listOf("other-recordings/b.mp3", "tls/01-a"), library.podcasts().flatMap { it.episodes }.map { it.id }.sorted())
        assertFalse(File(root, "${Library.OTHERS}/a.mp3").exists())
        assertEquals("b", library.takeAway("${Library.OTHERS}/b.mp3"))
        assertEquals(listOf("tls"), library.podcasts().map { it.id })
        library.importPackage(zip("podcast.json" to index("DNS", audio), "01-a.mp3" to audio).inputStream())
        assertEquals("X", library.podcasts().first { it.id == "dns" }.icon) // the look comes back with it
    }

    @Test fun knowsWhatIsGoneFromTheFolder() {
        val known = mapOf("dns.zip" to "dns", "old name.zip" to "tls", "tls.zip" to "tls")
        assertEquals(mapOf("dns.zip" to "dns", "old name.zip" to null), Library.gone(known, setOf("tls.zip", "new.zip")))
        assertEquals(emptyMap<String, String?>(), Library.gone(known, known.keys))
        assertEquals(emptyMap<String, String?>(), Library.gone(known, emptySet()))
    }
}
