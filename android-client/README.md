# Rin for Android

See the [product scope](../PRODUCT.md) for planned features and the [API reference](../python-backend/API.md) for endpoint contracts.

## Build and install

Use JDK 17 or newer supported by Gradle 9.5 and Android SDK platform 37. Set `ANDROID_HOME` (or set `sdk.dir` in an untracked `local.properties`).

```sh
cd android-client
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Record and send

1. Tap or hold the centered **mic** icon and grant microphone access. After capture starts, **New note** appears and the orb grows in place around the same bottom mic. Tap the same mic again (or press Android Back) to stop and save without leaving **New note**. Press Back again to return to where you started. This works offline; the file is saved as mono AAC in an `.m4a` container in app-private storage.
2. In **Account**, enter the Rin API origin and Better Auth origin and sign in with an existing student account. Use HTTPS for both origins and for the object store. Make sure at least one course is available on the server.
3. When signed in with automatic processing enabled, stopping a normal recording saves it and starts the upload. Very short recordings ask whether to keep or discard. If you are offline or turned off automatic processing, reopen the saved recording and use **More actions** to choose where to send it. If an upload or note-generation attempt fails and can be retried, tap **Try again** under the status message.
4. **New note** uses the Lecture layout. It shows the transcript when the server returns completed text after capture and upload, not while the microphone is live. **Notes** renders Markdown; **Transcript** stays plain text. Transcript blocks fade in from the bottom up; with system animations off they appear without it. Use `<u>…</u>` for inline underline.

The app creates a transcript, registers sequence `0`, posts the file directly to the signed storage URL, confirms the job, and declares `expected_segments: 1`. A retry reuses the recorded transcript ID and segment sequence once they have been saved. If the very first create request commits on the server but its response never reaches the phone, the current server API cannot deduplicate a retry of that create request. Local audio is retained after submission. Server/auth tokens are kept in memory; sign in again after restarting the app to see account-bound recordings.

Debug builds allow HTTP only for loopback and the Android emulator's host alias (`10.0.2.2`). The default API and auth origins use `127.0.0.1` on ports 8000 and 3000; use `adb reverse` for host loopback. Signed storage URLs must also be reachable from the device; set the backend's `S3_PUBLIC_ENDPOINT` to the matching host and port. Do not use cleartext with real accounts or on a phone over a shared network.

## Emulator smoke test

Run `python3 tools/smoke_server.py` from `android-client/` and install the debug APK on an emulator. The fixture binds to host loopback and returns sample courses, notes, and a transcript; it does not run real transcription.

1. Before signing in, record a few seconds, tap the mic again to stop and save, then force-stop and relaunch Rin. The lecture should still be in **Recent lectures** with **Saved on device**.
2. In **Account**, use `http://10.0.2.2:18080` for both origins and sign in as `demo@example.test` with password `fixture-only`. Do not use real credentials with this fixture.
3. Open the recording and use **More actions** to send it to **Biology**. Expect the processing orb and successful requests for transcript creation, segment registration, storage upload, job confirmation, and finish in the fixture log. `ffprobe /tmp/rin-android-smoke.m4a` can verify the uploaded audio format.
4. Open *Cellular energy* and check that the Notes tab renders the heading, bold, italics, underline, list, link, table, and code block. The Transcript tab should show plain text. Go back to the library, search `Biology`, and verify both the matching course and its lecture appear. Clear the query to show both courses again.
5. Check the folder preview, recorder, and reader in light and dark mode with enlarged text. See [DESIGN.md](../DESIGN.md) for the Android UI rules.

**Progress cues:** the line under the orb and the orb's motion (energy, drift speed, warmth) use real state only; the line turns reassuring when a known stage shows no change for a while. Transcription and notes have no percentage because the backend reports only queued, processing, done or failed per stage.

**Retry regression:** Start a fresh fixture with `python3 tools/smoke_server.py --retry-notes` and repeat steps 1–3. After notes fail, leave the lecture, reopen it and tap **Try again** within four seconds. The fixture delays the second `/finish` for nine seconds. The transcript must stay visible with the processing orb throughout, without a failed toast or another retry button. Notes should appear on the next poll.

## Deleting a folder

**Delete folder** permanently removes a local folder and its notes and audio. It does not delete a server course or move recordings to Inbox.

For recordings with a server transcript, Android requests deletion in batches of up to 100 before removing the local files. If a batch fails, retry later. Earlier batches may already have succeeded, and an account refresh can remove finished local copies whose server transcripts were deleted.

## Activity

Open the **Activity** tab, or tap the four-week strip on Home. Use the graph’s range control to switch between the last 12 weeks and a calendar year. All 12 months fit without sideways scrolling, and you can tap a day to find its lectures. The monthly totals and course breakdown stay focused on the current month. Activity covers recordings saved on this phone. Word counts come from completed transcripts, not generated notes; sign in to include your account's recordings and retrieve transcript totals.

## Current limits

This first slice captures one foreground recording of up to 25 minutes. Leaving the app while recording stops and saves it without sending it. Background/lock-screen capture, longer recordings with rollover, automatic upload after process death, and cross-device library sync are not implemented.

## Icons

Interface icons are from [Reicon](https://reicon.dev) (Dev Chauhan, MIT License), converted to vector data in `RinIcons.kt`.

## Testing on a physical phone

The debug build talks to `http://127.0.0.1:8000`, reached through an `adb` tunnel so nothing is exposed to the network:

```sh
cd python-backend
docker compose -f compose.yaml -f compose.android-dev.yaml --env-file .env up -d --no-deps api
adb install -r ../android-client/app/build/outputs/apk/debug/app-debug.apk
adb reverse tcp:8000 tcp:8000
adb reverse tcp:9000 tcp:9000
```

Open **Account**, scroll down, and tap **Use dev account (skip sign-in)**. The same setup works for the emulator.

### Over Wi-Fi

Enable **Developer options → Wireless debugging** on the phone once, pairing it if `adb devices` stays empty:

```sh
adb pair <ip>:<pairing-port>    # port and code come from the phone's pairing dialog
```

Then, with no cable attached, run this from the repository root:

```sh
just device                     # finds the phone over mDNS, or switches a USB-attached one to TCP
just device 192.168.100.190:5555
```

It reuses a live connection first, otherwise discovers the phone over mDNS, otherwise switches a USB-attached phone to TCP and reads its Wi-Fi address. The tunnel belongs to `adb` on the phone, so the app reaches the laptop over Wi-Fi. It dies on phone reboot, `adb kill-server`, or a change of Wi-Fi network; rerun `just device`. The phone and laptop must share a network.
