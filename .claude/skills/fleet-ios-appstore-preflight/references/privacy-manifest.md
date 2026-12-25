<!-- vendored from fleet v9.0.0 (plugins/fleet/skills/ios-appstore-preflight/references/privacy-manifest.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change -->
# Privacy manifests and required-reason APIs

From Apple's documentation as read on 2026-12-24: "Describing use of required reason API", "Adding a privacy manifest to your app or third-party SDK", `NSPrivacyAccessedAPIType` and `NSPrivacyAccessedAPITypeReasons`. Apple changes the list from time to time: read those pages before you report a reason as right or wrong.

## Which bundles need one

Each executable or dynamic library that uses a required-reason API needs a `PrivacyInfo.xcprivacy` that reports it in the bundle that holds it. So the app and each extension are looked at on their own: the app's manifest doesn't cover its widget's code. An SDK reports its own use in its own manifest; the app's manifest covers the app's own code.

## Find the uses

For each shipping target, over its own `sources` (here the app's, with the tests left out):

```sh
git grep -nE 'UserDefaults|@AppStorage|creationDate|[mM]odificationDate|getattrlist|[fl]?stat(at)?\(|systemUptime|mach_absolute_time|volume(Available|Total)Capacity|systemFreeSize|systemSize|f?statv?fs|activeInputModes' -- 'ios/*.swift' 'ios/*.m' 'ios/*.mm' ':!ios/Tests'
```

Read each hit: `creationDate` on a photo asset, or a function of the app's own that happens to be called `stat`, isn't one of Apple's. A test's use doesn't ship.

| Category (`NSPrivacyAccessedAPICategory…`) | APIs | Reasons an app can give |
| --- | --- | --- |
| `UserDefaults` | `UserDefaults`, and `@AppStorage`, which stores in it | `CA92.1` read and written only by the app itself; `1C8F.1` shared inside its App Group (`UserDefaults(suiteName:)`); `AC6B.1` managed configuration (MDM) |
| `FileTimestamp` | `creationDate`, `modificationDate`, `fileModificationDate`, `contentModificationDateKey`, `creationDateKey`, `stat`, `fstat`, `fstatat`, `lstat`, `getattrlist` and its variants | `C617.1` files in the app's, its App Group's or its CloudKit container; `3B52.1` files the person gave access to; `DDA9.1` shown to the person |
| `SystemBootTime` | `systemUptime`, `mach_absolute_time()` | `35F9.1` time elapsed between events in the app, and timers; `8FFB.1` absolute times of events in the app; `3D61.1` in a bug report the person chooses to send |
| `DiskSpace` | `volumeAvailableCapacityKey` and its variants, `volumeTotalCapacityKey`, `systemFreeSize`, `systemSize`, `statfs`, `statvfs`, `fstatfs`, `fstatvfs`, `getattrlist` and its variants | `E174.1` is there room to write, or is it low enough to delete files; `85F4.1` shown to the person; `7D9E.1` in a bug report the person chooses to send; `B728.1` health research apps |
| `ActiveKeyboards` | `activeInputModes` | `54BD.1` to show the right interface for the keyboard; `3EC4.1` custom keyboard apps |

`C56D.1` and `0A2A.1` are for third-party SDKs only. A reason limits the use as well as naming it: most forbid sending the value, or anything derived from it, off the device. So a reason that doesn't match what the code does is a finding too, as is a declared category nothing uses any more.

## Is it in the bundle

- The file is named exactly `PrivacyInfo.xcprivacy` and ends up at the root of the app's (or extension's) bundle.
- With XcodeGen, a file in a folder the target lists under `sources` is copied as a resource, unless `excludes` leaves it out; a folder listed with `type: folder` keeps its own directory in the bundle, so a manifest inside it is not at the root. XcodeGen 2.40.0 didn't copy the file at all (2.40.1 put that back); an entry of its own with `buildPhase: resources` works with any version. A manifest in a folder several targets share goes into each, and must then be true for each.
- An invalid manifest is refused as well: only Apple's keys and values. It parses as a property list, and each entry of `NSPrivacyAccessedAPITypes` has exactly the two keys below.
- The tree can't show that the file reached the build. Say so unless a workflow step looks for it in the built app.

## What the fix looks like

For an app whose only use is `UserDefaults` for its own settings, the top-level dictionary holds:

```xml
<key>NSPrivacyAccessedAPITypes</key>
<array>
	<dict>
		<key>NSPrivacyAccessedAPIType</key>
		<string>NSPrivacyAccessedAPICategoryUserDefaults</string>
		<key>NSPrivacyAccessedAPITypeReasons</key>
		<array>
			<string>CA92.1</string>
		</array>
	</dict>
</array>
```

`NSPrivacyTracking`, `NSPrivacyTrackingDomains` and `NSPrivacyCollectedDataTypes` describe tracking and the data the app collects. Apple counts data as collected when it leaves the device and can be read by the developer or a partner for longer than answering the request takes; whether that is so for this app, and matches the privacy answers in App Store Connect, is the owner's to say. Leave it as a question in the report rather than filling in "none".
