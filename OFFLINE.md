# DeathAdderV2Wired · 2026-12-30 离线批次 / Offline inventory

未做真机验证。以下仅核对本批本地文件，不代表所有历史版本或其他构建环境。非官方项目，不提供厂商固件下载。

| 文件 / File | Bytes | SHA-256 | 证据 / Evidence |
|---|---:|---|---|
| `DeathAdderV2Wired_0084_Rollback_v1.04.01.exe` | 22316007 | `0355ab46157cafb62c217f8400415636496d4c7aa3708d6b0977e719b0b7efa0` | reference-match |
| `DeathAdderV2Wired_0084_Unlock_v1.99.00.exe` | 22316274 | `0a5306d4e7bc8b5e56678122c249b0c29f4ad145f5768a0de858cacab6e25d8f` | reference-match |

仅校验同名、同批次文件。PowerShell：`Get-FileHash -Algorithm SHA256 -LiteralPath 文件路径`。校验失败请停止使用。

**reference-match**：对应仓库既有 SHA-256，未在本轮重新构建。 / Matched the existing reference, not rebuilt in this round.

[本批清单](SHA256SUMS_OFFLINE.txt) · [机器可读记录](offline-bundle.json) · [仓库说明](README.md)
