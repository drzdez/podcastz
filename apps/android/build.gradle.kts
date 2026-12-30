plugins {
    alias(libs.plugins.android.application) apply false
    alias(libs.plugins.kotlin.compose) apply false
    alias(libs.plugins.android.library) apply false
    alias(libs.plugins.kotlin.jvm) apply false
    alias(libs.plugins.kotlin.serialization) apply false
}

subprojects {
    group = "io.github.drzdez.podcastz"
    version = providers.gradleProperty("player.version").get()

    // ./gradlew publish writes a static Maven repository to build/maven
    pluginManager.withPlugin("maven-publish") {
        extensions.configure<PublishingExtension> {
            repositories { maven(rootProject.layout.buildDirectory.dir("maven")) { name = "static" } }
            publications.withType<MavenPublication>().configureEach {
                pom {
                    url = "https://github.com/drzdez/podcastz"
                    licenses { license { name = "MIT"; url = "https://opensource.org/license/mit" } }
                }
            }
        }
    }
}
