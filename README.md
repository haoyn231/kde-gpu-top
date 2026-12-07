<div align="center">
  <h1 align="center">kde-gpu-top</h1>
  <p align="center">KDE Plasma 6 零负担多显卡面板监视器：支持 AMD / Intel（NVIDIA 接口预留），面板预览与弹窗切卡联动</p>
  <p align="center"><a href="README.en.md">English</a> | 中文</p>

  <a href="https://github.com/haoyn231/kde-gpu-top/releases/latest"><img src="https://img.shields.io/github/v/release/haoyn231/kde-gpu-top?display_name=tag&label=Version&color=blue" alt="Version"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Plasma-6-1D99F3" alt="KDE Plasma 6">
  <img src="https://img.shields.io/badge/Qt-6.5%2B-41CD52" alt="Qt 6.5+">
  <img src="https://img.shields.io/badge/Python-3-3776AB" alt="Python 3">
  <img src="https://img.shields.io/badge/Linux-x86__64-informational" alt="Linux x86_64">
  <br>
  <a href="https://github.com/haoyn231/kde-gpu-top/stargazers"><img src="https://img.shields.io/github/stars/haoyn231/kde-gpu-top.svg" alt="GitHub stars"></a>
</div>

---

<p align="center">
  <img width="70%" src="./docs/images/screenshot.png" alt="kde-gpu-top 弹窗：多卡切换条、负载环、显存/共享内存、趋势曲线、自适应传感器与进程占用">
</p>

<p align="center"><sub>多卡切换条、环形负载表、显存/共享内存条、60 秒趋势、自适应传感器网格与进程列表</sub></p>

KDE Plasma 6 面板小程序（Plasmoid）：在菜单栏零负担预览选中显卡的负载与显存（或核显共享内存）占用，点开后可预览全部显卡并一键切换查看各卡的传感器详情与进程占用。

- **零外部 CLI 依赖、零子进程 fork**：纯 Python 标准库直接读取内核 `sysfs`、`hwmon`、`intel-rapl` 与 `/proc/<pid>/fdinfo`，无需安装 `amdgpu_top` 或配置 `intel_gpu_top` root 权限。
- **D3 休眠零唤醒保护**：采集前先检查 `power/runtime_status`，处于 `suspended` 的副卡/独显直接跳过硬件读取，绝不唤醒省电中的显卡。
- **多卡预览与菜单栏联动**：后端一次采集全部 GPU 并各自维护 60 秒历史曲线；弹窗顶部点击任一显卡，弹窗与菜单栏同步切换并按稳定 PCI 地址持久化。

## 支持厂商

| 厂商 | 采集方式 | 权限要求 | 覆盖指标 | 状态 |
| --- | --- | --- | --- | --- |
| **AMD** (`amdgpu`) | 纯内核 `sysfs` + `hwmon` + `DRM fdinfo` | 普通用户 | GFX/Memory/Media 负载、VRAM/GTT、边温/结温/显存温、PPT 功耗、风扇、SCLK/MCLK/FCLK、电压、PCIe、进程列表 | **已支持** |
| **Intel** (`i915` / `xe`) | 纯内核 `sysfs` + `DRM fdinfo` + `hwmon`/`RAPL` | 普通用户（免 root） | 引擎/RC6 负载、共享内存/独立 VRAM、GT 频率、功耗（RAPL uncore / hwmon）、温度/风扇（Arc 独显）、进程列表 | **已支持** |
| **NVIDIA** | `ctypes` 进程内调用 `libnvidia-ml.so.1`（NVML） | 普通用户 | 架构与接口已预留（`providers/nvidia.py`），二期接入 | **二期预留** |

## 功能亮点

- 面板显示「图标 + GPU 负载 + 显存/共享内存占用」（可切换百分比或实际容量）；负载 ≥70% 变黄、≥90% 变红；休眠态显示 `Zzz`
- 点击 GPU 数字按 GPU 占用打开进程列表，点击 VRAM/MEM 数字按显存占用打开，再点一次关闭
- 悬停 Tooltip 展示当前选中卡详情，多卡时顺带列出其余显卡的实时摘要
- 检测到 2 张及以上显卡时，弹窗顶部自动出现多卡切换条，展示每张卡的简称与实时负载，点击即切零延迟
- 弹窗内传感器网格随显卡能力自适应调整（独显 8 格完整指标，核显自动精简为 4 格单行并自动将「显存」标签切换为「共享内存 / 内存」）
- 进程列表采用增量对账刷新，滚动到底部以外位置时自动冻结为静态表格（`已暂停 · 回到顶部`），不打断阅读；点击行展开完整命令行、`PPID`、GTT 与媒体引擎占用
- 全部颜色绑定 `Kirigami.Theme`，明暗主题与系统强调色切换即时生效

