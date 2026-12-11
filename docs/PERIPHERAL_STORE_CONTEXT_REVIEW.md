# Normal-entry peripheral and main-state stores

The [destination artifact](../audit/data/peripheral_store_context.json) resolves 19 previously unresolved Thumb store sites on ordinary entry paths in the exact V2.8.4HF image. It records 16 single destinations and three finite sets. Seventeen sites have address and width observations in existing original-byte emulation artifacts.

| Store sites | Destination starts | Conditions |
|---|---|---|
| `0x6B7E/80/82` | `0xFFFE0120/0108/010C` | All 32 audited transmit calls to `0x6B64` obtain SPI base from initialized SRAM word `0x2005E0`. The helper requires SPI status bit 5 and PIO pin 11 to read set. |
| `0x6BBA/BC/BE/C0/C2/C8` | `0xFFFE0120/0108/010C/0100/0104/0120` | Both paired receive/transmit calls to `0x6B9C` obtain the same base and use the same readiness gate. |
| `0x6FA6` | `0xFFFA001C` | The call at `0x538A` supplies the literal TC0 base. The helper writes when TC0 status bit 16 reads clear. |
| `0x6FBC/6FC2` | `0xFFFA00C0/00C4` | Timer setup loads initialized SRAM slots `0x2006F8/0x2006FC`. |
| `0x7400/7414` | `0x200000 + 4*i`, with `i=0..31` and `i=1..5` respectively | Both loops run when word `[0x4]` differs from `[0x104004]+0x1000` using 32-bit addition. |
| `0x74AE/74BE/74F6` | `0xFFFFF124/0120/0124` | AIC masking, enabling and setup each use initialized SRAM word `0x200798`, with their respective constant offsets. |
| `0x77CA` | `0xFFFFF130` | The reset continuation uses the same AIC base for ten writes to one destination. |
| `0x7868` | `0x200AD2`, `0x200713`, or `0x200716` | Fallthrough at `0x7866` and branches at `0x7990` and `0x7A16` each supply their own literal. |

The first 18 sites write four bytes. The store at `0x7868` writes one byte. Both `0x77CA` and `0x7868` have static destination derivations and prior instruction visitation. The branch at `0x7990` has static evidence.

The command checks the image hash, initialized-data descriptor and slot arithmetic, raw address-producing instructions and store forms, and audited incoming transfer edges. It checks each recorded address and width event for agreement with the derived destination. See [raw transfer evidence](../audit/data/execution_discovery_audit.json), [indirect transfer evidence](../audit/data/indirect_transfer_provenance.json) and the per-site references in the destination artifact.

```sh
python audit/tools/audit_peripheral_store_context.py firmware_v2.8.4HF.bin --output audit/data/peripheral_store_context.json --json
python -m unittest tests.test_peripheral_store_context
```

The contracts require immutable code, ordinary returns and preserved initialized pointer slots. The modeled effects are CPU destination addresses at these selected sites. Other writers, alternate entries, DMA accesses and hardware side effects require independent evidence.
