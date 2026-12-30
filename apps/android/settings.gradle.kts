pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

plugins {
    // provisions the JDK 21 toolchain when it is not installed
    id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0"
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "podcastz-android"
// Module names equal the published artifact names, so a host app can replace them with includeBuild.
include(":player-core", ":player-service", ":player-ui", ":app")
