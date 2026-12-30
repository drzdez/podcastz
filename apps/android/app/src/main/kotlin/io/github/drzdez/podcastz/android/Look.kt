package io.github.drzdez.podcastz.android

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException

/** What stands beside the names in the list. */
enum class ListShow { PICTURE, ICON, NONE }

/** How the list of podcasts looks and what a tap on an episode does; the listener's choice. */
data class ViewSettings(val show: ListShow = ListShow.PICTURE, val descriptions: Boolean = true, val openText: Boolean = false)

private val COLORS = listOf(0xFF2B3FB8, 0xFF1B7F79, 0xFF8E3B8A, 0xFFB2541C, 0xFF2F7D3B, 0xFFA3324A, 0xFF4A5A78, 0xFF6B4FB3).map { Color(it) }

/** The picture or the icon of a podcast; without them the first letter, always in the same colour. The name stands beside, so it is silent. */
@Composable
fun Tile(podcast: Podcast, show: ListShow, size: Dp, modifier: Modifier = Modifier) {
    val pixels = with(LocalDensity.current) { size.roundToPx() }
    val cover = podcast.cover?.takeIf { show == ListShow.PICTURE }
    val image by produceState<ImageBitmap?>(null, cover, cover?.lastModified(), pixels) {
        value = cover?.let { withContext(Dispatchers.IO) { decode(it, pixels) } }
    }
    val color = COLORS[Math.floorMod(podcast.id.hashCode(), COLORS.size)]
    Box(modifier.size(size).clip(RoundedCornerShape(size / 6)).background(if (image != null) Color.Transparent else color).clearAndSetSemantics {}, Alignment.Center) {
        val bitmap = image
        val density = LocalDensity.current
        // the size follows the tile, not the font size of the system
        if (bitmap != null) Image(bitmap, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Text(podcast.icon.ifEmpty { podcast.title.take(1).uppercase() }, color = Color.White, fontWeight = FontWeight.Bold,
            fontSize = with(density) { (size * 0.5f).toSp() }, lineHeight = with(density) { (size * 0.6f).toSp() }, maxLines = 1)
    }
}

/** At least [pixels] on the shorter side, not the whole picture, which may be large. */
private fun decode(file: File, pixels: Int): ImageBitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, bounds)
    return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample(bounds.outWidth, bounds.outHeight, pixels) })?.asImageBitmap()
}

internal fun sample(width: Int, height: Int, pixels: Int): Int {
    var n = 1
    while (minOf(width, height) / (n * 2) >= maxOf(pixels, 1)) n *= 2
    return n
}

/** A picture chosen by the listener, cut to a square of at most 800 points, as JPEG. */
fun squarePicture(context: Context, uri: Uri): ByteArray {
    val whole: Bitmap = if (Build.VERSION.SDK_INT >= 28) ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, uri)) { decoder, info, _ ->
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        decoder.setTargetSampleSize(sample(info.size.width, info.size.height, PICTURE))
    } else {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample(bounds.outWidth, bounds.outHeight, PICTURE) })
        } ?: throw IOException("not a picture")
    }
    val side = minOf(whole.width, whole.height)
    val square = Bitmap.createBitmap(whole, (whole.width - side) / 2, (whole.height - side) / 2, side, side)
    val small = if (side > PICTURE) Bitmap.createScaledBitmap(square, PICTURE, PICTURE, true) else square
    return ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 88, it) }.toByteArray()
}

private const val PICTURE = 800
