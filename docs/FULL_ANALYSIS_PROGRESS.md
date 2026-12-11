# Full firmware analysis: live coverage and unresolved work

The full offline analysis is **incomplete**. This ledger records coverage and
remaining obligations. The original 145-entry catalog is the starting inventory.
See the [research guide](INDEX.md) for the cycle overview and reviews by topic.

Update: the [startup/persistence review](STARTUP_PERSISTENCE_REVIEW.md) and
[soft float review](SOFT_FLOAT_REVIEW.md) adjudicate twelve additional source
entries, for at least 157 supported starts. Three callable numeric routines
have no identified incoming image call and are not claimed reachable in service.
The original 145-start catalog is retained as the baseline; its semantic coverage
now stands at 145 roles with no unlabeled baseline entries after the
[final baseline-entry review](FINAL_BASELINE_ENTRIES_REVIEW.md). The
new entries and aliases are recorded separately in
`audit/data/entry_adjudications.json`. Neither inventory is claimed exhaustive.
Use `python tools/entry_lookup.py ADDRESS --json` to query one recorded
source entry or executable SRAM alias. The result links the documented role
and covering bytes to the audited direct transfers and existing contracts.
All 157 recorded source entries now have structured inputs, outputs,
side effects, confidence and limits, with caller and callee evidence or a
link to the supporting trace. Run `python tools/entry_lookup.py --coverage --json`
for the machine-readable totals. The underlying evidence is bounded by
each entry's local assumptions, including the scope of the direct transfer
inventory and the input or peripheral conditions used in replays.
The empty baseline semantic queue does not close the full analysis. The
[residual code audit](RESIDUAL_CODE_ADJUDICATION.md) and
[PC-literal audit](PC_LITERAL_POOL_REVIEW.md) give every image byte a supported
classification. Additional entry discovery, complete semantic contracts,
global writer/consumer paths and subsystem integration remain open.

The [execution-discovery review](EXECUTION_DISCOVERY_REVIEW.md) reconciles
354 raw direct-call sites, 1,114 direct branches and 48 code-address data
windows, including relocated source aliases. It establishes no new independent
entry; 157 remains a supported minimum. The subsequent
[indirect-transfer audit](INDIRECT_TRANSFER_PROVENANCE.md) classifies the local
register sources of all 203 `BX` sites and six other computed PC writes.
Programmable AIC values, frame integrity, synthesized/mutated pointers and
the retained data windows remain part of the entry-discovery work.

