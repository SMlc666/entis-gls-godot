# Android 触屏版：导入、构建与验收

Android 预设导出的是 **ARM64 运行时**，不包含游戏本体、原版字体、现成存档或商业资源。游戏内的标题、剧情、菜单和弹窗仍由原版 CSX / HostWindow / HostSprite 驱动。首次导入界面是 Android 设置页，不是自建的游戏菜单。

## 安装之后

1. 在手机上准备并解压自己的游戏文件。**选择含 `data1.noa` 与 `system/` 的目录**，不是 ZIP 文件，也不是 `system/` 本身。
2. 打开应用，点「选择游戏目录」，通过 Android 系统文件选择器授权该目录。无需完整存储权限，不会申请持久目录授权，也不会修改或联网传送源文件。
3. 等待进度结束。应用以固定大小的块复制到应用私有目录，需要另外预留约 **2.1 GiB**（取决于所用资源版本）。可取消后重试；下次打开无需重新导入。
4. 成功后进入游戏的原版主菜单。选择「开始」「继续」或「读取」之后才进入剧情。

系统文件选择器可能禁止授权下载目录根部；可把游戏放在本机下载目录的一个子文件夹再选该子文件夹。遇到未下载到本机的文件，请先使文件离线可用。

导入器只读 `data1.noa`、`data2.noa`、`sound.noa`、`voice.noa`、`system/frame.noa`、`system/option.noa`、`system/title.noa` 与 `system/yosuga.csx`；如存在，也会复制 `system/input.xml` 和开场视频 `opening.mei`（也接受 `movie/opening.mei`）。缺少必需文件时不会提交半套资源。导入失败、按返回或被系统终止，都不会覆盖原件或读写存档。省略开场视频时，无法测试视频播放及其前后台恢复。

导入后的游戏文件和运行时存档位于不同目录。已经从旧包放入 `user://game` 的完整游戏也能继续使用。更新 APK 必须使用**相同包名、相同签名**，且版本号不应回退。卸载应用会删除应用内数据，请先备份存档。不要为了替换测试 APK 而随意卸载已有版本。

## 构建 APK

安装匹配的 Godot **4.7** 与 Android 导出模板、Java SDK 和 Android SDK，并按 [Godot Android 导出说明](https://docs.godotengine.org/en/4.7/tutorials/export/exporting_for_android.html) 配置编辑器。原生 codec 构建固定 Android NDK r28b（`28.1.13356709`）和 CMake 3.18+：

```sh
cd godot_port
ANDROID_NDK_HOME="/path/to/android-ndk/28.1.13356709" ./tools/build_android_codec.sh
(cd android/libs/arm64-v8a && sha256sum --check SHA256SUMS)
godot --headless --path . --import
godot --headless --path . --export-debug "Android ARM64" /path/to/Entis-Android-arm64.apk
```

构建脚本可构建多种 ABI，发布预设只选择 `arm64-v8a`；所有 Android 解码使用 GDExtension 中的原生库，不执行 Linux helper。正式签名版本应配置自己的发行密钥并使用 `--export-release`，不要提交私钥或以 debug 签名替代发布签名。项目的公开导出预设排除了原版资源，即使桌面上已执行游戏资源暂存脚本也不应把暂存目录当 APK 交付源。

Android 默认保留系统导航，不启用隐藏系统栏的沉浸模式，避免设备把首次边缘滑动用于唤出系统栏。手游内的返回仍交给当前原版脚本，不模拟侧滑或创建替代菜单。相隔很近的重复系统回调只交付一次。

## 验收边界

`tests/android_import_smoke.gd` 在隔离目录验证路径协议、拒绝无效选择、按块取消、提交中断后恢复、导入文件逐字节校验和不碰原件/存档。Linux 上运行该测试不代表 Android 提供程序授权已经通过。本版本仍需用该 APK 真机验证：

- 全新安装，系统选择文件夹，取消与重试，导入完成后看到原版主菜单；重新打开与升级不再要求导入，旧存档仍可读。
- 标题界面进入开场，确认原版媒体正常播放，再走到第一个真实剧情选择。
- 对话单次点按、设置与记录滑条拖动、层级返回键、两侧刘海与底部手势边界。
- 开场视频、BGM 和角色语音播放时切后台再返回，不跳段、不叠音；一次跨进程存档/恢复。
