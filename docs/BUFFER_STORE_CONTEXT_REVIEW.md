# Buffer helper store contexts

The [exact-image report](../audit/data/buffer_store_context.json) accounts for all 44 decoded stores in eight reviewed Thumb bodies. It records 21 already classified local stack sites, 22 additional scoped destination contracts and one open destination. The additional contracts include seven that depend on admitted count or intact caller-state assumptions.

| Entry | Ordinary destination evidence |
|---|---|
| `0x7CC4` | The parser passes the count pointer and reported-AID list from the `0x601C` frame. Selected admitted receive traces confirm the corresponding writes with test buffers. The staging cursor at `0x7D6C` has trace witnesses and remains open as a general global destination. |
| `0x7D80` | The payload capacity is 14 bytes starting at `0x200891` for the reviewed caller. The six list/count bindings come from the outgoing scheduler. Deferred-list scratch and copyback use the admitted count bound. |
| `0x7E64` | The type byte is in the `0x8038` frame. The count byte is in the `0x601C` frame. |
| `0x7EB4` | All eleven direct scheduler calls supply the header at `0x200890`. Final header and CRC bindings require the reader to preserve the saved frame pointer. |
| `0x7F58` | The four direct calls bind the output list to `0x200860` or `0x200880`. Its admitted working-count bound comes from the reviewed queue producers. |
| `0x7FD8` | Seven direct calls bind five list/count pairs. The helper itself caps a nonzero copy at 14 bytes. |
| `0x8530`, `0x854C` | Three startup descriptors and the accepted configuration restore specify exact write intervals for the generic copy and fill loops. |

List counts with unresolved writer or alias provenance remain conditional. The report checks the firmware SHA-256, raw store forms, accepted direct-call operands, register-flow anchors and selected previous trace evidence. Its scope is the listed bodies and ordinary direct caller bindings.

```sh
python audit/tools/audit_buffer_store_context.py firmware_v2.8.4HF.bin --output audit/data/buffer_store_context.json --json
```

The focused test replays the report when the source image is available at that path or through `QUADZILLA_AUDIT_IMAGE`.
