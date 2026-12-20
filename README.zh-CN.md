# DeathAdder V2 有线版 (0084) 固件解放工具

- 传感器平台：PAW3399 (Focus+ 20K, Cortex-M0)
- 官方基线固件：v1.04.01_r1
- 解锁能力：通过 0B:86 钩子开放 PAW3399 Bank 0x0D Reg 0x48（Motion Sync）读写，配合 RazerConfig 的 DEV_SPI_PAW3399 隔离保护使用。
- 实机验证状态：physical_confirmation = false（已完成离线 Unicorn 10/10 仿真验收与输出 EXE 二次读回校验，待实机验证）。

## 离线复现与校验

1. 离线 Unicorn 仿真测试：
   python test_dav2wired_dispatch.py
2. 从官方原版升级包离线生成解锁包与回滚包：
   python build_dav2wired_exe_offline.py

## 产物校验和（SHA-256）

- 解锁包：DeathAdderV2Wired_0084_Unlock_v1.99.00.exe
  SHA-256: c6a8a5c9d2ba61771d63e2510802036122e120490d1453bc6688a483c327f6a3
- 回滚包：DeathAdderV2Wired_0084_Rollback_v1.04.01.exe
  SHA-256: 0355ab46157cafb62c217f8400415636496d4c7aa3708d6b0977e719b0b7efa0

本仓库仅包含开源补丁源码、仿真测试与离线构建脚本，不包含官方原版升级程序二进制。

> **RazerConfig v1.0.7 能力同步（DeathAdder V2 Wired (0084) · DEV_SPI_PAW3399）**：已解锁 移动同步 (0D:48 bit 0) + 防休眠 (00:40 bit 7) + PAW3399 原生帧率档 (07:42: 0x2F 高速 vs 0x32 标准)。注意：当前仅在 INIT 尾部挂钩重放，运行期切档或休眠唤醒后原厂逻辑可能覆写 00:40/07:42，建议搭配 RazerConfig v1.0.7 按需重刷。（全部结论基于离线反汇编与仿真，未做真机实测。）