## 安装（KDE Plasma 6）

### 方式一：从 Release 安装（推荐）

Release 包是**纯 QML + Python 脚本**，无需编译，也没有外部 CLI 依赖。

1. 系统要求：KDE Plasma 6（Qt 6.5+）、`python3`（仅标准库）。
2. 从 [Releases](https://github.com/haoyn231/kde-gpu-top/releases) 下载 `kde-gpu-top-vX.Y.Z.tar.gz` 和对应的 `.sha256` 文件，并校验：
   ```bash
   sha256sum -c kde-gpu-top-v0.2.0.tar.gz.sha256
   ```
3. 解压到当前用户的 Plasma 小程序目录：
   ```bash
   mkdir -p ~/.local/share/plasma/plasmoids
   tar -xzf kde-gpu-top-v0.2.0.tar.gz -C ~/.local/share/plasma/plasmoids
   chmod +x ~/.local/share/plasma/plasmoids/org.hao.gputop/contents/scripts/gpu-topd.py
   ```
4. 让 Plasma 重新加载小程序：
   ```bash
   systemctl --user restart plasma-plasmashell.service
   ```
5. 添加小组件：右键面板 → **进入编辑模式**（或「添加小组件」）→ 搜索 **GPU 监视器** / **GPU Monitor** → 拖到面板上。

> **从旧版 `kde-amdgpu-top`（`org.hao.amdgputop`）迁移**：由于 v0.2.0 彻底更名为 `org.hao.gputop`，请先在面板移除旧的「AMD GPU 监视器」并删除 `~/.local/share/plasma/plasmoids/org.hao.amdgputop`（或使用源码 `./install.sh` 自动清理），再添加新的「GPU 监视器」。

### 方式二：从源码安装

```bash
git clone https://github.com/haoyn231/kde-gpu-top.git
cd kde-gpu-top
./install.sh --restart
```

开发时可使用软链接安装（改完代码重启 plasmashell 即生效）：

```bash
./install.sh --symlink --restart
```

卸载：

```bash
./uninstall.sh
```

## 开发与测试

```bash
# 单元测试（纯 mock，不依赖真实显卡）
python3 tests/test_backend.py

# 单帧实机采集调试
python3 package/contents/scripts/gpu-topd.py --once

# QML 静态检查
/usr/lib/qt6/bin/qmllint -I /usr/lib/qt6/qml package/contents/ui/*.qml package/contents/ui/config/*.qml

# 离屏渲染弹窗、面板与错误态截图到 docs/images/
./tools/render-preview.sh

# 本地构建 Release 压缩包与校验文件到 dist/
./tools/build-release.sh
```

目录结构：

```text
package/
  metadata.json               Plasma 小程序元数据 (org.hao.gputop)
  contents/config/            main.xml + 配置入口
  contents/scripts/
    gpu-topd.py               多卡采集守护进程入口
    gputop/                   discovery / fdinfo / sysfs_utils / providers (amd, intel, nvidia)
  contents/ui/                main / 面板 / 弹窗 / 进程表 / 图表组件 …
tests/test_backend.py         多厂商后端单元测试
tools/                        离屏渲染工具与 Release 打包脚本
docs/releases/                版本 Release 文档与模板
install.sh / uninstall.sh     源码安装与卸载
```

## 常见问题

- **数字一直不动**：检查采集进程状态 `~/.local/share/plasma/plasmoids/org.hao.gputop/contents/scripts/gpu-topd.py --status`，日志位于 `~/.cache/kde-gpu-top/daemon.log`。
- **Intel 核显功耗显示空白**：部分发行版默认将 `/sys/class/powercap/intel-rapl:0:1/energy_uj` 权限限制为仅 root 可读；其余指标（负载、共享内存、频率、进程列表）仍可正常显示。
- **副卡显示「休眠」**：这是 D3 零唤醒保护机制生效的表现，有程序使用该显卡时会自动恢复实时传感器读取。

## License

MIT，见 [LICENSE](LICENSE)。
