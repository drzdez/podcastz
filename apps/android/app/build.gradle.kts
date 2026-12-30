plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

// The release key comes only from environment variables; without it the release APK stays unsigned.
val keystore: String? = System.getenv("PODCASTZ_ANDROID_KEYSTORE")?.takeIf { it.isNotBlank() }

android {
    namespace = "io.github.drzdez.podcastz.android"
    compileSdk = 37
    defaultConfig {
        applicationId = "io.github.drzdez.podcastz"
        minSdk = 26
        targetSdk = 36
        versionName = providers.gradleProperty("app.version").get()
        versionCode = providers.gradleProperty("app.versionCode").get().toInt()
    }
    signingConfigs {
        if (keystore != null) create("release") {
            storeFile = file(keystore)
            storePassword = System.getenv("PODCASTZ_ANDROID_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("PODCASTZ_ANDROID_KEY_ALIAS") ?: "podcastz"
            keyPassword = System.getenv("PODCASTZ_ANDROID_KEYSTORE_PASSWORD")
        }
    }
    buildTypes {
        debug { applicationIdSuffix = ".debug" }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.findByName("release")
        }
    }
    buildFeatures { compose = true }
    androidResources { generateLocaleConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin { jvmToolchain(21) }

dependencies {
    implementation(project(":player-service"))
    implementation(project(":player-ui"))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.work.runtime)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
