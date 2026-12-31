package io.github.drzdez.podcastz.android

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** [minutes] between two checks, 0 = only by hand. [all] = download every podcast of the folder, otherwise only the chosen ones. */
data class FolderSettings(val link: String = "", val minutes: Int = 15, val mobileData: Boolean = false, val all: Boolean = true) {
    companion object {
        /** Android runs regular work at most every 15 minutes, and less often when the phone sleeps or saves the battery. */
        val INTERVALS = listOf(15, 60, 360, 0)
    }
}

/** The regular check of the shared folder, also when the app is closed. */
class FolderWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        (applicationContext as App).check(asked = false)
        return Result.success()
    }

    companion object {
        private const val NAME = "folder"

        fun schedule(context: Context, settings: FolderSettings, changed: Boolean) {
            val work = WorkManager.getInstance(context)
            if (settings.link.isEmpty() || settings.minutes <= 0) { work.cancelUniqueWork(NAME); return }
            val network = if (settings.mobileData) NetworkType.CONNECTED else NetworkType.UNMETERED
            val request = PeriodicWorkRequestBuilder<FolderWorker>(settings.minutes.toLong(), TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(network).build()).build()
            work.enqueueUniquePeriodicWork(NAME, if (changed) ExistingPeriodicWorkPolicy.UPDATE else ExistingPeriodicWorkPolicy.KEEP, request)
        }
    }
}