The [AIC installation review](AIC_VECTOR_INSTALLATION_REVIEW.md) composes seven
selected setup pieces across 16 synthetic cases. It establishes their vector
write set and the untouched slot-31 boundary, with a complete-startup and
exhaustive-writer claim explicitly excluded. The
[ARM exception replay](ARM_EXCEPTION_FRAME_REVIEW.md) then follows the
original reset through the first dispatcher and executes ten isolated
exception-frame cases against the installed vector slots. It verifies six
ordinary IRQ returns and two spurious returns. The startup unmask takes
effect before the final supervisor SP is installed. Actual interrupt
admission and priority nesting stay open. The [TC2 startup-wait replay](TC2_CALLBACK_REVIEW.md#which-callback-releases-startup)
composes the same reset and wrapper with the original interrupt handler.
The 502nd supplied TC2 callback writes the startup-ready byte; a 501-call
comparison remains in the wait loop. Real callback cadence is unmeasured.
The [AIC writer query](AIC_VECTOR_INSTALLATION_REVIEW.md#writers-after-startup)
joins the source-vector registers to the recorded store contexts and the
ordinary setup callers. The [SPI reinitialization replay](SPI_INITIALIZATION_REVIEW.md#what-happens-when-spi-stays-unready-after-a-key-state-change)
follows the state-0 call through original IRQ delivery, timeout and a reset
request before USART setup. It establishes the result at 3,002 supplied
TC2 arrivals on that schedule. Other pending-source orders and physical reset
behavior remain open.
The [USART turnaround replay](OUTGOING_STATE_REVIEW.md#a-normal-request-through-transmit-readiness)
uses the same wrapper to connect ordinary request intake, the scheduled
response, ENDTX and the following send. The second response waits on
102 TC2 callbacks under the supplied transmit-enabled status. Without
that status the resumed scheduler remains blocked in the tested case.

The [SPI-template provenance review](SPI_TEMPLATE_PROVENANCE_REVIEW.md) gives
two retained code-address byte windows an established overlapping SPI-data
interpretation. Six original-byte cases verify selected transmit descriptor
boundaries and blocked admission. It adds no source entries or instruction
bytes and does not close exhaustive writer/consumer provenance.

The [scalar telemetry arithmetic review](SCALAR_TELEMETRY_REVIEW.md) now adds
a complete local 32-bit calculation account and 10,312 original helper calls,
each followed by the original caller cap/floor/store slice. All 349 helper
starts are visited with zero model differences. It corrects the incoming
R0/R2 interpretation and signed lower-floor account; upstream writer bounds,
complete caller execution and physical meaning remain open.

The [complete-control integration review](CONTROL_SCALAR_INTEGRATION_REVIEW.md)
executes 325 original `0x50F0` calls, checking scalar inputs/results, both
table extents, the actual caller store, timer admission and periodic backdown
dispatch. It visits 495/574 main starts and explicitly retains 79 unvisited
starts. Scalar axes are bounded to 0..19 under intact-frame/stable-input
assumptions; a duplicated source-word load leaves an asynchronous-writer
condition open. Full response contracts and remaining branch states are pending.

The [control-response arithmetic review](CONTROL_RESPONSE_ARITHMETIC_REVIEW.md)
adds exact integer/float/filter accounts for `0x53A2..0x55A6`, with 1,072
matching slice executions and all 196 starts visited. Two consecutive complete
control calls demonstrate retained `0x200BC2/BC3` dependencies. NaN source
paths, numeric status effects, physical units and global writer bounds remain
open, along with the other unexercised main-control branches.

The [truck signal review](CAPTURE_SIGNAL_FLOW_REVIEW.md) links seven request
PGNs to receive comparisons, inventories the other two RXB1 matches and
three RXB0 stores, and joins 12 response AIDs to capture evidence. In 24
composed original-byte cases, CAN speed, pedal and RPM reach readback and
the current speed reaches the ratio scorer. Two earlier consumers can read
the retained speed response. Three other cases verify the corrected
timing-word writer order and the latch-gated replacement. Installed
sender, receiver, pin routing and physical behavior
remain open. See the [truck integration notes](VEHICLE_INTEGRATION.md) for
the 2000 factory wiring evidence.
The [capture-field reader audit](CAPTURE_SIGNAL_FLOW_REVIEW.md#two-captured-values-with-no-identified-consumer)
checks 1,038 Thumb data reads, with 150 unresolved address contexts.
It finds the expected boost and intake-temperature consumers in adjacent
bytes and no fixed or finite-set read for the copied engine-load or
ambient-header values. Neither has an exact AID table pointer.
The [drivetrain readback replay](DRIVETRAIN_SCORE_REVIEW.md#why-the-lock-and-gear-readbacks-can-disagree)
joins the original SPI receive descriptors, captured RPM and speed, score
narrowing, TC2 expiry and the original AID reader. The lock byte changes
only after the foreground consumes the timer flag. A later speed record
can clear lock and update slip while retaining the previous gear code.
In two [ordinary AID 226 updates](DRIVETRAIN_SCORE_REVIEW.md#what-changes-first-after-a-tire-circumference-update),
the variable-width handler changes the coefficient before scoring. Speed
can retain the previous capture's conversion until a new record. The
120.9-inch case also reproduces a transient raw lock value of 3.

The [timer pin review](TIMER_PIN_SIGNAL_FLOW_REVIEW.md) resolves the MCU
side of the stretch waveform. It identifies the PA0 and PA15 hardware
outputs, the PA30 software trigger path, and the timing implied by the
timer registers under two provisional oscillator values. The
[rearm replay](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#how-the-trigger-is-rearmed)
runs the original PIO, TC0 and TC2 wrappers with supplied timer events.
Under those conditions TC0 completion starts the rearm counter, and
TC2 re-enables source 2 on the seventh callback. The board and harness
routes, real IRQ timing and pulse widths remain open.
The [nested-timer replay](TIMER_PIN_SIGNAL_FLOW_REVIEW.md#when-tc0-completes-during-a-tc2-callback)
uses the documented priorities and original exception wrappers. TC0's
preemption before or after TC2's reset and active checks changes the
remaining count to six or seven subsequent callbacks. Both schedules
restore their interrupted frames and acknowledge the inner IRQ first.

The [vehicle sensor review](VEHICLE_SENSOR_SOURCES_REVIEW.md) links four
analog channels to gauge responses, connects AD4 to EGT backdown, and
demonstrates why the AD3 selection byte affects both the boost lookup and
oil-pressure filtering. Eight original cycles check those source paths with
supplied ADC values. The [ADC scheduling replay](ADC_PIPELINE_REVIEW.md#when-the-rolling-averages-take-a-sample)
joins the original TC2 gate writes to five whole control cycles. After
the initial callback threshold, the next callback can rearm gates
that the foreground consumed. ADC conversion cadence, sensor wiring
and calibration remain open.

The [cooldown review](TURBO_TIMER_STATE_REVIEW.md) joins AID 152, the state
dispatcher, the TC2 counter and the PA24 commands. Fourteen bounded runs
cover entry, exit and expiry checks, including the independent CAN/status
latch. The [EGT ordering replay](TURBO_TIMER_STATE_REVIEW.md#which-egt-sample-can-keep-cooldown-active)
joins a completed AID 152 update, original CAN RPM capture, ADC average,
short expiry through the original IRQ wrapper and the PA24 commands. In
two otherwise matching schedules, processing the warmer ADC sample one
foreground iteration earlier changes the cooldown decision. The actual
ignition power path and fault on the reported V2.2 unit are unresolved.

The [warmup review](WARMUP_CONTROL_REVIEW.md) traces the `0x9DB7` byte
window to four initialized configuration fields. Eight original cycles
join ordinary AID 154 admission to the latch, power-level report, timing
source and TC0 write, alongside two startup mirror cases. The warmup ready
flag and the threshold captured by reset can outlive a setting change.
Other writer contexts and physical timing remain open.

The [execution-discovery review](EXECUTION_DISCOVERY_REVIEW.md#data-windows-that-resemble-code-pointers)
now accounts for all six compatible unaligned windows named in the direct
transfer scan. The final three trace to ECO response constants, signed scalar
cells and a copied flash helper's constants. Original code confirms the ECO
fallback, scalar read width and signedness, and conditional flash-register
writes in the emulator. These windows add zero execution entries.

The [startup-to-CAN replay](STARTUP_SCALAR_OUTPUT_REVIEW.md) follows 136
dispatcher iterations from the initialized image through ordinary tune
admission, completed captures and the original timing output code.
Under the supplied vector and peripheral states, changes to the scalar
table reach D4–D5 of the staged TXB2 payload. The no-update comparison
bypasses that lookup and produces the same timing-word sequence in both
startup cases. Installed startup state and CAN delivery remain open.

The [configuration-change review](CONFIG_CHANGE_PERSISTENCE_REVIEW.md)
traces the startup restore, direct flash-helper callers and PA28 branch.
Four startup replays show how an ordinary update stays in RAM through
the selected foreground reinitialization even after the flag is cleared.
The supplied startup configuration source is preserved. Its source outside
the application and other possible writer contexts remain open.

The [knot writer/consumer review](KNOT_UPDATE_CONSUMER_REVIEW.md) composes
306 update/control/readback sequences, including 1,224 whole control calls.
It establishes the normal knot-handler bound, in-place scaled-word reductions,
retention after a handler-driven mode change, and restoration by same-value
updates while raw readbacks remain unchanged. A scripted receive boundary and
stable state remain explicit; global writer exclusion is not claimed.

The [global store inventory](GLOBAL_STORE_INVENTORY_REVIEW.md) inventories
1,063 raw store sites over all 8,051 accepted starts and links the 15 indexed
forms to local contracts. Original-byte vector-path execution demonstrates
a conditional scratch alias into the scalar table's first 128 bytes, followed
by a controlled signed-cell read. Actual remap state, later restoration and
global target-set closure remain open; the initial 0..100 table contents are
not a whole-execution invariant by themselves.

The [startup table-lifetime review](STARTUP_TABLE_LIFETIME_REVIEW.md) follows
the original post-descriptor setup and first cycle in 16 ready-state cases,
plus two bounded waits. No sampled later setup or first-cycle path restores
the overwritten prefix. The first scalar call bypasses lookup in those
initial states; no first-cycle harmful consumption is inferred. Remap state,
later cycles and asynchronous writers remain open.

The [generic writer/alias admission review](GENERIC_WRITER_FOOTPRINT_REVIEW.md)
bounds the three identified direct copy/fill callers and all byte-AID resolved
staging extents, with 768 original walker calls. Three complete original
cycles establish AID-255 response-coefficient writes through valid CRC and
incomplete-width paths, plus a damaged-CRC negative control. Scalar and response
models confirm the controlled computational effects; physical delivery,
authentication and global writer exclusion remain unproven.

## Full-image baseline

The [store coverage ledger](STORE_CONTEXT_COVERAGE.md) now joins the 1,063
store sites to their current destination evidence. Across the dispatcher,
control/ADC, peripheral and buffer passes, 96 of the broad Thumb pass's 97
unresolved sites have scoped contracts. All 24 ARM/copied Thumb exclusions
also have separate contexts. The remaining staging site has an existing
resolved-value footprint and an open general binding. The comparison identifies
both the startup copy and the capture parser as writers to the same percent
word under their respective contexts. Queue count, frame, remap, alternate
entry and DMA limits remain explicit.

The [ordinary dispatcher-frame review](DISPATCHER_STORE_CONTEXT_REVIEW.md)
uses eighteen non-returning BL continuation edges, explicit helper contracts
and capped finite address joins to classify all 118 local stores: 104 fixed,
ten finite sets and four SP-relative. All 114 nonstack sites agree with earlier
handler observations. It supplies contextual contracts for 41 broad unresolved
sites without erasing their separate general-entry obligations or callee scope.

The [reviewed Thumb store-provenance pass](THUMB_STORE_PROVENANCE_REVIEW.md)
represents all 1,039 selected stores over 6,813 starts and 118 normal-entry roots,
including four previously bounded dispatches and eighteen typed parent-frame
transfers. It derives 805 conditional fixed addresses and 137 SP-relative stores,
retaining 97 unresolved sites and 24
excluded ARM/template stores. These are address obligations, not new defects;
entry, frame, pointer and callee conditions prevent global exclusion claims.

The [callback transitive store-address review](CALLBACK_TRANSITIVE_STORE_REVIEW.md)
accounts for nine fixed numeric wrappers and two flag helpers. The whole ARM
numeric-region superset has seven SP-relative stores and one fixed status-byte
store; its ordinary transfer graph stays inside reviewed code. Composed address
nonoverlap with P is conditional on pointer, register, frame and normal-entry
contracts. Numeric defects, DMA and unrelated global writers remain open.

The [local callback store-contract review](CALLBACK_STORE_CONTRACT_REVIEW.md)
accounts for all 114 stores across seven returning callback bodies, with 110
fixed destinations and four entry-SP-relative stores under explicit pointer,
callee-preservation and stack assumptions. All fixed sites agree with existing
observations. Twenty calls to eleven entries remain transitive obligations;
local nonoverlap with P does not close the asynchronous/global writer proof.

The [selected callback interleaving review](CONTROL_CALLBACK_INTERLEAVING_REVIEW.md)
pauses original control between repeated percent loads, executes original
callback bodies with a saved CPU context/separate synthetic stack, and resumes
with memory effects retained. All 33 cases preserve P and match scalar/response
models; TC2 numeric state changes demonstrably reach the response consumer.
ARM exception entry, all callback states and global writer exclusion remain open.

The [peripheral-pointer fixture review](PERIPHERAL_POINTER_FIXTURE_REVIEW.md)
corrects four transport harnesses to retain TC2's initialized `0x200728` base.
Original callback reads distinguish that slot from USART's direct status
address. All four prior artifacts reproduce unchanged after correction. This
removes an unused artificial pointer assumption before interrupt composition;
it does not close global pointer-writer or asynchronous-stability requirements.

The [capture-percent producer/control review](CAPTURE_PERCENT_CONTROL_REVIEW.md)
connects the known `0x2005F0` writer to 512 original cycles across all payload
byte values and two DLCs, plus six retained-value cycles. It establishes local
producer range and observed same-cycle ordering; retention and asynchronous
global writer exclusion remain separate. No entry/coverage completion follows.

The [alternate-axis and clamp review](CONTROL_AXIS_CLAMP_REVIEW.md) adds 265
complete calls, an instruction-level conditional 0..19 alternate-axis bound,
original stretch-model comparisons and directed lower/in-range/upper timer
clamp cases with both clock-status admissions. All remaining main starts
execute: the six-suite union is 574/574. This is instruction coverage only;
global writers, parameter admission, asynchronous paths, numerical status and
the wider subsystem/documentation requirements remain incomplete.
The [ordinary timer-admission replay](CONTROL_AXIS_CLAMP_REVIEW.md#admission-from-ordinary-settings-and-captured-rpm)
joins admitted iQuad updates and captured RPM and pedal with the restored
enable and original TC0 write. Under the documented writer and table limits,
pre-clamp stretch is at most 2,200. The lower clamp remains reachable at
captured RPM 3,200 with a supplied accepted enable byte. Installed saved
state, alternate writers and electrical output remain open.

The [full-control response review](FULL_CONTROL_RESPONSE_REVIEW.md) adds 288
complete original calls with actual-boundary scalar/response inputs and exact
byte, derived-word and full-filter comparisons. Twenty-nine additional main
starts bring the five-suite union to 555/574. Finite-source intermediate
overflow is checked, but source NaNs, numeric status effects, alternate axis
and upper-clamp starts, global writers and asynchronous ordering remain open.

The [control reinitialization review](CONTROL_REINITIALIZATION_REVIEW.md)
adds 32 complete returns and one readiness-budget wait. Sixteen triggered calls
execute original peripheral setup and all six initializers, retaining its 221
non-stack writes and checking lookup retention and caller byte/count updates.
The four-suite main-start union reaches 526/574. No asynchronous timeout or
physical peripheral behavior is inferred from the blocked synthetic case.

The [idle-control integration review](IDLE_CONTROL_INTEGRATION_REVIEW.md)
adds 150 complete calls, including three persistent two-call sequences. It
establishes original gate overwriting of the earlier entry-active override,
state-transition delay before fresh consumption, accumulator model agreement
and actual caller saturation. The three-suite union reaches 520/574 main
starts. Supplied events do not establish interrupt timing or live admission;
setup, other branches and global writer bounds remain open.
The [high-idle end-to-end replay](INPUT_GATE_STATE_REVIEW.md#from-the-delay-setting-to-staged-can-data)
compares enabled and disabled ordinary AID 153 updates with completed
RPM and pedal records. The original TC2 IRQ expires at callback 10,002
from reset for the supplied one-second setting. Foreground activation
lags the transition by one cycle, and the enabled path stages the resulting
word in TXB2. CAN delivery and engine behavior remain open.

The [retained-sample and timer-branch review](CONTROL_RETENTION_BRANCH_REVIEW.md)
adds 120 complete original control calls, checking both sample-equality gates,
the 601 capture threshold, wrapping counter increment, retained-source refresh
and 24 optional timer-floor cases. Twelve additional main starts bring the
union with the initial integration suite to 507/574; 67 remain listed. Setup
at count 2001, the idle branch, upper timer clamp and global writers remain open.

The byte-verified IDA export now records 13,201 items over the entire 32,000-byte
image. It includes decoded direct branch operands, because IDA's reference graph
omits some targets in unmapped SRAM. Exported item kinds and Thumb state remain
tool interpretations retained for provenance; the ledger records their accepted
source-bound dispositions.

[The byte ledger](../audit/data/image_coverage_ledger.json) accounts for every
address without equating classification with complete semantic review:

| Classification | Bytes |
|---|---:|
| IDA code candidates awaiting review | 0 |
| Explicitly reviewed Thumb instruction ranges | 14,320 |
| Explicitly reviewed ARM instruction ranges | 4,680 |
| IDA data candidates awaiting review | 0 |
| Remaining PC-relative literal words | 1,788 |
| Remaining literal-pool FF alignment | 14 |
| Residual function NOP/FF alignment | 76 |
| Integer interworking NOPs | 6 |
| Reset-request literal words | 8 |
| USART wrapper/flag literal words | 20 |
| Ratio scorer rows and coefficients | 104 |
| SPI/ADC zero alignment | 1 |
| Startup literal pools and alignment | 86 |
| Callback and predicate alignment/literals | 12 |
| Input gate literals/alignment | 38 |
| Backdown and stretch literals/alignment | 30 |
| Capture scalar jump tables/literals/alignment | 90 |
| Scalar helper literals/alignment | 86 |
| Main-control literals/alignment | 314 |
| TC0 helper alignment | 2 |
| USART literal pools/alignment | 126 |
| Cycle queue alignment and literal pool | 18 |
| Queue helper alignment and state-base literals | 10 |
| Receive type jump table | 6 |
| Receive alignment and state-base literal | 6 |
| Shared AID resolver literal pool | 36 |
| Soft float status pointer literal | 4 |
| Startup descriptors | 36 |
| Initialized RAM data source outside the capture table | 1,808 |
| Capture scalar 20×20 initialized table | 400 |
| Indexed SPI request transmit table | 63 |
| Four ADC lookup tables | 2,284 |
| Two AID pointer tables | 2,040 |
| AID validation switch offsets | 436 |
| RAM executable source template | 164 |
| Erased trailing `FF` | 2,888 |

Coverage of an address is not proof that its meaning or ISA has been reviewed.
The explicit instruction-range manifest now accepts 19,000 bytes through the
[residual code audit](RESIDUAL_CODE_ADJUDICATION.md). It excludes adjacent literal
pools and alignment. These byte roles do not prove complete branch states,
caller invariants, writer coverage, or downstream subsystem semantics.
The ledger explicitly preserves 3,376 item/layout conflicts. These are tool item
spans, not 3,376 bugs or distinct functions. Many arise because initialized data
or erased space was interpreted as instructions.

## New finding: startup relocates executable helpers into SRAM

The startup loop at `0x4114` walks three 12-byte records from `0x96C4` to
`0x96E8`. Each contains `(length, destination, source)`. It uses the byte-copy
helper at `0x8530` for unequal source/destination and a zero-fill helper at
`0x854C` for equal addresses.

| Record | Length | Destination | Source | Operation |
|---|---:|---|---|---|
| `0x96C4` | `0x8A0` | `0x200000` | `0x96E8` | initialized RAM data copy |
| `0x96D0` | `0x3E2` | `0x2008A0` | same address | zero fill |
| `0x96DC` | `0xA4` | `0x200C84` | `0xB114` | executable template copy |

The template's runtime aliases explain direct calls that were absent from the
earlier exported call graph:

| Caller | Decoded runtime target | Source in the image | Supported behavior |
|---|---|---|---|
| `0x6B28` | `0x200C84` | `0xB114` | polls bit 0 of `0xFFFFFF68` until set |
| `0x6B36` | `0x200C94` | `0xB124` | copies words to a supplied address and issues a keyed controller command |
| `0x77E4` | `0x200CFC` | `0xB18C` | issues command `0x5A00000F`, waits through the first helper, returns masked status |

The routines use addresses `0xFFFFFF60`, `0xFFFFFF64`, and `0xFFFFFF68`.
Register writes and instruction arithmetic are directly supported; exact
controller-bit semantics and device effects require the appropriate datasheet
and further caller review. These are in-image helpers, not evidence that the
missing updater bootloader or recovery protocol has been recovered.

The startup source-to-runtime mapping is an important distinction: literal pools
and relative branches are copied with the code. Merely creating ROM functions
cannot recover all runtime call edges.

## ISA and entry-boundary corrections under investigation

IDA currently decodes several `FFFF` alignment halfwords together with subsequent
valid Thumb instructions as NEON opcodes (for example `VSRI.32` at `0xB122`
swallows the `PUSH` at `0xB124`). ARM7TDMI cannot execute NEON instructions.
Bounded Binary Ninja decoding beginning at `0xB124` recovers an ordinary Thumb
routine; the same pass decodes `0xB18C` and the startup/copy helpers.

The [SPI/PDC review](SPI_TRANSFER_REVIEW.md) adjudicates `0x6B48` as a
Thumb predicate; IDA's NEON item at `0x6B46` overlaps its first instruction.
The preceding halfword remains outside the reviewed instruction body.
Other invalid-ISA candidates occur around
entry starts such as `0x7B04`, `0x7BE8`, `0x7BF0`, and `0x8530`.
The known catalog already contains some of these exact starts while the IDA item
spans overlap them. Shared entry recognition does not prove correct surrounding
decoding. Those spans remain pending, and the current 145-entry inventory will
be revised only with explicit entry and runtime-alias adjudication.

## Artifacts and reproduction

- [Full IDA item export](../audit/data/ida_image_items.json): no vendor image bytes;
  instructions, references, item boundaries and mode candidates only.
- [Bounded Binary Ninja decode](../audit/data/startup_relocation_binaryninja.json).
- `audit/tools/ida_export_image_items.py`: `IMAGE OUTPUT` IDAPython arguments;
  use a database copy and the headless procedure from the earlier verification.
- `audit/tools/build_image_ledger.py IMAGE`: regenerate address accounting.
- `audit/tools/decode_image_ranges.py IMAGE --ranges START:END:ISA,... --output OUTPUT`:
  explicit-mode bounded decoder; available ISA decoders are a superset of ARMv4T.

## Selector and response connection

The [control selector review](CONTROL_SELECTOR_REVIEW.md) traces the captured
signed source through the readiness latch into the `0x506C` mapping helper,
then separates its returned control byte from its stored AID 9 response.
It adds one role and 112 instruction bytes, including a supported disposition
for two unreachable instruction starts. 70,672 original-byte calls agree with
the bounded model. Parameter validation, later writers, application decoding
and the full downstream control calculation remain incomplete.

## Validation dispatch and selector updates

The [dispatch audit](AID_DISPATCH_SELECTOR_UPDATES.md) establishes all 256
AID destinations using both signed source offsets and original selector
instructions. It classifies 436 table bytes and 206 instruction bytes for
the gate/loop and AID 9/15 handlers. 5,391 ingest cases, each followed by the
original selector helper, reproduce count bounds, sequential update ordering
and retained working selectors. The receive boundary is scripted, not a
transport execution claim. The other 55 non-default handler accounts remain
pending this review; role counts stay at 109/36.

## Compound updates and cross-AID staging

The [compound-handler review](COMPOUND_AID_UPDATE_REVIEW.md) adds eleven
handler accounts and 458 instruction bytes. Thirteen of the 57 non-default
handlers now have bounded update accounts; 44 remain pending. The original
walker plus two scripted receive results reproduce partial AID 146 staging
later reaching working state through AID 154 fall-through. A separate repeated
16-bit-compare/eight-bit-store case sets the update flag without changing
the final byte. Full transport reachability, intended ranges and downstream
impact remain unresolved. Entry-role counts stay at 109/36.

## Complete bounded local handler accounts

The [remaining-handler review](REMAINING_AID_UPDATE_REVIEW.md) closes the
57-handler local queue and classifies all 1,882 instruction bytes of the
dispatcher and its four parent-frame continuations. It adds 1,218 reviewed
bytes and four baseline roles. 22,703 ingest calls check clamp/curve paths,
coupled limits, width distinctions, the default-initializer trigger and
AID 226 floating configuration. A two-byte reader can return a retained upper
echo byte after a one-byte handler store. Alternate variable-width admission,
additional staging/echo writers, persistence and downstream control remain open;
closing this local queue is not completion of the full parameter goal.
The [AID lookup](AID_REFERENCE.md) now joins all 57 local handler contracts
to their input widths, working entries and readback paths. Consumer links
identify where to verify downstream effects. Unknown field semantics and
the admitted versus controlled entry conditions remain explicit in each review.
The [five unlisted setting replays](TUNE_FILE_IMPORT_REVIEW.md#working-values-and-readback-for-the-five-unlisted-ids)
join complete original receive and response-reader paths. AIDs 10, 64, 80,
82 and 151 change their working fields while their own response bytes retain
startup values in the supplied schedule. AD4 averaging and the ratio response
confirm a downstream effect for AIDs 10 and 64.
The [working-field reader audit](TUNE_FILE_IMPORT_REVIEW.md#where-the-firmware-uses-these-values)
adds seven matching reads from the ordinary dispatcher context and finds
the known control reads for the neighboring boost and EGT defuel settings.
Additional control consumers of AIDs 80, 82 and 151 remain open. A pair of
[offset-to-cooldown replays](TURBO_TIMER_STATE_REVIEW.md#when-the-unlisted-ad4-offset-changes-cooldown)
connects AID 10 through AD4 and the short timer to different PA24 commands
with identical supplied sensor and timer inputs.
The [iQuad drivetrain setting trace](DRIVETRAIN_SCORE_REVIEW.md#what-the-iquad-circumference-setting-actually-sends)
joins the normal six-byte Settings write to the original AID 226 handler,
AID-only acknowledgement and gauge values. It is the only variable-width
AID with an in-table staging pointer. The open transport scope includes
alternate admission and additional raw-staging consumers.
The [app source summary](TUNE_FILE_IMPORT_REVIEW.md#where-the-other-values-come-from)
accounts for the seven connection-time Settings writes, the dashboard power
selector and the built-in default path alongside the Custom Tuning list.
Imported tune values stay scoped to the activation list.
The [numeric formatter review](TUNE_FILE_IMPORT_REVIEW.md#what-happens-to-numbers-in-a-saved-tune)
checks every positive one-decimal timing value in the standard V2 Dodge
profile against the app's numeric encoding. Eleven original firmware cases
join the resulting values to working memory and readback, including three
editor-versus-handler limit differences.
The [in-table staging reader audit](GENERIC_WRITER_FOOTPRINT_REVIEW.md#readers-of-the-in-table-staging-footprint)
finds 81 overlapping Thumb byte loads, all in the AID handler body. The
numeric status and startup Build Date share addresses in that footprint.
The audit retains 150 unresolved Thumb address contexts globally.
The [defuel-to-timer replay](BACKDOWN_STRETCH_REVIEW.md#from-the-defuel-settings-to-the-pump-timer)
joins normal AIDs 81 and 150, CAN boost and AD4 averaging with the two
backdown candidates, AID 13 and original TC0 stores. Disabling both
working fields retains the prior backdown until the next evaluated
control-count boundary.
The [RPM setting replay](CONTROL_AXIS_CLAMP_REVIEW.md#two-comparisons-use-the-rpm-limit-setting)
checks ordinary AID 104 and captured RPM at both ends of the configured
range. It connects the strict CAN-fuel term boundary and inclusive pump
timer admission to original working values and TC0 stores.

## Outstanding requirements

The [SPI/CAN command audit](SPI_CAN_CONTROLLER_REVIEW.md) establishes an
MCP2515-compatible interpretation of the initialized SPI buffers and register
sequence. The [receive filter review](SPI_CAN_CONTROLLER_REVIEW.md#which-frames-reach-each-parser)
decodes both masks, all six filters and the nine RXB1 software comparisons.
It also documents the controller's automatic receive-flag clear and the
firmware's subsequent explicit clear.
The [capture parser review](CAPTURE_PARSER_REVIEW.md) accounts for the complete
normal-service body. The [signal trace](CAPTURE_SIGNAL_FLOW_REVIEW.md) joins
selected inputs, consumers and outputs. Full downstream and alternate-writer
coverage, DMA/IRQ ordering, board routing and live acceptance remain
follow-up work. The owner's
[V2.2 board report](BOARD_V2_2_COMPONENTS.md) is separate hardware context,
including the provisional 16 MHz crystal and conditional 250 kbit/s calculation.

The [AID table boundary review](AID_TABLE_BOUNDARY_REVIEW.md) now covers 512
resolver calls and 256 controlled single-AID reader calls. AID 255 crosses both
table boundaries, with a reproduced SRAM write alias and an unmapped response
read in emulation. The complete pointer map is available; individual parameter
semantics, all writer constraints and hardware consequences remain open.

The [SPI output state review](SPI_STATE_MACHINE_REVIEW.md) establishes
state progress that discards transfer-helper results and signed remainder/quotient
byte packing for controlled negative inputs. The [ordinary writer bounds](SPI_STATE_MACHINE_REVIEW.md#bounds-from-the-timing-writers)
establish 1,024–3,840 for calculated timing and 0–65,535 for the latch-zero
copy. The source and timing words initialize to zero. Four original
capture/control cases followed by original packing checks cover the copy
endpoints. Open paths include other runtime writers, physical readiness
and which transfer is active when state 5 runs on hardware. The [SPI status review](SPI_STATUS_OWNERSHIP_REVIEW.md)
identifies the ordinary receive-counter writer and demonstrates in three
controlled schedules that an earlier RXB0 or newer RXB1 completion can
satisfy the state-5 check. The physical ordering of chip select, PA9 and
CAN transmission remains open.

| Goal area | Current evidence | Remaining question |
| --- | --- | --- |
| Byte layout and entry discovery | [Image ledger](../audit/data/image_coverage_ledger.json), [direct targets](EXECUTION_DISCOVERY_REVIEW.md) and [computed transfers](INDIRECT_TRANSFER_PROVENANCE.md) | Can runtime-mutated pointers, alternate contexts or physical/remap aliases add targets outside the recorded set? |
| Per-entry accounts | [157 structured source entries](../tools/entry_lookup.py), with contracts and bounded evidence | Which recorded assumptions can be closed by direct caller, writer or interrupt review? |
| Startup, clock and persistence | [Reset and clocks](STARTUP_VECTOR_CLOCK_REVIEW.md), [exceptions](ARM_EXCEPTION_FRAME_REVIEW.md) and [configuration restore](CONFIG_CHANGE_PERSISTENCE_REVIEW.md) | Installed page zero and saved configuration require separate evidence. Other IRQ schedules and alternate writer contexts remain open offline. |
| Transport and settings | [Receive dispatcher](RECEIVE_STATE_REVIEW.md), [outgoing scheduler](OUTGOING_STATE_REVIEW.md), [AID handlers](REMAINING_AID_UPDATE_REVIEW.md) and [app activation](TUNE_FILE_IMPORT_REVIEW.md) | Review other receive contexts and raw-staging paths, then join writers and consumers where the local contracts stop. |
| Vehicle control and sensors | [Truck notes](VEHICLE_INTEGRATION.md), [control phase map](MAIN_CONTROL_STRUCTURE_REVIEW.md) and [timer and capture evidence](INDEX.md#control-timing-and-telemetry) | Separate remaining stable-state arithmetic from decisions that can change with asynchronous peripheral and shared-state events. |
| Publication and validation | [Research guide](INDEX.md), [runtime memory map](TECHNICAL_REFERENCE.md#runtime-memory-and-peripherals) and [hardware checklist](HARDWARE_VALIDATION.md) | Keep current evidence reproducible and synchronized. Physical wiring, measured timing, bootloader and hardware acceptance remain separate observations. |

No hardware traffic, flash operation or engine-setting change was performed.
