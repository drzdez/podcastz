plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.compose)
    `maven-publish`
}

android {
    namespace = "io.github.drzdez.podcastz.player.ui"
    compileSdk = 37
    defaultConfig { minSdk = 26 }
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    publishing { singleVariant("release") { withSourcesJar() } }
}

kotlin { jvmToolchain(21) }

dependencies {
    api(project(":player-core"))
    api(libs.media3.session)
    api(platform(libs.compose.bom))
    api(libs.compose.material3)
}

publishing {
    publications { create<MavenPublication>("release") { afterEvaluate { from(components["release"]) } } }
}
