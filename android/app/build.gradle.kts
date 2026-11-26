plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// The signing key comes from the environment and from nowhere else (ADR-0025):
// a keystore in the repository, or a password in a file or on a command line,
// is a secret in history. tools/build-apk.ps1 checks all four are set before it
// calls Gradle; a plain assembleRelease without them produces an unsigned APK.
val keystorePath: String? = System.getenv("AM_KEYSTORE_PATH")
val keystorePassword: String? = System.getenv("AM_KEYSTORE_PASSWORD")
val signingAlias: String? = System.getenv("AM_KEY_ALIAS")
val signingKeyPassword: String? = System.getenv("AM_KEY_PASSWORD")
val signed = !keystorePath.isNullOrEmpty() && !keystorePassword.isNullOrEmpty() &&
    !signingAlias.isNullOrEmpty() && !signingKeyPassword.isNullOrEmpty()

android {
    namespace = "com.sd.assetnotifier"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.sd.assetnotifier"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        // The Mobile Notifier's own version. Not an APP_VERSION source (ADR-0025):
        // it does not move with the server. tools/build-apk.ps1 reads this line.
        versionName = "1.0.0"
    }

    signingConfigs {
        if (signed) {
            create("release") {
                storeFile = file(keystorePath!!)
                storePassword = keystorePassword
                keyAlias = signingAlias
                keyPassword = signingKeyPassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (signed) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.appcompat:appcompat:1.7.1")

    // Tests only, never in the APK. org.json is the real library because the
    // android.jar a unit test compiles against carries only stubs of it.
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")
}
