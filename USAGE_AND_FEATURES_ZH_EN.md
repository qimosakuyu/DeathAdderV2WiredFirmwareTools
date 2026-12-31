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
- **源码候选能力**：离线源码包含 `0B:86` SPI 命令路径、RAM 槽位重放结构及 PAW3399 三类寄存器设置候选；设备是否接受、模式切换是否重放及功能是否生效均未完成真机验证。
- **为什么需要安全隔离**: PAW3399 与新款 PAW3950 的寄存器地址表不兼容。RazerConfig 通过 `DEV_SPI_PAW3399` 在 UI 层和传输层双重锁定，**主动屏蔽** PAW3950 专属的直线修正（`00:56`）、落地响应（`0C:4D`）、静止死区（`06:6B`）、高 DPI 4 档平滑（`0D:4F`）与动态降频（`05:44`），杜绝误写导致传感器异常或死机。
- **源码候选（RAM 重放）**：源码包含 RAM 槽位及模式切换后的重放路径；切换 DPI/回报率后是否保持、设备是否执行重放及断电后的状态均未完成真机验证。
- **English**: Source contains a candidate `0B:86` path, RAM replay structure, and PAW3399 register mappings. Hardware acceptance, replay behavior, and feature effects are **NOT VERIFIED**.

### 2.2 PAW3399 传感器扫描帧率 2 档 / PAW3399 Sensor FPS Presets（`07:42`，共 2 档）
- **全部可选档位**:
  1. **PAW3399 高速模式值候选（`0x2F`）**：源码映射该寄存器值；设备是否接受、实际采样率与跟踪表现均未实测。
  2. **PAW3399 标准模式值候选（`0x32`）**：源码将其映射为标准档候选；设备运行模式与功耗变化均未验证。
- **大白话体感**: 该功能旨在切换 `0x2F/0x32` 两个源码候选值；实体设备是否接受、是否改变采样率/轨迹及功耗均未完成真机验证。
- **English**: Source maps candidate values for PAW3399 register `07:42` (`0x2F` / `0x32`). Hardware acceptance, actual capture rate, and power impact are **NOT VERIFIED**.

### 2.3 硬件移动同步 / Motion Sync（`0D:48` bit0，开 / 关）
- **开了有什么用（ON）**: 源码包含采样同步设置候选；设备端是否执行、采样抖动和轨迹变化均未测量。
- **关了有什么用（OFF）**: 源码选择异步采样候选；半个轮询周期是理想相位估算，不是端到端延迟实测。
- **大白话体感（1000Hz 证据边界）**: 1000Hz 对应 1ms 报告周期；半周期仅是理想相位模型估算，不是实测延迟。同步效果、端到端延迟及主观跟枪差异均未测量，不提供游戏场景推荐。
- **English**: Requests PAW3399 SPI sampling alignment to the 1000Hz polling clock (`0D:48` bit0). Device behavior, tracking jitter, and end-to-end latency are **NOT VERIFIED**; phase estimates are not measurements.

### 2.4 禁用传感器休眠 / Disable Sensor Rest Mode（`00:40` bit7，开 / 关）
- **开了有什么用（ON）**: 源码请求设置 PAW3399 `00:40` bit7；设备是否接受、Rest 状态变化及首帧唤醒延迟均未完成真机验证。
- **关了有什么用（OFF）**: 关闭禁用休眠（原厂默认）：鼠标静止片刻后自动降频进入低功耗待机态，轻微移动即可唤醒。
- **大白话体感**: 该选项旨在请求改变传感器 Rest 状态；首帧唤醒延迟是否变化尚未实测，不作“彻底消除”承诺。
- **English**: Requests a change to PAW3399 Run/Rest control (`00:40` bit7). Device acceptance and first-frame wake latency are **NOT VERIFIED**.

## 3. 离线构建与验证边界 / Offline Build & Validation Boundary

> **仅限离线研究 / Offline research only**：本仓库没有独立真机刷写、功能读回、传感器识别、RAM 重放、断电或官方恢复验收。生成的 Unlock/Rollback 文件均为离线研究候选，不是经验证的设备更新器。
> **不要运行候选 EXE，不要连接设备刷写、降级或恢复，不要执行 USB/HID 写操作。**
> Do not run generated candidates or use them to flash, downgrade, recover, or write to USB/HID devices.

- 允许范围：源码阅读、离线构建、静态分析、模拟测试、文件完整性与 SHA-256 校验。
- NOT VERIFIED：设备是否接受候选包、PAW3399 识别、寄存器访问、RAM 重放及官方回滚效果。
