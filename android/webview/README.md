# Android WebView Shell

Android APK wrapper for the static `web/` solver. The bundled web UI supports
3 to 10-letter games and uses the same precomputed first-guess cache as the
web frontend.

The app loads bundled assets through `WebViewAssetLoader` at:

```text
https://appassets.androidplatform.net/assets/index.html
```

This avoids the common `file://` restrictions around `fetch()` and Web Workers in Android WebView.

## Build Locally

Requires JDK, Android SDK, and Gradle:

```powershell
cd android/webview
gradle :app:assembleDebug
```

The debug APK is generated at:

```text
android/webview/app/build/outputs/apk/debug/app-debug.apk
```
