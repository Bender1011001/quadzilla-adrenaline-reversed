# Alternate axis, stretch lookup and optional timer clamp

This pass adds **265 complete original `0x50F0` calls** on the exact
32,000-byte V2.8.4HF image, SHA-256
`1ae519ba6194e8f7bdaaa94333a83a9e6fda3b0563f87f7d48383b37288c1780`.
The [artifact](../audit/data/control_axis_clamps.json) records actual axis
intermediates, original stretch-helper arguments/results, lookup addresses,
clamp events and timer calls/writes. No function result is stubbed.

## Alternate axis and conditional bound

At `0x51CA`, let T be the already limited R2, D the byte at `0x200589`, and
K the byte at `0x20058D`. Instructions `0x51CA..0x51FE` compute:

```text
axis = 19                                      if T > D + K
     = 0                                       if T < K
     = floor(19*T/D) - floor(19*K/D)           otherwise, D != 0
     = 0                                       otherwise, D == 0
```

The last branch follows the original unsigned/signed runtime helpers' zero
quotient policy. The subtraction uses an unsigned division for T and signed
division for K; K is a byte, so its product 19*K is nonnegative and both
quotients follow the floors shown. Inputs and arithmetic are checked at the
actual intermediate boundary and before the following history store.

With stable input values and an intact frame, the prior byte-plus-one limiter
ensures T <= 256. D/K <= 255, so neither multiply nor D+K overflows. In the
middle branch with D > 0, `0 <= T-K <= D`; therefore the difference of floors
is in 0..19. With D == 0, admission to that branch requires T == K and both
runtime quotients are zero. The two outer branches directly return 0 or 19.
This is a conditional instruction-level bound, not a global asynchronous-writer
proof or an assumption that all input configurations are admitted by handlers.

The main matrix is 250 calls: D/K/source bytes in 0/1/10/100/255 and old
history `0x20042B` in 0/255. One extra case supplies source 255 plus word
offset 1, old history 255, D=255 and K=1. Actual T is **256**, axis is 19,
and the original byte history store narrows T to **0**. That narrowing is
documented as observed arithmetic; its later service-history consequences
are not established by this single call.

## Original stretch consumer

Each call also checks `0x4A94` against the existing
[stretch arithmetic model](../tools/model_stretch_arithmetic.py), using actual
entry arguments and fields. If its gated table read executes, the address
must equal `0x200190 + 13*row + column`. In this suite row is 0..19 and column
0..12; all observed reads remain in the initialized 260-byte stretch window.
No table bytes are overwritten by the harness. Signed-byte loading, staged
division rounding and wrapped products remain part of the model comparison.
Those sampled argument bounds do not exclude other indirect/corrupted calls.

## Directed optional timer clamp

Fourteen cases vary requested stretch over 409, 410, 411, 2729, 2730, 2731
and 5000, each with synthetic TC0 `CLKSTA` clear/set. Capture is 3200,
percent word 100, selector 10, minimum byte 100 and optional enable
`0x2006EC=1`. Original stretch-helper results equal the requested values
in this fixture; original subsequent gates reach the optional clamp.

| Input R6 | Clamped R6 | Timer argument `24*R6+3` |
|---:|---:|---:|
| 409 | 410 | 9843 |
| 410 | 410 | 9843 |
| 411 | 411 | 9867 |
| 2729 | 2729 | 65499 |
| 2730 | 2730 | 65523 |
| 2731 | 2730 | 65523 |
| 5000 | 2730 | 65523 |

The original timer helper receives the same computed argument in each clock
pair. It writes RC only with `CLKSTA` clear. Original helper arguments and
actual writes are checked separately. This tests software admission against
plain-memory status, not measured pulses, timer frequency or peripheral effects.
The clamp is conditional on earlier gates and enable; it is not a universal
bound on all timer requests.

## Admission from ordinary settings and captured RPM

In the exact image, byte `0x9DD4` initializes the extra clamp enable at
`0x2006EC` to zero. The store-context census identifies the startup copy
at `0x853C` as the only scoped writer with an overlapping destination.
That copy site also implements the 44-byte configuration restore from
`0x10FF00`. This gives startup an alternate source for the enable. The
reviewed app handlers do not establish a setting for the byte. The saved
block is outside the supplied image, so its installed value and origin
remain open. [Store context](STORE_CONTEXT_COVERAGE.md) · [Configuration restore](CONFIG_CHANGE_PERSISTENCE_REVIEW.md)

Eight original-byte schedules apply normal iQuad updates for AIDs 15, 9,
85, 104 and 110, then admit one original RXB0 RPM record and one RXB1 pedal
record through the original capture path. Two combinations of AID 85 and
pedal data give stretch values 13 and 308 after the normal calculation.
Across the eight schedules the original idle-timer helper at `0x6FA0`
writes 48 RC values at `0x6FA6`.

