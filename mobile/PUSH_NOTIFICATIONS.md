# Notifications on phones: what to supply

The app and the server are ready. Until the three things below are there, phones get no
notifications while the app is closed. Nothing breaks: staff still see everything in the
Notifications list of the app and under the bell on the web.

## 1. An Expo project (free account)

1. Make an account on https://expo.dev and, in the `mobile` folder, run
   `npx eas-cli login` and then `npx eas-cli init`.
2. This writes the project id into `app.json`, under `expo`:

   ```json
   "extra": { "eas": { "projectId": "the id Expo gives you" } }
   ```

Do not type an example there. The app ignores anything that is not a real id.

## 2. Android: a Firebase project (free)

1. On https://console.firebase.google.com make a project and add an Android app with the
   package name `com.hotelpms.mobile` (the one in `app.json`).
2. Download `google-services.json`, put it into the `mobile` folder and add to `app.json`,
   under `expo.android`: `"googleServicesFile": "./google-services.json"`.
3. In Firebase: Project settings, Service accounts, Generate new private key. Give that file
   to Expo with `npx eas-cli credentials` (Android, Google Service Account, FCM V1).
   Keep it secret: never put it into the project folder or into git.

## 3. iPhone: an Apple Developer account (paid, yearly)

Run `npx eas-cli credentials`, choose iOS, and let it make the push key (you sign in with the
Apple account).

## Then

1. Build and install the app again: `npx eas-cli build --platform android` (or `ios`). An app
   that is installed already does not change. Expo Go cannot receive notifications.
2. On the server, in `.env`: `PUSH_NOTIFICATIONS_ENABLED=True` (this is the default in
   production). Only if "Enhanced security for push notifications" is switched on at Expo, also
   `EXPO_ACCESS_TOKEN=` with a token from there. Restart the server, the Celery worker and
   Celery beat; the server must be able to reach `https://exp.host`.

## Try it

1. Sign in on a real phone and answer "Yes" when the app asks about notifications.
2. Close the app. On the web, give that person a housekeeping task.
3. The phone shows "New housekeeping task for you". A tap opens the task.

If nothing comes: is the person's own choice on (app: Profile, Notification
preferences; web: Settings, Notification preferences)? Are
notifications allowed for the app in the phone's settings? Does the Celery worker run? In the
Django admin, "Notifications" shows for each one whether it was sent to the phone.

The text on the locked screen never contains names of guests, rooms or prices. It says only
what kind of message it is; the details are read in the app after signing in.
