# Store destinations in the control and ADC paths

On the exact V2.8.4HF image, ordinary caller state and the original branch
bounds account for 14 stores left unresolved by the broad Thumb pass. That
pass deliberately starts each reviewed routine with unknown incoming argument
registers. Here, the filter callers give us their buffer addresses, and the
division routines establish which registers remain intact on return.
[Per-site destination artifact](../audit/data/control_store_context.json)

| Sites | Destination under the reviewed conditions |
| --- | --- |
| `0x41AA` | 30 words at `0xFFFFF084…0xFFFFF0F8`, on the ordinary clock setup path. The loop starts at vector slot 1 and stops before slot 31. |
| `0x41FC`, `0x4208` | For each of four ADC buffers, the first site shifts 31 words to slots 0–30. The second writes the final word at offset 124. All four direct callers supply fixed bases at `0x2008B4`, `0x200934`, `0x2009B4`, or `0x200A34`. |
| `0x465C`, `0x4668` | The same loop at another entry uses `0x200500`. The last slot is `0x20057C`. |
| `0x4680`, `0x468C` | The third byte-identical loop uses `0x200480`. The last slot is `0x2004FC`. |
| `0x476C` | One byte at score-entry SP−36 through SP−31 when the local table selector is in 0–2 and the numeric callees preserve the candidate pointer in R6. |
| `0x4936`, `0x4938` | Word writes at `0x20047C` and `0x200478`, respectively. The fresh branch can update both, and the stale path retains and stores the accumulator. |
| `0x4CC2`, `0x4EBE` | Word writes at `0x200604` and `0x200450`, respectively, on their reviewed scalar branches. |
| `0x5156`, `0x5176` | One byte each at control-entry SP−40 and SP−39. The caller holds its SP-derived pointer in R2 across unsigned division. |

The three 32-word filter bodies have identical bytes. The audit reevaluates
R0 at all six direct calls and checks that each incoming path targets the
ordinary entry. It derives the loop domain from the zero seed, increment,
unsigned comparison and final scaled index. It checks all recorded vector and
control store observations for address and width. The ADC emulation verifies
the averaged results without logging the two filter PCs' individual writes.
[ADC pipeline](ADC_PIPELINE_REVIEW.md) · [Control helpers](CONTROL_HELPER_REVIEW.md) · [Vector installation](AIC_VECTOR_INSTALLATION_REVIEW.md)

The signed and unsigned division entries switch from Thumb to ARM, push R2
and R3, and use one epilogue to restore them. The audit checks the raw transfer
graph and these saved-register instructions. This accounts for the destination
of the two control stack writes and the pointer retained across divisions in
the accumulator and scalar paths. For the score routine, the three table rows
have 4, 5 and 6 candidates. Its bounded stack-write result relies on the
selector returning one of those rows at the candidate check. Configuration
restore, mutation between loads and broader register/frame integrity remain
conditions. [Integer runtime](INTEGER_ARITHMETIC_REVIEW.md) · [Ratio scorer](DRIVETRAIN_SCORE_REVIEW.md) · [Scalar telemetry](SCALAR_TELEMETRY_REVIEW.md)

Fresh explicit-mode Binary Ninja decoding agreed with the committed
instruction starts, lengths and text across 1,543 starts in the checked Thumb
bodies and ARM division veneers/body. The script checks the original image
hash, raw address-producing forms and reviewed control flow. Peripheral timing
and interrupt delivery remain outside the address contracts.

```sh
python audit/tools/audit_control_store_context.py firmware_v2.8.4HF.bin --output control_store_context.checked.json --json
```