| Clamp flag after startup | Captured RPM word | Final stretch for the two input combinations | RC values |
| ---: | ---: | --- | --- |
| 0, from the image or accepted block | 3,200 | 13 and 308 | 315 and 7,395 |
| 1, from the supplied accepted block | 3,199 | 13 and 308 | 315 and 7,395 |
| 1, from the supplied accepted block | 3,200 | 410 for both | 9,843 for both |

Under the scoped writers, the initialized stretch table at `0x200190`
has 260 entries in 0–100. Its byte values stay unchanged across the replay.
The known capture producer gives 0–100, and the AID 110 handler caps the
minimum at 50. Replacing a table entry with `floor(minimum * capture / 100)`
therefore still gives at most 100. When the gate percentage scales that
value, its numerator factor is no larger than its divisor. The ramp is
also at most 100. With AID 85 and the known defaults capped at 2,200,
these products fit the firmware's 32-bit arithmetic, and the successive
divisions keep applied stretch at or below 2,200. The known backdown is
0–80 and only subtracts from that result. The 2,730 upper clamp cannot
bind under those premises. The lower clamp can still raise an admitted
nonzero request, as the original-code cases show.

The scoped writer census also checks all 65 aligned words in the stretch
table and the ordinary in-table staging footprint. The general staging
cursor, alternate writers or remap, interrupt ordering and real timer
status remain outside this bound. The replay supplies a stable idle TC0
status and the startup wait release. Installed waveforms and pump behavior
remain unmeasured. A fresh Binary Ninja decode covers 126 starts in the
stretch, clamp and timer slices. It agrees with the byte-verified IDA
export by span, including two constant-load pairs folded by IDA.
[Replay and writer evidence](../audit/data/pump_stretch_admission.json) · [AID limits](REMAINING_AID_UPDATE_REVIEW.md#scalar-clamp-and-echo-contracts) · [Captured-percent producer](CAPTURE_PERCENT_CONTROL_REVIEW.md)

## Two comparisons use the RPM Limit setting

The standard V2 Dodge profile labels AID 104 **RPM Limit**. The original
handler stores 3,200–3,700 in `0x200594`. The original control cycle reads
it in two places. The CAN-fuel calculation requires captured RPM to be
strictly below the limit to add its upper-range term. The pump timer path
allows equality, then requires the timer clock status to be clear before
it writes RC. [CAN-fuel calculation](CAPTURE_SCALAR_REVIEW.md#indexed-selection-and-arithmetic) · [Pump gate](MAIN_CONTROL_STRUCTURE_REVIEW.md#derate-clamp-and-timer-write-slice)

Eight original-byte replays apply AID 104 through the completed receive
path and source RPM from the original capture parser. At the configured
3,200 RPM limit, the calculated CAN-fuel word and TC0 writes follow this
sequence under matched supplied pedal and setting values.

| Captured RPM | Calculated fuel word | New TC0 RC write with clock idle |
| ---: | ---: | ---: |
| 3,199 | 3,981 | 5,379 |
| 3,200 | 1,818 | 5,379 |
| 3,201 | 1,818 | none |

At equality with TC0 clock status running, the routine reaches the timer
helper, retains the previous RC and clears the trigger-admission byte.
A repeat near the 3,700 endpoint gives the same branch split. At 3,201,
changing the configured limit from 3,200 to 3,700 changes both outcomes.
The recorded fuel word can feed the separate CAN output routine. Actual
transmission, ECM interpretation, pump response and a physical RPM limit
remain unmeasured. [RPM gate replay](../audit/data/rpm_limit_gates.json) · [CAN output path](CAPTURE_SIGNAL_FLOW_REVIEW.md#what-goes-back-toward-the-truck)

```sh
uv run --with unicorn==2.1.4 python audit/tools/emulate_rpm_limit_gates.py firmware_v2.8.4HF.bin --output audit/data/rpm_limit_gates.json --json
```

## Coverage and remaining full-analysis requirements

All 19 previously unvisited main starts execute. Union across the initial
scalar, retention, idle, reinitialization, full-response and this suite reaches
**574/574 main-control instruction starts**. There are no unvisited starts in
that union. This milestone is instruction coverage, **not exhaustive paths,
branches, numeric states, asynchronous interleavings or firmware completion**.

Shared/global writer constraints, full parameter-to-output admission, numeric
status and nonfinite-source accounts, other subsystem integration and final
architecture/reference consolidation remain required. The full goal is active.

```sh
python audit/tools/emulate_control_axis_clamps.py firmware_v2.8.4HF.bin --output audit/data/control_axis_clamps.json
uv run --with unicorn==2.1.4 python audit/tools/emulate_pump_stretch_admission.py firmware_v2.8.4HF.bin --output audit/data/pump_stretch_admission.json --json
python -m unittest discover -s tests -t .
```

No device traffic, flashing or engine-setting change was performed.
