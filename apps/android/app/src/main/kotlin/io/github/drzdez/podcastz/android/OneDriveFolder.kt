package io.github.drzdez.podcastz.android

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.Base64

/** A file in a shared folder; [version] changes with its content. */
data class RemoteFile(val name: String, val size: Long, val version: String, val url: String)

/** The server answered, but not with the file or list ([code] is the HTTP status). */
class HttpError(val code: Int) : IOException("HTTP $code")

/** The two requests needed; replaced in tests. */
interface Http {
    fun get(url: String, headers: Map<String, String> = emptyMap()): InputStream
    fun post(url: String, body: String, headers: Map<String, String> = emptyMap()): InputStream
}

object WebHttp : Http {
    override fun get(url: String, headers: Map<String, String>) = open(url, headers, null)
    override fun post(url: String, body: String, headers: Map<String, String>) = open(url, headers, body)

    private fun open(url: String, headers: Map<String, String>, body: String?): InputStream {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 20_000
        c.readTimeout = 60_000
        headers.forEach(c::setRequestProperty)
        if (body != null) {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.outputStream.use { it.write(body.toByteArray()) }
        }
        if (c.responseCode !in 200..299) { c.disconnect(); throw HttpError(c.responseCode) }
        return c.inputStream
    }
}

/**
 * Reads a folder of a personal OneDrive shared with "Anyone with the link", without signing in: the way the OneDrive
 * web page shows such a folder to a visitor, with a visitor token. Microsoft does not document it for apps, so it may
 * stop working; adding a file by hand does not depend on it.
 */
class OneDriveFolder(private val http: Http = WebHttp) {

    fun list(link: String): List<RemoteFile> {
        val share = "u!" + Base64.getUrlEncoder().withoutPadding().encodeToString(link.toByteArray())
        val token = json(http.post(TOKEN_URL, """{"appId":"$VISITOR_APP"}""", mapOf("AppId" to VISITOR_APP_ID)))
            .text("token") ?: throw IOException("no visitor token")
        val headers = mapOf("Authorization" to "Badger $token", "Prefer" to "autoredeem", "Accept" to "application/json")
        val files = ArrayList<RemoteFile>()
        var url: String? = "$API/shares/$share/root/children"
        while (url != null) {
            // the token goes nowhere else, whatever the answer says
            if (!url.startsWith("$API/")) throw IOException("unexpected address")
            val page = json(http.get(url, headers))
            for (item in page["value"] as? JsonArray ?: JsonArray(emptyList())) {
                if (item !is JsonObject || "file" !in item) continue
                val name = item.text("name") ?: continue
                val download = item.text("@content.downloadUrl")?.takeIf { it.startsWith("https://") } ?: continue
                files += RemoteFile(name, item.text("size")?.toLongOrNull() ?: 0, item.text("cTag") ?: item.text("lastModifiedDateTime").orEmpty(), download)
            }
            url = page.text("@odata.nextLink")
        }
        return files
    }

    fun open(file: RemoteFile): InputStream = http.get(file.url)

    private fun json(input: InputStream): JsonObject = try {
        input.use { Json.parseToJsonElement(it.readBytes().decodeToString()) } as? JsonObject ?: throw IOException("not an object")
    } catch (e: IllegalArgumentException) { throw IOException("unexpected answer", e) }

    private fun JsonObject.text(name: String) = (this[name] as? JsonPrimitive)?.contentOrNull

    companion object {
        private const val API = "https://api.onedrive.com/v1.0"
        private const val TOKEN_URL = "https://api-badgerp.svc.ms/v1.0/token"
        /** The public id of the OneDrive web page, not a secret. */
        private const val VISITOR_APP = "5cbed6ac-a083-4e14-b191-b4ba07653de2"
        private const val VISITOR_APP_ID = "1141147648"

        /** The sharing link in what the listener pasted, null when it is not a link to a personal OneDrive. */
        fun link(pasted: String): String? {
            val text = pasted.trim()
            val uri = runCatching { URI(text) }.getOrNull() ?: return null
            if (uri.scheme != "https" || uri.userInfo != null) return null
            if (uri.host == "1drv.ms") return text
            if (uri.host != "onedrive.live.com") return null
            // the address bar of an opened folder holds the sharing link in "redeem"
            val redeem = uri.rawQuery.orEmpty().split('&').firstOrNull { it.startsWith("redeem=") }?.substringAfter('=') ?: return text
            val decoded = runCatching { String(Base64.getUrlDecoder().decode(redeem.trimEnd('=').replace("%3D", "", true))) }.getOrNull() ?: return null
            return decoded.takeIf { it.startsWith("https://1drv.ms/") }
        }
    }
}
