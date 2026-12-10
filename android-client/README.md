# Rin for Android

The Android app currently provides a course library, a foreground lecture recorder, and a reader for processed notes and transcripts. The planned revision workflow adds past papers, topic browsing, links to relevant lecture notes, and a two-phone audio sharing prototype. [Product scope](../PRODUCT.md) · [Rin API](../python-backend/API.md)

## Build and install

Use JDK 17 or newer supported by Gradle 9.5 and Android SDK platform 37. Set `ANDROID_HOME` (or set `sdk.dir` in an untracked `local.properties`).

```sh
cd android-client
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Preview a populated folder

After installing the debug APK on the emulator, run:

```sh
"$HOME/Android/Sdk/platform-tools/adb" shell am start -S \
  -n com.rin.notetaker/.MainActivity --ez rin.preview_folder true
```

**Biology Lab · Demo** contains a sample lecture with notes and a transcript. Use **Grid / List** below search to see both folder layouts. No sign-in or server is needed. You can still record from the library; sample data is read-only and isn't saved or uploaded. To try the audio-reactive glow on the emulator, enable host microphone input with `adb emu avd hostmicon` (`adb emu avd hostmicoff` disables it again). Open Rin from the launcher after closing the preview to go back to the regular library.

## Record and send

1. Tap or hold the centered **mic** icon and grant microphone access. A neutral light field rises from the bottom while recording. Tap the same mic again (or press Android Back) to stop and save. This works offline; the file is saved as mono AAC in an `.m4a` container in app-private storage.
2. In **Account**, enter the Rin API origin and Better Auth origin and sign in with an existing student account. Use HTTPS for both origins and for the object store. Make sure at least one course is available on the server.
3. Open the recording, choose a course, and tap **Send to Rin**. Recordings made inside a course while signed in are submitted when you tap the mic again to stop. If a request fails, reopen the recording and tap **Send to Rin** to retry.
4. Tap **Check for notes** after the worker has processed the audio. The app displays returned notes and transcript as plain text.

The app creates a transcript, registers sequence `0`, posts the file directly to the signed storage URL, confirms the job, and declares `expected_segments: 1`. A retry reuses the recorded transcript ID and segment sequence once they have been saved. If the very first create request commits on the server but its response never reaches the phone, the current server API cannot deduplicate a retry of that create request. Local audio is retained after submission. Server/auth tokens are kept in memory; sign in again after restarting the app to see account-bound recordings.

Debug builds allow HTTP only for Android emulator host/loopback addresses. The defaults are `http://10.0.2.2:8000` (API) and `http://10.0.2.2:3000` (auth). The URL in each signed storage form must also be reachable from the emulator; for local MinIO, set the development server's `S3_PUBLIC_ENDPOINT` accordingly. Do not use cleartext with real accounts or on a phone over a shared network.

## Emulator smoke test

Run `python3 tools/smoke_server.py` from `android-client/` and install the debug APK on an emulator. The fixture binds to host loopback and returns sample courses, notes, and a transcript; it does not run real transcription.

1. Before signing in, record a few seconds, tap the mic again to stop and save, then force-stop and relaunch Rin. The lecture should still be in **Recent lectures** with **Saved on device**.
2. In **Account**, use `http://10.0.2.2:18080` for both origins and sign in as `demo@example.test` with password `fixture-only`. Do not use real credentials with this fixture.
3. Open the recording, select **Biology**, and tap **Send to Rin**. Expect **Processing** and successful requests for transcript creation, segment registration, storage upload, job confirmation, and finish in the fixture log. `ffprobe /tmp/rin-android-smoke.m4a` can verify the uploaded audio format.
4. Tap **Check for notes** and verify the *Cellular energy* notes and **Transcript** tab. Go back to the library, search `Biology`, and verify both the matching course and its lecture appear. Clear the query to show both courses again.
5. Check the folder preview, recorder, and reader in light and dark mode with enlarged text. See [DESIGN.md](../DESIGN.md) for the Android UI rules.

## Current limits

This first slice captures one foreground recording of up to 25 minutes. Leaving the app while recording stops and saves it without sending it. Background/lock-screen capture, longer recordings with rollover, automatic upload after process death, and cross-device library sync are not implemented.

## Icons

Interface icons are from [Reicon](https://reicon.dev) (Dev Chauhan, MIT License), converted to vector data in `RinIcons.kt`.

## Where recordings go

Stopping a recording uploads and processes it straight away, with no prompt. A recording made inside a folder is filed there; any other goes to an **Inbox** course that the app creates on first use. Move it to a folder whenever you like from its "..." menu (this changes where it is shown on the phone; the server keeps it under the course it was sent to). Short recordings (under 25 words) return the spoken words as the notes rather than generated text.

## Testing on a physical phone

The debug build talks to `http://127.0.0.1:8000`, reached over USB so nothing is exposed to the network:

```sh
cd python-backend
docker compose -f compose.yaml -f compose.android-dev.yaml --env-file .env up -d --no-deps api
adb reverse tcp:8000 tcp:8000
adb reverse tcp:9000 tcp:9000
adb install -r ../android-client/app/build/outputs/apk/debug/app-debug.apk
```

Open **Account**, scroll down, and tap **Use dev account (skip sign-in)**. The `adb reverse` rules last until the phone is unplugged or adb restarts. The same setup works for the emulator.
