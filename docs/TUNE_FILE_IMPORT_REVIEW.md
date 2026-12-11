# What iQuad sends from an imported tune

In the reviewed iQuad Android 2.1.0 build, the app can store an extra ID from an imported tune file. When it activates the tune, it selects IDs from the active vehicle’s Custom Tuning list. An ID outside that list does not reach the module through normal tune activation.

## What happens to the file

| Step | What the app does | Bytecode location |
| --- | --- | --- |
| Import | Reads the selected file as text and opens the tune naming screen. | `CustomTuningActivity.importProfileUri` and `NewTuningProfileNameActivity.onCreate` |
| Parse and save | Reads the JSON settings map without consulting vehicle AIDs. The naming screen serializes the map, and the import result saves it to local tune preferences. | `TuningProfile(String)`, `VehicleDataSource.parseJSONObject`, `NewTuningProfileNameActivity$1.onClick`, and `CustomTuningActivity.onActivityResult` |
| List saved tunes | Compares the tune’s vehicle name with the current vehicle name. | `CustomTuningActivity.refreshTheListOfProfiles` |
| Make the edit list | Uses the current vehicle’s tuning groups. The grouped editor uses those groups’ items. | `EditTuningProfileActivity.onCreate`, `EditEqualizerGroupActivity.onCreate`, and `Vehicle.getTuningGroups` |
| Activate | Iterates the active vehicle’s tuning items. For each one, it looks up the saved value by AID, formats it with that item’s formatter, and passes the item’s AID and value to the normal app service. | `MainActivity.activateTuningProfile`, `Vehicle.getTuningItems`, and `BluetoothChatService.setAID` |

The selected vehicle profile supplies the tuning list and the formatters. The imported file supplies values. The same vehicle tuning groups drive the edit screen and the activation list. A value from another profile, or an AID used on a separate Settings screen, still needs a declaration in the selected vehicle’s tuning list to go out through this path. [Standard V2 Dodge profile](../vehicles/vehicle_v2_dodge9802.json)

Selecting the built-in **Default Profile** takes its own branch in `activateTuningProfile`. It issues the fixed factory-default request using AID 24, independently of any imported settings. The firmware routes that request to its default initializer. [Firmware initializer review](REMAINING_AID_UPDATE_REVIEW.md#aid-24-default-initializer-trigger)

## Firmware handlers outside the normal Custom Tuning list

The standard V2 Dodge Custom Tuning section lists 43 IDs. The V2.8.4HF application has 57 reviewed non-default update handlers. Of the other 14 handlers, eight IDs are declared elsewhere in the standard profile and six are absent from that profile entirely. One of those six, AID 24, appears in older profiles as Reset Factory Defaults. Five are absent from all 14 profiles in this repository. [AID dispatch audit](../audit/data/aid_validation_dispatch.json) · [Profile reference](AID_REFERENCE.md)

| Unlisted AID | What the V2.8.4HF evidence establishes |
| --- | --- |
| 10 | Updates the byte added to the channel-4 ADC lookup result. The physical sensor and units are unresolved. [ADC conversion](ADC_PIPELINE_REVIEW.md) |
| 64 | Updates a configuration byte and clears two accumulators on a change. A response calculation uses those accumulators in a ratio. [Handler](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Response calculation](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md) |
| 80 and 82 | Each updates two configuration bytes. The startup response mirror includes the block containing those bytes. [Handlers](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Startup mirror](INITIAL_STATE_CONFIG_REVIEW.md) |
| 151 | Updates a byte and a 16-bit configuration field. The startup response mirror reads both. Their intended external meaning remains open. [Handler](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Response mirror](INITIAL_STATE_CONFIG_REVIEW.md#confirmed-local-aid-151-response-mismatch) |

The QZTEST profile’s two additional IDs relative to standard V2 Dodge are AID 145 (AVG MPG reset) under Settings and AID 181 (Average MPG) under Sensors. Both take the default firmware update path in this image. The V2 4K profile lists AIDs 142 and 143 under Custom Tuning. Both also take the default update path in this exact image. Behavior in a different firmware build remains outside this result. [QZTEST profile](../vehicles/vehicle_qztest.json) · [V2 4K profile](../vehicles/vehicle_v2_dodge9802_4k.json) · [Dispatch audit](../audit/data/aid_validation_dispatch.json)

## Check the evidence offline

The Android package reports `com.quadzillapower.iQuad`, version name `2.1.0`, version code `80`. The inspected APK has SHA-256 `aaa74676736ed016e3f698893b7cfa926b247ae2070a6eab4d57e9d03b6da54a`. Firmware evidence uses the separate V2.8.4HF image identified on the [start page](../README.md).

Run Apktool 2.12.1 with your own matching APK and a new output directory. The named methods are under `smali/com/quadzillapower/iQuad/`, with the vehicle and tune model classes under `vehicle/`.

```sh
aapt dump badging iquad-2.1.0.apk
apktool d -r iquad-2.1.0.apk -o iquad-2.1.0-decoded
python tools/aid_lookup.py 10
python tools/aid_lookup.py 85 --json
```

The APK was inspected statically. The firmware handler evidence comes from instruction traces and controlled original-byte execution. No tune was imported, sent or applied during this review. Other iQuad versions and physical delivery remain unverified.
