# chopin 内核构建（红米 Note 10 Pro 5G / POCO X3 GT）

**设备**：Redmi Note 10 Pro 5G（chopin，MT6891 天玑1100，型号 M2104K10AC）
**系统**：MIUI 14 / Android 13
**内核**：Linux 4.14.186（非 GKI）
**Root**：SukiSU Ultra（SukiSU-Nova）builtin-new 分支 + SUSFS 内联 hook
**打包**：AnyKernel3（TWRP 卡刷）

---

## 一键构建

1. 推送代码到仓库 `main` 分支，Actions 会自动开始；也可以在 **Actions** 页面手动 **Run workflow**。
2. 约 40–70 分钟后：
   - 日志末尾 **Summary** 显示内核版本与包名；
   - **Artifacts** 下载 `Kernel-chopin-MIUI14-A13-SukiSU-*.zip`；
   - 同时自动创建 **Release**，可直接分享链接。
3. 把 zip 拷到手机，TWRP → 安装 → 选择 zip → 滑动刷入 → 重启。

---

## 刷机前必读

- 必须已解锁 Bootloader，且当前系统就是 MIUI 14 / Android 13。
- **先备份原厂 boot**：TWRP → 备份 → 勾选 Boot → 存到外置 SD/U 盘。刷坏可 `fastboot flash boot boot.img` 救回。
- 本包是 **AnyKernel3**，只替换 boot 里的内核，不动 dtbo、vendor_boot、super。
- 卡第一屏：长按电源+音量减进 fastboot，刷回备份 boot.img。

---

## 内核配置

| 项目 | 状态 | 说明 |
|---|---|---|
| 非 GKI 4.14.186 | ✅ | 小米开源 chopin Android T 内核树（ChopinKernels/android_kernel_chopin_android_T，分支 T） |
| SukiSU Ultra | ✅ | builtin-new 分支，手动 hook：execve / faccessat / newfstatat / reboot |
| SUSFS | ✅ | susfs4ksu `kernel-4.14` 内联 hook（SUS_PATH / SUS_MOUNT / SUS_KSTAT / SPOOF_UNAME / OPEN_REDIRECT 等） |
| KPM | ❌ | SukiSU 的 KPM 只在 Linux 5.10+ 编译，4.14 会被源码强制编译掉，上游限制 |
| 版本后缀 | ✅ | `4.14.186-B站by吴风数码`（`LOCALVERSION`） |
| 管理器 | 不打包 | 自行安装 SukiSU Ultra 最新版管理器 |

---

## 目录

```
.github/workflows/build_chopin_sukisu.yml   构建流程（Ubuntu 22.04 + proton-clang 13）
Profiles/chopin_miui14_a13_sukisu.env       设备/源码/工具链/SukiSU/SUSFS 参数
Patches/sukisu_hooks.py                     SukiSU 4.14 手动 hook 脚本
Patches/Fix/                                MTK 4.14 + clang 编译兼容修复
defconfigs/chopin_user_defconfig            参考 defconfig
```

## 致谢

构建框架与 MTK 修复脚本来自 **JackA1ltman/NonGKI_Kernel_Build_2nd** 及 **QingMing-S/chopin-kernel-susfs**；内核源码来自 **ChopinKernels**（小米开源）；Root 来自 **SukiSU-Nova**；SUSFS 来自 **simonpunk/susfs4ksu**；打包 **osm0sis/AnyKernel3**。均为 GPL 系许可，二次分发请保留版权信息。
