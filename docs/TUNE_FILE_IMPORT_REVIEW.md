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

For example, **Drive Train Info** in Settings sends transmission and axle
selectors and tire circumference through AID 226. The standard profile
keeps it outside Custom Tuning. Its app encoding and firmware effect have
a separate trace. [Drive Train Info setting](DRIVETRAIN_SCORE_REVIEW.md#what-the-iquad-circumference-setting-actually-sends)

Selecting the built-in **Default Profile** takes its own branch in `activateTuningProfile`. It issues the fixed factory-default request using AID 24, independently of any imported settings. The firmware routes that request to its default initializer. [Firmware initializer review](REMAINING_AID_UPDATE_REVIEW.md#aid-24-default-initializer-trigger)

## Where the other values come from

When the connection reports `STATE_SOCKETS_ALIVE`, the Android handler
starts `initializeSettingsTask`. Its `MainActivity.initSettings` waits three
seconds, checks for `STATE_CONNECTED`, then walks the active vehicle's
Settings list before calling `activateTuningProfile`. Each Settings write
reads Android's `iQuadCurrentAidSettings` preferences. The tune activation
that follows reads the saved tune's own map. The loop checks cancellation
and connection state, and stops if it encounters AID 105. The standard
V2 Dodge Settings list has seven entries and does not include AID 105.

| App source for the standard V2 Dodge profile | Non-default firmware handlers it covers |
| --- | --- |
| Imported Custom Tuning values | 43 profile IDs eligible when present in that tune |
| Separate Settings preferences | 81, 146, 150, 152, 153, 154, 226 |
| Dashboard Power Level control | 9 through `MainActivity.changePowerLevel` |
| Built-in Default Profile | 24 through the fixed request |
| No identified write source in the reviewed profile and app paths | 10, 64, 80, 82, 151 |

This explains how settings such as warmup, defuel and tire circumference
can be sent during connection setup even if they are absent from an
imported tune. The values come from the user's separate Settings preferences
or the app's fallbacks. The scope is the Android build and profile identified
below. Individual delivery and installed values remain unverified.
[Standard profile](../vehicles/vehicle_v2_dodge9802.json) · [Settings formatter example](DRIVETRAIN_SCORE_REVIEW.md#what-the-iquad-circumference-setting-actually-sends)

## What happens to numbers in a saved tune

The editor passes the profile limits to `EditAttributeActivity`. Its save
button checks the entered value against both bounds. Tune activation reads
each saved string and formats it directly. In the standard V2 Dodge profile
all 43 Custom Tuning entries select formatter 0. `QuadAttribute.loadAttributes`
passes its numeric factor to `AVNumberFormatter`, which divides the input
by that factor after subtracting the offset, then truncates to an integer.
The input string parses as binary64 and the factor is stored as binary32.

For AIDs 17, 59, 61 and 137–141, the profile factor is 0.1. Its binary32
representation is slightly greater than 0.1. All **1,520 positive one-decimal
values** across those eight declared ranges encode one raw unit below the
displayed value. Zero encodes zero. A standalone Java check confirms the
same result for every input. Original firmware replays confirm `0.1` for
AID 17 encodes zero and reads back zero, while a `10.0` AID 137 timing entry
encodes 99 and initializes a scaled working value of 1,267. The exact raw
100 comparison produces 1,280. Those are local firmware units.

The firmware also applies its own limits. Original completed-buffer cases
accept 1,000 for **Maximum Fuel Stretch** (AID 85), whose editor minimum is
1,200. AID 15 takes the editor's upper endpoint of 15 and stores 14. AID 111
takes the editor's lower endpoint of zero and stores one. These observations
describe the values held and echoed by V2.8.4HF. Actual engine timing and
pump behavior remain unmeasured.
[Formatter and firmware evidence](../audit/data/iquad_tune_numbers.json) · [Handler limits](REMAINING_AID_UPDATE_REVIEW.md#scalar-clamp-and-echo-contracts)

## Firmware handlers outside the normal Custom Tuning list

Of the IDs absent from the standard V2 Dodge profile, AID 24 appears in older profiles as Reset Factory Defaults. The other five IDs are absent from all 14 profiles in this repository. [AID dispatch audit](../audit/data/aid_validation_dispatch.json) · [Profile reference](AID_REFERENCE.md)

| Unlisted AID | What the V2.8.4HF evidence establishes |
| --- | --- |
| 10 | Updates the byte added to the channel-4 ADC lookup result. The physical sensor and units are unresolved. [ADC conversion](ADC_PIPELINE_REVIEW.md) |
| 64 | Updates a configuration byte and clears two accumulators on a change. A response calculation uses those accumulators in a ratio. [Handler](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Response calculation](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md) |
| 80 and 82 | Each updates two configuration bytes. The startup response mirror includes the block containing those bytes. [Handlers](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Startup mirror](INITIAL_STATE_CONFIG_REVIEW.md) |
| 151 | Updates a byte and a 16-bit configuration field. The startup response mirror reads both. Their intended external meaning remains open. [Handler](COMPOUND_AID_UPDATE_REVIEW.md#handler-contracts-and-storage) · [Response mirror](INITIAL_STATE_CONFIG_REVIEW.md#confirmed-local-aid-151-response-mismatch) |

The QZTEST profile’s two additional IDs relative to standard V2 Dodge are AID 145 (AVG MPG reset) under Settings and AID 181 (Average MPG) under Sensors. Both take the default firmware update path in this image. The V2 4K profile lists AIDs 142 and 143 under Custom Tuning. Both also take the default update path in this exact image. Behavior in a different firmware build remains outside this result. [QZTEST profile](../vehicles/vehicle_qztest.json) · [V2 4K profile](../vehicles/vehicle_v2_dodge9802_4k.json) · [Dispatch audit](../audit/data/aid_validation_dispatch.json)

## Working values and readback for the five unlisted IDs

Five offline runs supply complete frames to the module's original receive
path and then call its original response reader. Each setting changes its
working fields. The corresponding response bytes retain the startup value
in all five runs. The scoped response-store audit points to startup zero
fill and the startup response mirror. These cases supply the frames in
memory. The normal imported-tune activation path still selects AIDs from
the vehicle profile.

| ID | Working effect in the replay | Response evidence |
| ---: | --- | --- |
| 10 | Increases the AD4 sample by 20 beginning with the next ADC pass. The average used for AID 75 EGT goes from 1,305 to 1,325 after 32 gated updates at the supplied fixed ADC code. | AID 10 stays at its startup byte. ADC polling precedes setting ingest, so the first new sample is on the following cycle. |
| 64 | Clears the two seeded accumulators. With the prior finite ratio at 3, the original AID 181 reader returns 0 after the update. | AID 64 stays at its startup byte. The QZTEST profile labels AID 181 **Average MPG**. |
| 80 and 82 | Replace each pair of working bytes. | Both pairs retain their startup responses. A later control consumer remains unconfirmed. |
| 151 | Updates one byte and a halfword in working storage. | The response retains the startup bytes. The separate startup mirror review also documents a byte overwrite. |

The AD4 samples and averaging gates are supplied. The AID 181 example uses
seeded finite accumulator inputs. The results establish local software
effects and readback behavior under those conditions. Sensor calibration,
installed flash contents and other response writers need separate evidence.
[Original receive and readback evidence](../audit/data/hidden_setting_readbacks.json) · [Startup mirror](INITIAL_STATE_CONFIG_REVIEW.md)

## Where the firmware uses these values

The ADC reads AID 10's working byte on each AD4 conversion. In a separate
replay, changing only that setting moved the filtered average from equal
to the EGT cooldown target to one count above it. The firmware cleared
PA24 in the first run and kept it commanded on in the second. AID 64's
working byte has an update comparison and a startup mirror reader. Its
demonstrated downstream effect comes from the handler clearing the two
accumulators, which the AID 181 calculation reads. [Cooldown replay](TURBO_TIMER_STATE_REVIEW.md#when-the-unlisted-ad4-offset-changes-cooldown)

For AIDs 80, 82 and 151, the identified working-field reads compare the old
and new values during the update or copy the value into startup readback.
The same analysis finds the boost and EGT backdown reads from neighboring
AIDs 81 and 150. It checks 1,038 Thumb data-read sites and resolves seven
additional matching reads using the ordinary AID dispatcher frame. The
broad pass still leaves 150 address contexts unresolved, includes only
literal loads in ARM, and records two direct calls to the byte-copy helper.
Their recorded sources are the startup image data and the off-image saved
block. Further consumers of AIDs 80, 82 and 151 remain unconfirmed.
[Reader evidence](../audit/data/hidden_setting_readers.json) · [Backdown](BACKDOWN_STRETCH_REVIEW.md#two-backdown-candidates-at-0x499c)

## Check the evidence offline

The Android package reports `com.quadzillapower.iQuad`, version name `2.1.0`, version code `80`. The inspected APK has SHA-256 `aaa74676736ed016e3f698893b7cfa926b247ae2070a6eab4d57e9d03b6da54a`. Firmware evidence uses the separate V2.8.4HF image identified on the [start page](../README.md).

Run Apktool 2.12.1 with your own matching APK and a new output directory. The named methods are under `smali/com/quadzillapower/iQuad/`, with the vehicle and tune model classes under `vehicle/`.

```sh
aapt dump badging iquad-2.1.0.apk
apktool d -r iquad-2.1.0.apk -o iquad-2.1.0-decoded
python tools/aid_lookup.py 10
python tools/aid_lookup.py 85 --json
python tools/aid_lookup.py --app-sources --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_hidden_setting_readbacks.py firmware_v2.8.4HF.bin --output audit/data/hidden_setting_readbacks.json --json
uv run --with unicorn==2.1.4 python audit/tools/emulate_iquad_tune_numbers.py firmware_v2.8.4HF.bin --output audit/data/iquad_tune_numbers.json --json
python audit/tools/audit_capture_field_readers.py firmware_v2.8.4HF.bin --hidden-settings --output audit/data/hidden_setting_readers.json --json
```

The APK was inspected statically. The firmware handler evidence comes from instruction traces and controlled original-byte execution. No tune was imported, sent or applied during this review. Other iQuad versions and physical delivery remain unverified.
