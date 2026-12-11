# ARM and copied Thumb store addresses

This audit accounts for all 24 instruction sites excluded by the reviewed Thumb
store pass on V2.8.4HF. The artifact records 16 stack-relative stores, seven
fixed-address stores, and one bounded computed store. Source addresses identify
instructions in the image. Copied Thumb rows also give their runtime SRAM
addresses. The audit checks the original image SHA-256, reviewed instruction
boundaries, raw store forms, and byte ranges for the relevant caller and stack
contexts. [Store contracts](../audit/data/arm_template_store_contracts.json)

## Exception and numeric paths

The FIQ store at `0x4028` and the IRQ callback store at `0x40B4` push five
words on the current supervisor stack after switching modes. The first three
IRQ stores at `0x4094`, `0x409C`, and `0x40A0` use the banked IRQ stack at
IRQ-entry SP minus 4, 8, and 12 bytes. The startup sequence seeds IRQ SP at
`0x204000` and the final supervisor SP at `0x203FA0`. The CPSR write at
`0x406C` unmasks IRQ and FIQ before installing the final supervisor stack at
`0x4070`. Actual interrupt admission in that interval and nested stack use
remain unmeasured. The IRQ path also writes four bytes at `0xFFFFF100` and,
after handler return, at `0xFFFFF130`.
[Startup vector and clock review](STARTUP_VECTOR_CLOCK_REVIEW.md)

The division and floating-point register-list stores use the current SP at each
instruction. The numeric status store at `0x8964` writes one byte at `0x200AF8`
under the established predecessor chain and normal entry conditions. Valid
frames and intact returns remain prerequisites.
[Integer review](INTEGER_ARITHMETIC_REVIEW.md) · [Callback store review](CALLBACK_TRANSITIVE_STORE_REVIEW.md)

## Copied flash-helper paths

The startup descriptor at `0x96DC` copies 164 bytes from image `0xB114` to SRAM
`0x200C84`. Two relocated stores push registers. Four issue word writes to the
controller addresses `0xFFFFFF60` and `0xFFFFFF64`. Execution requires the
copied code and its PC-relative literals to remain intact.
[Startup persistence review](STARTUP_PERSISTENCE_REVIEW.md)

The store at source `0xB13C`, runtime `0x200CAC`, stages four-byte words from the
entry R2 pointer to the entry R0 pointer. Both advance by four per iteration.
The signed entry R1 byte count yields zero stores for nonpositive values and a
ceiling division by four capped at 128 for positive values. The identified
vector-maintenance caller invokes the helper through the wrapper at `0x6B20`
only when the vector word comparison differs. Its call passes destination `0`,
length `128`, and source `0x200000`. Under this caller the CPU staging addresses
are `0x00` to `0x7C` in steps of four. Two mismatch emulator cases each record
32 writes and the match case records zero. Physical remap and flash programming
remain unmeasured. [Vector setup trace](../audit/data/vector_table_alias.json)

```sh
python audit/tools/audit_arm_template_stores.py firmware_v2.8.4HF.bin --output audit/data/arm_template_store_contracts.json --json
```
