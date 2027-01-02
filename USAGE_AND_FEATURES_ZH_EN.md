# DeathAdderV2WiredFirmwareTools 炼狱蝰蛇 V2 有线版固件解放工具箱

> **2026-12-30 · 离线校验 / Offline only** · [本批文件与验证范围](OFFLINE.md) · [SHA-256](SHA256SUMS_OFFLINE.txt) · [JSON](offline-bundle.json)
> 未做真机刷写、掉电或恢复验收。仓库不分发厂商二进制。 / No device or recovery test; no vendor binaries.

> DeathAdderV2WiredFirmwareTools — Razer DeathAdder V2 Wired Firmware Unlock Toolkit

## 1. 仓库定位与硬件范围 / Overview & Hardware Scope

- **适用型号 / Supported Models**: Razer DeathAdder V2 Wired（炼狱蝰蛇 V2 有线版，USB 0x0084） / Razer DeathAdder V2 Wired (USB 0x0084)
- **光学传感器 / Optical Sensor**: PAW3399 (Focus+ 20K, Cortex-M0)
- **官方基线固件 / Stock Base Firmware**: v1.04.01_r1
- **配套仓库 / Companion Repo**: https://github.com/qimosakuyu/RazerConfig
- **开源协议 / License**: 自定义非商用与实质二次开发协议（可自用/改 UI/优化底层，严禁商用与原样搬运换皮，详见 LICENSE） / Non-Commercial & Substantive Derivative License (see LICENSE)

## 2. 功能详解（真实寄存器 + 全部档位 + 大白话手感 / Detailed Features）

> **证据边界 / Evidence boundary**：以下功能描述仅反映源码与离线寄存器映射的设计意图；不证明实体设备已接受、功能已生效或性能已改善。所有真机刷写、读回、断电、无线与恢复行为均为 `NOT VERIFIED`。


### 2.1 本仓库实际固件能力与 PAW3399 安全隔离（炼狱蝰蛇 V2 有线版 · 0084 · PAW3399 · v1.04.01_r1 基线）
- **实际能力**: 通过 `0B:86` 实时 SPI 读写（op=1/2/3/4）+ RAM 16 槽模式切换自动重放，配合 RazerConfig 的 `DEV_SPI_PAW3399` 安全白名单，精确开放 PAW3399（Focus+ 20K）原生支持的 **3 项底层传感器高级功能**：**传感器扫描帧率 2 档**（`07:42`）、**硬件移动同步 Motion Sync**（`0D:48` bit0）、**禁用传感器休眠**（`00:40` bit7）。
- **为什么需要安全隔离**: PAW3399 与新款 PAW3950 的寄存器地址表不兼容。RazerConfig 通过 `DEV_SPI_PAW3399` 在 UI 层和传输层双重锁定，**主动屏蔽** PAW3950 专属的直线修正（`00:56`）、落地响应（`0C:4D`）、静止死区（`06:6B`）、高 DPI 4 档平滑（`0D:4F`）与动态降频（`05:44`），杜绝误写导致传感器异常或死机。
- **大白话解释（断电边界）**: 你在 RazerConfig 里调好的这 3 项设置存在鼠标内存（RAM，最多 16 槽）里，切换 DPI 或回报率不掉配置；彻底拔掉 USB 线重插后恢复原厂默认，打开 RazerConfig 点一下配置档即可恢复。
- **English**: Adds a `0B:86` live SPI bridge + 16-slot RAM replay table with strict `DEV_SPI_PAW3399` isolation in RazerConfig. Exposes exactly 3 verified PAW3399 features (2-level Sensor FPS, Motion Sync, Disable Rest) while blocking incompatible PAW3950 registers.

### 2.2 PAW3399 传感器扫描帧率 2 档 / PAW3399 Sensor FPS Presets（`07:42`，共 2 档）
- **全部可选档位**:
  1. **PAW3399 高速有线档（`0x2F`）**：拉高 PAW3399 内部扫描帧率至原厂高速/8K 机型同款配置，微调和高速甩枪响应更紧致。
  2. **PAW3399 标准无线档（`0x32`）**：原厂无线/节能默认扫描帧率，功耗更低。
- **大白话体感**: 炼狱蝰蛇 V2 有线版原本就跑高速档（0x2F），现在你也可以在驱动里手动切换 0x2F 高速档与 0x32 标准节能档做对比验证。
- **English**: Switches PAW3399 native frame-rate register `07:42` between **High-Speed (`0x2F`)** and **Standard (`0x32`)** verified directly from stock PAW3399 firmware tables.

### 2.3 硬件移动同步 / Motion Sync（`0D:48` bit0，开 / 关）
- **开了有什么用（ON）**: 传感器每次采样都对齐 USB/无线轮询节拍，慢速跟枪与横向拉枪轨迹极其平滑均匀，消除采样与回报错位引起的微抖。
- **关了有什么用（OFF）**: 传感器按自由频率出数，主机来查直接拿最新值，理论极限延迟少约半个轮询周期。
- **大白话体感（1000Hz 实话实说）**: 本机最高回报率为 **1000Hz**（每 1ms 汇报一次），所以开 Motion Sync 理论平均增加约 **0.5ms** 延迟（最坏不超过 1 个周期即 **1.0ms**，区别于 8K 鼠标的平均约 0.06ms / 最坏 0.125ms）。打慢速精细跟枪（如 Apex/OW）推荐开，追求极限低延迟或打 CS/瓦习惯老原生手感的玩家建议关。
- **English**: Locks PAW3399 SPI sampling to the 1000Hz polling clock (`0D:48` bit0). Smooths tracking jitter at the cost of ~0.5ms average (up to ~1.0ms worst-case) phase latency (since this mouse tops out at 1000Hz).

### 2.4 禁用传感器休眠 / Disable Sensor Rest Mode（`00:40` bit7，开 / 关）
- **开了有什么用（ON）**: 置位 PAW3399 寄存器 `00:40` bit7，阻止传感器从 Run 态切入 Rest1/Rest2/Rest3 低功耗降频态，架枪静止几秒后瞬间拉枪零唤醒延迟。
- **关了有什么用（OFF）**: 关闭禁用休眠（原厂默认）：鼠标静止片刻后自动降频进入低功耗待机态，轻微移动即可唤醒。
- **大白话体感**: 本机为有线供电，不涉及电池续航，FPS 玩家建议直接开启禁用休眠，彻底消除架枪后的首帧唤醒迟滞。
- **English**: Sets PAW3399 `00:40` bit7 to disable Run-to-Rest sleep transitions, removing first-frame wake delay after holding an angle.

## 3. 离线构建与验证边界 / Offline Build & Validation Boundary

> **仅限离线研究 / Offline research only**：本仓库没有独立真机刷写、功能读回、传感器识别、RAM 重放、断电或官方恢复验收。生成的 Unlock/Rollback 文件均为离线研究候选，不是经验证的设备更新器。
> **不要运行候选 EXE，不要连接设备刷写、降级或恢复，不要执行 USB/HID 写操作。**
> Do not run generated candidates or use them to flash, downgrade, recover, or write to USB/HID devices.

- 允许范围：源码阅读、离线构建、静态分析、模拟测试、文件完整性与 SHA-256 校验。
- NOT VERIFIED：设备是否接受候选包、PAW3399 识别、寄存器访问、RAM 重放及官方回滚效果。
