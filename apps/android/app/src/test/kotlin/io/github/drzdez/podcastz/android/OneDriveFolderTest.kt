package io.github.drzdez.podcastz.android

import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.io.InputStream
import java.util.Base64

class OneDriveFolderTest {
    private val link = "https://1drv.ms/f/c/abc/xyz?e=1"
    private val first = "https://api.onedrive.com/v1.0/shares/u!${Base64.getUrlEncoder().withoutPadding().encodeToString(link.toByteArray())}/root/children"

    private class Fake(val pages: Map<String, String>) : Http {
        val seen = ArrayList<Pair<String, Map<String, String>>>()
        override fun get(url: String, headers: Map<String, String>): InputStream {
            seen += url to headers
            return (pages[url] ?: throw HttpError(404)).byteInputStream()
        }
        override fun post(url: String, body: String, headers: Map<String, String>) = """{"token":"T"}""".byteInputStream()
    }

    @Test fun listsAllPagesAndDownloadsWithoutTheToken() {
        val next = "https://api.onedrive.com/v1.0/next"
        val http = Fake(mapOf(
            first to """{"value":[{"name":"sub","folder":{}},{"name":"a.zip","size":5,"cTag":"c1","file":{},"@content.downloadUrl":"https://dl/a"},
                {"name":"b.zip","file":{},"@content.downloadUrl":"http://dl/b"}],"@odata.nextLink":"$next"}""",
            next to """{"value":[{"name":"c.mp3","size":7,"lastModifiedDateTime":"t","file":{},"@content.downloadUrl":"https://dl/c"}]}""",
            "https://dl/a" to "data"))
        val folder = OneDriveFolder(http)
        val files = folder.list(link)
        assertEquals(listOf(RemoteFile("a.zip", 5, "c1", "https://dl/a"), RemoteFile("c.mp3", 7, "t", "https://dl/c")), files)
        assertEquals("Badger T", http.seen[0].second["Authorization"])
        assertEquals("data", folder.open(files[0]).readBytes().decodeToString())
        assertTrue(http.seen.last().second.isEmpty())
    }

    @Test fun theTokenStaysWithOneDrive() {
        assertThrows(IOException::class.java) { OneDriveFolder(Fake(mapOf(first to """{"value":[],"@odata.nextLink":"https://evil.example/x"}"""))).list(link) }
        assertThrows(IOException::class.java) { OneDriveFolder(Fake(mapOf(first to "<html>"))).list(link) }
        assertEquals(404, assertThrows(HttpError::class.java) { OneDriveFolder(Fake(emptyMap())).list(link) }.code)
    }

    @Test fun acceptsTheLinkOrTheAddressOfTheOpenedFolder() {
        val redeem = Base64.getUrlEncoder().encodeToString(link.toByteArray())
        assertEquals(link, OneDriveFolder.link(" $link\n"))
        assertEquals(link, OneDriveFolder.link("https://onedrive.live.com/?id=1&redeem=$redeem"))
        val bad = Base64.getUrlEncoder().encodeToString("https://evil.example/".toByteArray())
        for (x in listOf("", "x y", "http://1drv.ms/f/x", "https://1drv.ms@evil.example/", "https://evil.example/", "https://onedrive.live.com/?redeem=$bad")) assertNull(x, OneDriveFolder.link(x))
    }
}
