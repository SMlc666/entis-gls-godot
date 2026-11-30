# yzk2godot 原版运行时兼容基线（2026-11-27）

本文件是本轮接续工作的**当前差距基线**，优先于下方所链接的历史检查点；历史记录仍用于解释结论如何形成。这里的优先级是 A01–A20 的当前残余风险，原始交接优先级另列，不把一次内部烟测通过等同于原版运行时兼容。

> **当前产品与 Oracle 政策（2026-11-30）：** yzk2godot 是独立、跨平台的 EntisGLS/GLS3-compatible runtime；CSX VM、Host API、VFS、renderer 与 codecs 均由项目维护，Godot 是渲染/平台层。官方 GLS3 Runtime/SDK 仅是 Reference Oracle，不是产品依赖或发布前提。官方 Oracle 的获取、构建、执行与差分只能在 CI 进行；不得在开发者机器上运行官方组件，也不得分发未经授权的官方源码/库。原始 NOA/CSX/MEI/ERI/MIO 游戏资源严格只读并遵守适用许可。对本次检查的 tracked workflows 与 GitHub 可见分支 metadata，未发现官方执行/差分 job 或证据；这不代表对私有外部基础设施的判断。当前 `asset-free-runtime.yml`、`tone-pixel-ci.yml` 仅覆盖项目自运行时、codec 与 pixel 行为。检查到的 current-head push/PR runs `46335925396`、`46335925383`、`46335931235`、`46335931273` 都是 self-runtime-only evidence，不是官方 parity 证据。Oracle pipeline/input 缺失是验证阻塞，不是产品依赖或移植官方 Runtime 的指令。

**Oracle 预检更新（2026-11-30）：** [`.github/workflows/oracle-readiness-preflight.yml`](../../.github/workflows/oracle-readiness-preflight.yml) 仅是手动 `workflow_dispatch` metadata shape 预检；不会访问或运行任何官方 artifact/runtime，当前也不存在官方执行/差分 job 或证据。字段语法通过不代表批准/授权、来源可信、runner 就绪或 parity。实际的授权输入、隔离 runner、许可/来源与 harness/scenario 阻塞仍未解决；Oracle 获取与执行仍仅允许在 CI。详见 [Oracle 预检范围与阻塞项](oracle-readiness-preflight.md)。

## 快照、证据标准与只读边界

- 仓库：PR 分支 `compat/native-runtime-audit`，本轮补充的基线提交为 `59a83684b90dbe0b898e1cdd7dc864b58ed59610`。本文记录该提交后的 Host command dispatch、VFS 存在性查询与回归结果；`.pi/` 是本地 Goal/session state，不是游戏资源或产品代码，也不纳入提交。
- 目标游戏副本：`缘之空（全cg步兵版）/`。原始 `system/yosuga.csx`、`data1.noa`、`opening.mei` 在本轮测试前后 SHA-256 完全一致：
  - `system/yosuga.csx`: `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`
  - `data1.noa`: `d324c49ed4a80108f68aabaf7a202ec31d1b8f64075918f136944e72ec919831`
  - `opening.mei`: `9509dc23f0060f0ac98b67a3d7c3331bc0a0efc95450c8e0f311c51c592bf137`
- **全部原始 NOA/CSX/MEI/ERI/MIO 文件严格只读。** Story/title/save 测试配置到 `user://test_saves/` 的隔离目录；媒体 smoke 只读游戏归档和影片。上述哈希比较证明本轮选定烟测没有改动这三份代表性原始资源，不代替对每次未来运行的哈希检查。
- 本轮环境为 Godot `4.7.stable.official.5b4e0cb0f`，Linux codec `godot_port/tools/bin/linux/libyzk_codec.so` 存在。
- **兼容性证据分级：** 0=无行为/桩/绕过原始脚本；1=项目 VM/宿主路径运行或通过内部烟测；2=真实原始脚本/资源触发行为，并与原版 SDK/runtime 的单项输出对照；3=端到端原始脚本流程与原版参考一致且有回归。内部自测、原始 CSX 被自研 VM 执行、或与非官方解码器做 codec differential 均不能单独支持 2/3。
- 本轮并行的三份 Luna 只读审计分别覆盖 VM/存档/队列、UI/compositor、媒体/资源/API；发现均按当前代码和测试状态核对。现有 `native-runtime-trajectory.md` 是多日期历史记录，不能孤立引用其中旧快照。

## 主要路径现状

| 路径 | 当前证据 | 当前结论 / 未覆盖项 |
|---|---|---|
| CSX 载入与 VM | `vm_safety_smoke.gd` 用真实 `yosuga.csx` 验证解析/指令边界；`vm_sync_call_smoke.gd` 验证合成 VM 行为。 | 实际游戏仍由自研 GDScript `CsxVM` 执行；不是官方 Cotopha `ECSContext`。官方 VM 接入和差分仍未证明。 |
| Title / Config / Appreciation | `native_title_player_smoke.gd` 通过，执行真实 CSX `Title()` / Appreciation；Title 的 `ID_CONFIG` 显示原版 `ID_PAGE_CONFIG`（532×552）；Story 设置入口另由 `native_story_config_smoke.gd` 验证 `ConfigWindow::run`；`title_saveload_smoke.gd` 还通过原版 Continue → `LoadSaveWindow::run` → `Confirm` 加载 Save003 并恢复 `ScenarioLoop`。 | 这些仍是原版脚本在自研 VM 上运行；不能证明官方 runtime 语义。Story Escape 的设置入口仍打开项目自有 fallback modal；`native_menu_config_smoke.gd` 覆盖的是该 fallback，而非原版 CSX ConfigWindow。 |
| Story 消息与选择 | `native_story_compositor_smoke.gd` 到达真实 `00_Z000` MessageSprite/HostWindow，检查文本、渐显状态和 10 个按钮；`native_story_selection_smoke.gd` 到达 `00_Z005` 的原版 `AdvScreen::startSelect`，选择后 `selectResult=1`。 | 成功证明了自研 VM 上原始 CSX 的部分窗口树与选项闭环。输入由测试合成按钮触发并提供逻辑光标位置；物理鼠标/键盘、官方 Cotopha 差分尚无证据。`native_story_save_cross_process_smoke.gd` 使用与原始资源 SHA-256 清单一致的只读 staged tree 验证 `ID_SAVE` → `ID_PAGE_SAVE/ID_SELECT04` 写档及独立 child2 的 Title Continue/Confirm 恢复（输入为程序注入的 `InputEventMouseButton`，不是物理鼠标）；shell runner 对有效源目录仅在建立 baseline 后于所有退出路径重算 content+metadata，缺失/无效/路径组件或树内含 symlink 的输入在 runtime 前拒绝（这些 pre-baseline 拒绝不声称已作 manifest 对比）；`asset_readonly_guard_failure_smoke.sh` 覆盖 synthetic symlink rejection、missing-Godot/user 与 child-failure；此前 QSave smoke 仅证入队/唤醒，不证实实际写盘。 |
| 立绘/动画/compositor | Story 测试证明 HostWindow 消息树渲染及显式 `SetBustup`/`AdvScreen::update` 探针被单一路径显示。 | 探针不是自然剧情事件；自然场景的 bustup 附着、跨模式/转场、裁剪/混合/逐像素原版对照仍未证明。Godot CG/temp/unattached-bustup 回退节点仍存在。 |
| 音视频 | `mei_playback_smoke.gd` 通过；`mei_fullstream_smoke.gd` 已修正为接收游戏目录与隔离存档，本轮完整解码 2520 个视频记录通过（28.49 秒）。 | 这是项目内 MEI 解码/播放验证。官方 SDK 的像素、PCM、时序差分仍缺；Audio Dummy 不能证明硬件音频时钟同步。其他 MEI 变体覆盖不完整。 |
| 存档/读档 | `save_storage_contract_smoke.gd` 覆盖项目 JSON 原子提交/备份恢复；`bustup_smoke.gd` 用真实 CSX QuickSave/QuickLoad 检查 continuation、BGM07、环境声和 `isLoad`；`title_saveload_smoke.gd` 用原版 Title Continue、LoadSaveWindow 卡片与 Confirm 载入 Save003，并以场景字段变异验证还原。 | Save003 由项目 `AdvPlayer.save_to_slot()` 写入，随后由真实 CSX Title/Load 流程读取；新增 `native_story_save_cross_process_smoke.gd` 以原版 Story UI 写入 byte-identical 的只读 staged resource tree，并由独立 child2 恢复；仍不是 Cotopha 原生存档格式/官方 runtime 兼容证明。 |
| 官方参考验证 | 当前 `adv_player.gd` 将脚本装入项目自有 `CsxVM`；官方 Cotopha 执行/SDK differential 尚未完成。此前获取的 SDK 资料及其路径是历史审计背景，不构成运行授权或产品组件。 | **未解决的验证/证据缺口，不是产品架构缺口。** 当前没有可信官方执行/差分证据；未证明的官方语义不得由静态源码声明、项目实现或自研 VM smoke 推断，也不得声称官方 parity。若某项兼容性声明必须依赖 Oracle 才能裁定，应在授权输入获批后仅经 CI 获取证据。 |

## A01–A20 差距表

“交接优先级”来自上一轮问题表；“当前优先级”按本轮残余风险保守分级。标为“已解决”的只表示所列自研实现契约有回归覆盖，不表示已达到官方 Cotopha parity。

| ID / 原交接优先级 | 当前优先级 / 状态 | 当前证据（代码 / 测试，证据强度） | 剩余缺口与关闭验证 |
|---|---|---|---|
| **A01 输入等待阻塞原始菜单命令** / P0 | **P1 候选风险（非已证实的官方契约违例）；项目调度及分派链已覆盖，flush/物理输入语义未确认** | `adv_player.gd:925–930,959–962` 在等待输入时允许活动窗口有命令就继续 VM；`host_command_queue.gd:35–46,123–164` 有 scope/FIFO/容量/关闭；`native_story_compositor_smoke.gd` 与 `native_story_selection_smoke.gd` 用真实 CSX 验证命令唤醒/消费（输入为合成触发）；`host_command_queue_smoke.gd` 覆盖队列本身；`host_flush_integration_smoke.gd` 通过 CsxVM 的 HostWindow dispatcher 测 push→FlushCommandQueue→GetCommand；dispatch 按窗口 ID 精确隔离，只有 `-1` 是全局哨兵（Godot instance ID 可为负，不能用 `<0` 判断）；CSX mode-2 `GetJoyButtonPushed` 成员调用中，`argc=2` 包含 `HostInputFilter` receiver（`args[0]`）和一个显式方法参数（`args[1]`）；窗口归属从 `OpenFilter.window_ref` 解析。测试覆盖 HostWindow 与 CSX mode-2 `HostInputFilter` 成员调用/活动过滤器的同窗/跨窗路径（含 `during_activation`）、窗口销毁清理和新 scope reset。该测试锁定本项目调度/no-op flush 策略，不证明原版语义；官方 Native Cotopha 声明仅确认接口/签名，未定义 flush 效果或物理输入/事件时序；静态调用点不证明运行时可达，真实 CSX smoke 的输入为合成触发，不构成官方 parity。 | `HostWindow.flush_command_queue` 当前返回 0 并保留已入队命令（`csx_host.gd:2695`，仅为项目行为），原始 CSX 有 40 处调用；物理输入时序及 SDK flush 语义未确认。需官方参考输出后才能变更 flush 行为；物理鼠标/键盘时序另行验证。 |
| **A02 Story 对象/纹理泄漏** / P0 | **P2：100 次同进程资源计数稳定但静态内存增长未归因；正常 GUI 退出未验证** | 移除未挂接 Button 后早期 ObjectDB/RID 报告曾停止。进一步复跑发现：没有 audio-drain 的 selection 测试在部分退出时报告 4 个对象；verbose 给出 2 个 `AudioStreamWAV` 与 2 个 `AudioStreamPlaybackWAV`。`native_story_selection_smoke.gd` 现在显式调用幂等的 runtime shutdown、释放 AdvPlayer、等待一帧和 250 ms；之后 3 次普通 + 1 次 verbose selection smoke 均无 ObjectDB/RID warning。`story_lifecycle_smoke.gd` 默认运行 3 次、可用 `Y2K_STORY_LIFECYCLE_SESSIONS` 配置到 100 次真实 `00_Z000` CSX 会话；100 次均到达输入等待并完成 shutdown/drain，Host/VM WeakRef 清空，Host registries、缓存/LRU、音频播放器、事件队列为空，Object/Resource/Node 计数均保持 1558/22/1。`MEMORY_STATIC` 从 68,358,418 增至 69,395,646 字节（+1,037,228；全样本 OLS 约 11,874.55 字节/会话），只作引擎静态分配诊断，原因未知，不证明泄漏或 RSS 增长。11 项原始资源 manifest 前后相同。首轮回归中 `native_story_compositor_smoke.gd`、`native_title_player_smoke.gd` 与 `native_resource_error_contract_smoke.gd` 立即退出时也出现 2 个 ObjectDB 实例；verbose 将 compositor/title 两项定位为一对 `AudioStreamWAV` / `AudioStreamPlaybackWAV`。三项测试现均显式 runtime shutdown 并等待 process frame + 250 ms AudioServer drain，`--verbose` 复跑不再出现 ObjectDB/RID 实例警告。`title_saveload_smoke.gd` 改为所有 67 个失败出口和成功出口共用 `_finish()`：shutdown runtime、queue_free、等一帧与 250 ms 音频 drain 后才清理隔离 save dir/退出；独立 Luna 复核未发现问题。修复前 4 次诊断有 2 次报告 4 个对象（2 `AudioStreamWAV` + 2 `AudioStreamPlaybackWAV`）；修复后 3 次 verbose 复跑均无 ObjectDB/RID。另有 `main-scene-boot --quit-after 240` 到达真实首行/SE270 的 3 次 verbose 运行，2 次报告 1 个 `AudioStreamWAV` 与 1 个 `AudioStreamPlaybackWAV`，1 次未报告；强制退出时音频仍活动、没有显式 drain，不能由此判定生产期泄漏或断言警告无害。Orphan StringName（7–8 个）及强制退出诊断均保留为 P2。2026-11-30 的一次后续 100-session 同进程诊断尝试被用户报告触发 OOM，但无可复核日志/退出码；不计为通过，详见下文。 | 100 次 Story lifecycle 中对象/资源/节点计数不漂移且被测 Host/VM WeakRef 每次归零；但 `MEMORY_STATIC` 有约 1,037,228 字节增长，必须保留为未归因 P2，不能据稳定对象计数断言全局无泄漏。title-save/load 的 3 次修复后 verbose 运行无 ObjectDB/RID。`--quit-after` 强制退出中的音频对象警告单独保留为 P2 测试/退出诊断，不作为生产期泄漏的证明。当前尝试以 Godot 4.7 + Xvfb/llvmpipe 启动原游戏和无扩展的最小控制项目都在场景就绪前因 signal 4/SIGILL 崩溃；这说明当前 GUI 测试环境无法给出正常窗口关闭结果，不能算 app-close 通过。以上不等于全局 RSS/资源零泄漏；orphan StringName、静态内存增长与 ObjectDB 泄漏是不同诊断。后续仍需在可用显示环境验证正常 app-close、用 RSS/native/GPU 计量复查增长、覆盖媒体解码失败清理路径及非 Dummy audio driver。 |
| **A03 CSX 构造函数错误传播** / P0 | **已解决（自研 VM 契约）** | `csx_vm.gd:644–712,876–880,919–925` 在构造失败时返回显式创建错误，不继续伪造对象；`vm_sync_call_smoke.gd:111–148` 覆盖失败/超时构造。合成 VM 测试，非官方 runtime 对照。 | 仅当官方 Cotopha 接入/差分时再关闭原版构造语义差异；保留可能已有副作用的错误诊断。 |
| **A04 存档恢复遗漏精灵/音频状态** / P0 | **P1，项目自研保存/恢复路径有实际资源回归；官方语义未确认** | 除 schema v7 与 envelope 恢复外，`bustup_smoke.gd` 通过真实 CSX QuickSave/QuickLoad 验证 `scObj.scenarioCall`、`isLoad=-1`、BGM07 和 SE270 在 `ScenarioLoop` 后恢复；`title_saveload_smoke.gd` 通过原版 Title LoadSaveWindow/Confirm 载入 Save003，并在确认前篡改内存中的 `scenarioCall`，断言读档恢复保存值并将该 continuation 作为 `ScenarioLoop` 参数。 | 以上仍是项目 JSON/Host 与自研 VM 的结果。缺官方 Cotopha 对照；原版 Story UI 写档与独立进程恢复已由 `native_story_save_cross_process_smoke.gd` 覆盖；完整精灵树和所有活动音频通道仍未覆盖。保持 P1 parity 风险，不把自研烟测解释为原版兼容已关闭。 |
| **A05 备份恢复只覆盖部分失败** / P1 | **已解决（项目自有存档格式的已测场景）** | `csx_host.gd:4386–4445,4455–4489,4773–4780` 原子保存、主备候选、阶段化恢复；`save_storage_contract_smoke.gd:420–450,508–535` 覆盖主文件损坏/语义无效时回退。合成 fixture。 | 不等同原生存档格式兼容；继续用真实 UI 路径测试用户操作和崩溃恢复。 |
| **A06 新旧渲染路径重复/分叉** / P1 | **P1 候选未关闭；双路径架构仍存，但未证明同一表面重复绘制，也未发现可安全删除/合并的路径** | Luna 只读审计 `task-67`：`adv_player.gd:417–470,475–554` 构建旧背景、CG/temp、5 个 bustup rect 与 DialogueBox/按钮；`:1092–1248,1943–1971` 更新旧 bustup/CG/temp 并同步 MessageSprite 到隐藏 fallback；`:2763–2827` 把 HostWindow roots 投影至 wrapper，非空 Story tree 时隐藏 DialogueBox、结束后恢复；无覆盖 viewport 的 surface 时背景 fallback 仍可见，`:2616–2624` 仍有 Title fallback。`native_story_compositor_smoke.gd:72–84` 证明真实 Story message tree 当前不双绘；`:212–219` 与 `bustup_smoke.gd:89–97` 只用显式 bustup 探针，未证明自然场景/转场挂接；`native_adv_screen_sprite_smoke.gd` 现用原始开场 `B27A.eri` 断言同一 HostSprite 在 Story HostWindow 中恰有一个可见 wrapper，Adv CG fallback 不持有其 texture/material；对未带 effect、mesh warp 或独立 alpha mask 的单 CG 路径，验证活动 tone-LUT 参数 handoff（含 intensity/filter/flags）、LUT 替换/关闭释放及 HostWindow↔fallback detach/reattach。另有互不组合的合成 TileImage 与独立 alpha-mask fixtures，以及 shutdown/stale-wrapper/temp WeakRef 检查。它证明的是自研 scene ownership 与 shader 引用状态，不是像素输出，也不覆盖自然 Bustup/Temp/所有模式或官方渲染。故分类为分拆的 renderer ownership，不是已证实重复绘制。生命周期方面，HostWindow roots、wrapper 节点/纹理及绑定 `HostSprite` 的回调持有引用；stale HostWindow/Adv-temp renderer 在 `queue_free` 前会隐藏、解除父节点并清除纹理/材质引用及 shader texture uniforms，shutdown (`adv_player.gd:_shutdown_runtime_session`) 断开回调并清空 renderer map/cache。`native_adv_screen_sprite_smoke.gd` 对 stale temp 与 shutdown fixture 检查弱引用释放；`story_lifecycle_smoke.gd` 对 100 个 Story 会话检查 Host/VM 弱引用和对象计数。它们不证明整个场景立即释放、跨进程 RSS 有界或全局零泄漏。 | 当前证据下不做渲染器删除/合并。仍需覆盖自然 bustup、CG/temp、fallback 与 Title/Story/Config/SaveLoad/Appreciation/recollection/error 等模式和转场，逐面断言 exactly-one-visible-owner，并核对输入/可见性；补原版参考帧对照。重复会话检查 wrapper、信号闭包、纹理/材质引用与 audio drain；不要把 deferred cleanup 写成即时释放保证。官方参考渲染仍缺失。 |
| **A07 背景覆盖检测错误** / P1 | **P2，逻辑已改、视觉差分未证** | `adv_player.gd:2765–2800` 递归考虑变换、继承可见/不透明度和表面；`native_story_compositor_smoke.gd:242–299` 测变换覆盖及按钮多状态纹理不透明度。真实 CSX compositor 路径通过。 | 组合裁剪、Z 顺序、blend、透明像素和实际输出还未与官方渲染对照。增加像素级 fixture 与原版参考捕获。 |
| **A08 精灵命中与显示变换不一致** / P1 | **P2，几何变换已覆盖；命中掩码未证** | `csx_host.gd:1938–1974` 逆变换到精灵局部坐标并检查父链可见/透明；`native_sprite_methods_smoke.gd` 覆盖旋转命中/假阳性。Story 选项实际 CSX 流程使用逻辑坐标，不是物理指针。 | `hit_transparency=true` 目前没有消费者；父子组合、零缩放、alpha hit mask、实际鼠标/触屏需要测试；透明像素语义应先核对 SDK。 |
| **A09 焦点覆盖按钮选中状态** / P1 | **P2，自研状态修复已测** | `csx_host.gd:2544–2563` 将 `has_window_focus` 与 checked/pushed 状态分开；`native_sprite_methods_smoke.gd` 覆盖选中态跨焦点变化。 | 原版键盘导航、hover/pressed/focus/checked 纹理优先级和多窗口切换需真实交互/SDK 参照。 |
| **A10 命令队列缺生命周期约束** / P1 | **P2，队列自身已解决；集成边界未全证** | `csx_host.gd:2876–2925` 管理 scope 和入队，`host_command_queue.gd` 丢弃 stale token、窗口/精灵事件清理并在 shutdown 后拒绝；`host_command_queue_smoke.gd` 全部通过（内部 fixture）。 | 原始窗口切换/销毁和 Godot 物理输入的队列时序未全覆盖；继续从真实菜单到切换/关闭的集成测试。 |
| **A11 文本转义、渐显、字体状态** / P1 | **P2，基础行为部分验证** | `adv_player.gd:3217–3242,3340–3352` 处理转义、渐显、fade 和字体 override reset；`native_story_compositor_smoke.gd` 用真实 MessageSprite 检查解析文本/reveal count 和字体重置。 | 复杂 BBCode/literal brackets、字体 fallback、换行/对齐、跨语言字形、fade 时序无原版差分。构建覆盖矩阵和参考截图/行为测试。 |
| **A12 控件类型变化未同步** / P1 | **P2，动态变化尚未证明** | `adv_player.gd:2899–2930` 在新建 wrapper 时按类型创建 Button/slider/texture control；之后主要更新现有节点状态（`:2990–3024`）。`native_form_page_smoke.gd` 读取真实 title/frame NOA 皮肤数据，但直接构造 synthetic HostSprite/form-page fixtures；只测创建后的控件，不证明原始 CSX 表单流程或后续类型切换。 | 先审计原版 API/CSX 是否在 wrapper 已创建后改变 control type；若可达则实现类型切换并添加回归，否则记录“不可达”的静态/实际脚本证据。 |
| **A13 原生设置与项目 fallback 设置一致性** / P1 | **P2，双路由已明确；跨路由语义未证** | 原始 `ID_CONFIG` 在 Title/Story 都进入 CSX `ConfigWindow`；`native_story_config_smoke.gd` 执行 Story `ID_VOL_BGM` 通知并验证 `cnfObj.volBgm` 按滚动位置/256 更新。Escape 路径（`adv_player.gd:1038–1043`）仍打开明确标识的项目-owned fallback，使用 `settings_state` / `player-settings.json`（`:3875–3954`）。它们是两个可见路由，但现有证据未证明具体状态冲突；fallback 的自运行时结果也不能证明原版 `config.dat` 语义。 | 保留为 P2 互操作问题；后续明确 Escape fallback 与原生 Config 是独立 convenience state 还是需要共享值，再针对跨路由/重启设计测试。无官方参考时不宣称 `config.dat` parity。 |
| **A14 HostFile 原生流接口缺口** / P1 | **P1 候选：静态 Story 调用点有项目实现缺口；Native File 契约与 parity 未证** | 原始 `system/yosuga.csx` SHA-256 `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`：`MessageFrame::output` 函数 @`0x2DD83` 在调用点 @`0x2E29F` 调用 `OutputLogText`；`OutputLogText` 函数 @`0xAC83` 执行 `File.Open(path,4)`、失败重试 mode 5、`Seek(0,2)`、`WriteText(text)`、`Close`。静态调用者包括 `AdvScreen::hitret` @`0x144FD`、`AdvScreen::changeStyle` @`0x19837`、`LeaveLoad` @`0x307AF`；这证明静态字节码调用点，不证明任一 runtime 执行。项目 `csx_host.gd:2738–2769` 接受 mode 0/1/2/5、拒绝 4，Open 仅记逻辑状态而不打开字节流；`csx_vm.gd:2438–2469` 无 Seek/WriteText dispatch，unsupported 通过 `:1370–1375,2063–2068` 失败。便捷 `OutputLogText`（`csx_host.gd:2801–2830`）是不同的 append/line 语义。`save_storage_contract_smoke.gd:468–490` 只覆盖 HostFile helper，`host_unsupported_api_smoke.gd:18–63` 仅测通用 unsupported，不覆盖该序列。 | 官方 EntisGLS 4.07.03 ZIP 与选定源码已在仓库外 `/root/reference-sources/entisgls-sdk-selected` 获取。Archive-relative `Cotopha\Include\cotopha\stdtype.ch:9–17,26–90` 声明 Seek origins、mode 常量/签名及 File/WriteText prototypes，但未定义 Native `File::Open` 具体 mode/error 语义或 `WriteText` 编码/默认值/返回语义；`Cotopha\Source\common\sakura\ssys_file.cpp:621–631` 显示 `__COTOPHA__` 委派给 `File::NewOpen`，其实现未定位。该文件中的非-Cotopha `SFile` 是另一 backend，不能作为 Native 契约。未运行官方 runtime 或 differential。项目 runtime 的一份有界真实 Story trace 记录于 [`a14-runtime-reachability-2026-11-28.md`](a14-runtime-reachability-2026-11-28.md)：在开场 16 行 flow 中未观察到该 File 流序列（这不证明不可达）。2026-11-30 的 Story config/selection follow-up（[报告](a14-runtime-reachability-followup-2026-11-30.md)）动态进入 `MessageFrame::output`，但没有观察到 `OutputLogText` 或 A14 File 序列；结论仅限两条项目自运行时路径，不排除其他路径。官方语义和 parity 仍未证实。保留 P1 候选，不据此改变语义或声称 parity。 |
| **A15 同步 VM 调用共享状态契约未确认** / P1 | **P1 风险候选；非已确认的官方契约 P1 缺陷** | `csx_vm.gd:736–818,821–871,890–893`：`call_address_sync` 保存/恢复选定控制子集：`ip`、halt、return IP、浅复制的参数/栈数组根、返回值、同步标志及 cooperative-sleep 字段。`last_error`、`executed_instructions`、confirmation 字段、global/data tables 与 host 不在快照中；其遗漏本身不证明设计缺陷或意图。浅复制可保留嵌套引用。`vm_sync_call_smoke.gd:10–185` 和 `vm_cooperative_sleep_smoke.gd:10–77` 仅覆盖合成的选定情形，不穷尽字段、生产调用者状态或官方 parity。 | task-54 仅搜索 8 个选定 SDK 文件，未找到权威同步调用契约；无官方 runtime differential。未测得泄漏，浅引用路径也不证明存在泄漏。A15 保留为项目跟踪的 P1 风险候选，而非已证实官方契约缺陷；语义变更须先取得权威契约或官方参考运行确认。 |
| **A16 视频追帧无每帧预算** / P2 | **P2，开放** | `adv_player.gd:1585–1660` 按过期帧同步解码；限制最多到影片帧数而非每帧小预算。fullstream 证明功能，不证明帧延迟。 | 大 delta/audio lag 下测单帧工作量和最长帧耗时；若限预算需证明最终追帧行为与原版一致。 |
| **A17 全量逐帧渲染同步成本** / P2 | **P2，开放** | `adv_player.gd:871–940,2698–2738,2882–2892` 每帧并在 VM batch 后递归同步 HostWindow 并清理 stale wrapper；没有 dirty/revision early-out 证据。 | 对大型树采样 visit 数和帧时间，增加“不变树不重复同步、变更仍重绘”测试；若优化，须保留 VM batch 后的 compositor sync，除非用有证据的 dirty/revision 语义替代。 |
| **A18 内存预算未覆盖全生命周期** / P2 | **P2，部分** | `csx_host.gd:32–50,3477–3513` 有图像/声音 cache 限额，但注释明确不包含 sprite/player/GPU/active decoder 保留；native MEI 256 MiB 是 estimated working-set 而非 RSS。新增 100 次原始 Story 会话压力测试中，Object/Resource/Node 计数稳定且被测 Host/VM 与缓存/队列引用归零，但 `MEMORY_STATIC` 增加 1,037,228 字节（约 11,874.55 字节/会话线性拟合）；它不是 RSS/native/GPU 计量，根因未定。`resource_read_limits_smoke.gd`、MEI codec smoke 覆盖组件边界。后续一次配置 100 sessions 的单进程尝试被报告 OOM，详情见下文；该尝试没有可复核结果，不能替换已有 100-session 证据。 | 定义全局预算与所有者；复核 `MEMORY_STATIC` 增长是否在 warm-up 后平台化，并采集独立进程 RSS/native buffers/GPU（可行时）；在完成前保留 P2，不以稳定 ObjectDB 计数声称 leak-free。 |
| **A19 未实现 Host API 假成功** / P1 | **代表性 dispatch 已解决；完整清单与官方语义差异未闭合，仍为 P1 候选** | `csx_vm.gd:1445–1451,1993,2014–2018` 令未实现全局/成员调用报错且不压入伪造返回值；`host_unsupported_api_smoke.gd` 通过。`UpdateWindow` 的唯一静态 mode-5 调用会命中 Host 的 handled-0/no-op；每个 VM batch 后同步 compositor 是独立 self-runtime 行为，不等价于该 API 本身执行 redraw，也不证明 Native 语义。原始 CSX 静态 inventory 另有 `Refresh` mode-2 5 处、`UpdateRect` mode-2 1 处；前者在 `csx_vm.gd:2507–2508` 返回 0，后者经 `:2531–2532` 到 `HostWindow.update_rect()`（`csx_host.gd:2694–2695`）返回 0；`UpdateWindow` Host fallback 位于 `csx_host.gd:4184–4185`。2026-11-30 Luna 只读 A19 复核确认 `tools/audit_native_api.gd` 的 `AUDITED_METHODS` 是选择性名单，不是完整 native API 清单；该工具的 `all_calls` 现已补出完整的静态 name×encoded-mode 计数（见本节复核）。但它不提供逐指令 receiver provenance 或 indexed CSX function / Host fallback 的精确分类，也不证明动态可达性、已有测试覆盖或官方行为。三处 no-op 是已定位的项目 adapter，不是已证实的官方兼容实现；审计未证实新增的可达核心假成功，但也不足以关闭 A19。真实 Story `ID_CONFIG` 流程覆盖 `File::IsExisting(".mio")` 的可选资源缺失：`native_resource_error_contract_smoke.gd` 检查 Host predicate、HostFile 和 CSX handler 均返回 false 且保留前一诊断，`native_story_config_smoke.gd` 检查原始 CSX 在自研 VM 上执行后没有残留该 miss 诊断；这仍是自运行时证据。不得以同名 helper API 推定 native receiver 方法等价，也不据静态引用推测改语义。 | 补齐只读原始 CSX 的完整调用点→VM/Host dispatch crosswalk，并只对确认可达且可获得可信契约的差异实施修复；现有代表性 synthetic 测试与未实现 API 的显式失败测试不能替代全量清单或官方 runtime 对照。 |
| **A20 存档缩略图边界** / P1 | **P2，主要边界已覆盖** | `csx_host.gd:4296–4341` 限制 16 MiB 文件、PNG IHDR 最大尺寸/像素数并在解码后复核；`thumbnail_bounds_smoke.gd:13–63` 测有效图、超尺寸 IHDR、hash。 | 对截断/畸形/边缘 PNG 扩展 fixture 或 fuzz；确认 Godot 解码器瞬时内存边界。 |

## HostSprite.Release 动画生命周期修复（2026-11-28）

独立只读审计确认一个自研 HostSprite 生命周期缺陷（P2）：`Release()` 清理显示图像但未停止活动动画或释放其帧/序列；Host animation advance 因而可重新创建 image/texture。`HostSprite.release()` 现调用 `end_animation()`、清空帧/尺寸/序列并重置动画计时与索引，同时保留原 Release 返回值。资产无关的 `host_sprite_release_lifecycle_smoke.gd` 以合成 Images、WeakRefs 和 release 后 host advance 覆盖释放、注册移除、无资源复活及幂等性；配合 `resource_lifecycle_smoke.gd` 检查 HostResource 路径。

从仓库根目录复现（headless Godot，无游戏资源）：

```sh
godot --headless --audio-driver Dummy --path godot_port --script res://tests/host_sprite_release_lifecycle_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/resource_lifecycle_smoke.gd
```

这是项目自运行时生命周期修复证据，不证明 Native Cotopha 语义或 parity。

## 本轮可复现验证

以下全部在 Godot 4.7、headless、Dummy audio 下运行；括号说明资源证据类别。命令模板均从仓库根目录执行：

```sh
godot --headless --audio-driver Dummy --path godot_port --script res://tests/vm_safety_smoke.gd -- '<game-dir>/system/yosuga.csx'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/vm_sync_call_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/host_command_queue_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/host_flush_integration_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/host_unsupported_api_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/native_sprite_methods_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/thumbnail_bounds_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/save_storage_contract_smoke.gd
godot --headless --audio-driver Dummy --path godot_port --script res://tests/native_story_compositor_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/native_story_selection_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/story_lifecycle_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/native_title_player_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/native_form_page_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/mei_playback_smoke.gd -- '<game-dir>'
godot --headless --audio-driver Dummy --path godot_port --script res://tests/mei_fullstream_smoke.gd -- '<game-dir>'
```

主会话本轮运行的上述 15 项最终均 exit 0（`mei_fullstream_smoke` 曾先因硬编码旧机器路径 `/mnt/sdb1/devs/yzk2godot/...` 失败；现已改为读取参数/`YOSUGA_GAME_DIR`，使用隔离 save dir、等候播放器初始化并核对 CSX/NOA/MEI 哈希，随后全 2520 帧通过）。其中队列/VM/缩略图/存档及新增 HostWindow flush 集成测试是合成 fixture；Story/title smoke 通过自研 VM 执行真实 CSX，form-page smoke 读取真实 NOA 皮肤数据但使用 synthetic HostSprite/form fixtures，MEI smoke 读取真实影片；均不是官方 Cotopha 差分。初始 selection 退出 warning 的 verbose 日志定位为两条 `AudioStreamWAV`/两条 `AudioStreamPlaybackWAV`。改用显式 shutdown、释放节点、等候一帧及 250 ms 音频 drain 后，selection 的 3 次普通+1 次 verbose 复跑无 ObjectDB/RID warning；`story_lifecycle_smoke.gd` 又在同一 Godot 进程通过 3 次真实-CSX Story 启动/输入等待/销毁循环。verbose 仍报告 7 个 orphan StringName；其与 ObjectDB 泄漏是不同诊断，当前不视为 P0 泄漏证据。

## 接续验证补充：Title 读档交接与独立复核

本节回顾的 Title 读档交接最初基于 `compat/native-runtime-audit`、HEAD `4fb1982` 的工作树快照；其后续进展已提交到 `59a8368`。以下证据保留该历史基线背景，当前 Host dispatch 与 VFS 增量见本页后续小节。

- `adv_player.gd::_try_resume_native_title_load()` 只在 Title 执行原版 `EnterLoad` 且 `scObj.isLoad == -1` 后进入待交接状态，并等待 `EnterLoad`、`Load`、`NormalLoad`、`QuickLoad`、`LoadSaveWindow::loadsave`、`LoadSaveWindow::run` 与 `Confirm` 均离开调用栈；成功交接要求 `scObj.scenarioCall` 非空，随后清理旧 VM 栈并从 `ScenarioLoop` 以保存的场景名恢复。`load_from_slot()` 对无场景 continuation 的保存同样显式失败，不再悄悄回退到 `start_scenario`。
- `title_saveload_smoke.gd` 保存 Save003 的原始 `scObj.scenarioCall`，在原版 Confirm 的 Yes 前把内存值改成测试标记，断言 native Title Load 恢复了保存值、`ScenarioLoop` IP 和待传参数；之后继续通过剧情输入等待。`bustup_smoke.gd` 的 QuickLoad 用例还验证 BGM07 与 SE270 在 ScenarioLoop 继续后启动。以上是 self-runtime 集成证据，不是官方 Cotopha 差分。
- `_is_match_usage()` 保留原始捕获文本而非转整数：`native_title_player_smoke.gd` 验证 Appreciation 页码捕获 `"1"`，`title_saveload_smoke.gd` 验证 Save003 按钮路径保留零填充捕获 `"04"`。独立 Luna 源码审阅没有发现生产 GDScript 调用点依赖整数 Variant；CSX 二进制消费者全集和官方运行时语义仍未证明。
- `tools/audit_native_api.gd` 对只读 `system/yosuga.csx` 完成扫描（1,414,381 条指令、780 个函数），语法调用点中有 `FlushCommandQueue` method mode 36 处和 global mode 4 处。该结果确认调用范围，不证明宿主处理语义；A19 的 handler/返回值差异表仍未完成。
- 三份早期 Luna 只读复核分别检查 Title 读档交接、A01–A20 当前差距和正则捕获类型。后续独立复审将 A13 从“已确认 P1”收窄为 P2：Story 原生菜单已进入 CSX ConfigWindow，Escape 另开 project-owned fallback，但具体跨路由状态冲突尚未证明；A14 保持 P1 候选：项目实现缺口有静态调用证据，但 Native File 契约和 parity 未证。A01、A04、A06、A14、A15、A19 仍列为未关闭/待确认的 P1 风险；其中 A15 只是项目跟踪的风险候选，task-55 未建立官方契约缺陷，语义改动须先经权威契约或官方参考运行确认。A02 无所测路径的 ObjectDB/RID 泄漏证据，StringName 残项继续作为 P2 诊断；A03 的结论仅限自研 VM。
- 本次补充的真实资源/自研运行时回归均 exit 0：`native_title_player_smoke.gd`、`title_saveload_smoke.gd`、`bustup_smoke.gd`、`save_storage_contract_smoke.gd`、`native_form_page_smoke.gd`、`native_story_selection_smoke.gd`、`choice_interaction_smoke.gd`、`story_lifecycle_smoke.gd`、`native_activation_input_smoke.gd`、`native_adv_screen_sprite_smoke.gd`、`native_menu_config_smoke.gd`、`native_saveload_voice_smoke.gd`、`native_reference_smoke.gd`、`native_sprite_methods_smoke.gd`、`sprite_activation_smoke.gd`、`sprite_effect_smoke.gd`、`native_bezier_math_smoke.gd`、`native_alpha_mask_contract_smoke.gd`、`native_shading_filter_smoke.gd`、`sprite_tree_contract_smoke.gd`、`vm_safety_smoke.gd`、`vm_sync_call_smoke.gd`、`vm_cooperative_sleep_smoke.gd`、`host_command_queue_smoke.gd`、`host_flush_integration_smoke.gd`、`host_unsupported_api_smoke.gd`、`audio_host_contract_smoke.gd`、`mei_codec_smoke.gd`、`mei_playback_smoke.gd` 和 `mei_fullstream_smoke.gd`（全流 2520 帧，31.39 秒）。其中 `choice_interaction` 与 `native_bezier_math` 在首次启动时漏传资源路径，修正参数后通过；这两次启动错误不计作游戏行为失败。
- 上述真实资源烟测未修改原始文件。最终读取的 SHA-256 与基线相同：`system/yosuga.csx` `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`、`data1.noa` `d324c49ed4a80108f68aabaf7a202ec31d1b8f64075918f136944e72ec919831`、`voice.noa` `b3b39bb227ea60ecffbfcd8812e232a9b72f930ee2103465572955ff899e54e9`、`opening.mei` `9509dc23f0060f0ac98b67a3d7c3331bc0a0efc95450c8e0f311c51c592bf137`。此前 `native_form_page_smoke.gd` 还核对 `system/title.noa`、`system/frame.noa`、`system/option.noa` 与 `sound.noa` 的固定哈希。 `
## 本轮补充：Host command dispatch 与可选资源探测（2026-11-27）

- `HostWindow.GetCommand` 消费非空事件后将 pending-dispatch 绑定到该窗口；按 Godot instance ID 精确查询（ID 可为负，只有 `-1` 表示全局查询）。其后 `GetJoyButtonPushed` 的 HostWindow、活动过滤器及 CSX mode-2 `HostInputFilter` 成员调用路径，只在所属窗口 dispatch 尚未被空 `GetCommand` 收尾时抑制 scheduler input wait；该 CSX 调用的 `argc=2` 包含 `args[0]` receiver 与唯一显式方法参数 `args[1]`，窗口归属从 `OpenFilter.window_ref` 得到。其它窗口的空轮询或 advance-button poll 不会误清除/抑制本窗口状态。弱引用窗口销毁、命令 scope 切换和 runtime shutdown 都清理状态；`during_activation` 仍设置 cooperative sprite yield。`host_flush_integration_smoke.gd` 验证这些项目内契约；不是官方 runtime parity。
- `CsxHost.is_file_existing()` 将正常 VFS miss 作为 false predicate；仅当 lookup 写入对应的标准 `VFS entry not found` 诊断时才恢复既有 `last_error`。当前实现与调用链由 smoke 覆盖，官方 `File::IsExisting` 对错误状态副作用的语义仍待参考。
- 可复现命令（仓库根目录，`<game-dir>` 指原始游戏目录）：

  ```sh
  godot --headless --path godot_port --script res://tests/host_flush_integration_smoke.gd -- '<game-dir>'
  godot --headless --path godot_port --script res://tests/native_resource_error_contract_smoke.gd -- '<game-dir>'
  godot --headless --path godot_port --script res://tests/native_story_config_smoke.gd -- '<game-dir>'
  ```

  三项均 exit 0。Story Config smoke 执行真实 `00_Z000` 的 CSX `ID_CONFIG` → `ConfigWindow::run` → 可见 `ID_PAGE_CONFIG` 路径（由项目 GDScript VM 执行），并实际改变原生 `ID_VOL_BGM`，断言 CSX `cnfObj.volBgm` 更新为滚动位置/256；同时对 `system/yosuga.csx`、`data1.noa`、`sound.noa`、`system/title.noa`、`system/frame.noa`、`system/option.noa` 做前后 SHA-256 比较，未发现变化。该结果不证明官方 Config/`config.dat` parity。`native_resource_error_contract_smoke.gd` 实际从原始 `sound.noa` 解码 `BGM07.mio` 并验证播放 API Error codes，清理 runtime 与播放器后通过。
- 独立 Luna 只读复核确认 dispatch 生命周期清理和 VFS miss 恢复未见具体实现缺陷；审查也强调上述 self-runtime 结果不能代替官方 `FlushCommandQueue`、物理输入或 `IsExisting` 行为差分。初轮审查指出 active HostInputFilter 路径缺少覆盖，补测后第二轮审查进一步发现 CsxVM 的 HostInputFilter mode-2 成员分支未继承过滤器窗口归属；修复从 `OpenFilter.window_ref` 解析 owner，并将 `-1` 作为唯一全局哨兵（Godot `instance_id` 可为负），加入同窗/跨窗断言。最终 Luna 复审未发现该改动中的具体 P0/P1；官方语义差距仍未关闭。
- A13 后续 Luna 复核确认 Title 与 Story 原生 `ID_CONFIG` 路径；新增的 Story 测试进一步驱动原生 `ID_VOL_BGM` 并检查 `cnfObj.volBgm`。Escape 仍是单独的项目-owned `settings_state` / JSON fallback。当前证据证明两条路线存在，不证明它们必须共享值或已经产生冲突，因此 P1 证据不足，按 P2 互操作风险追踪。
- A14 接受的只读合成确认原始 CSX 静态序列 `MessageFrame::output` function @`0x2DD83` → `OutputLogText` callsite @`0x2E29F` → `File.Open(4→5)` → `Seek(0,2)` → `WriteText`；没有 runtime 执行证据。官方 EntisGLS 4.07.03 ZIP/selected source subset 已在 `/root/reference-sources/entisgls-sdk-selected` 获取，但 `stdtype.ch:9–17,26–90` 仅声明 API，`ssys_file.cpp:621–631` 仅显示 `__COTOPHA__` 委派给未定位的 `File::NewOpen`；Native Open 的 mode/error 与 WriteText 编码/返回语义仍未建立。A14 保持 P1 候选，语义实现及 parity 声明未获授权。
- 该修复后重跑 33 项核心回归，均 exit 0：上述历史 30 项列表，加 `native_story_config_smoke.gd`、`native_story_compositor_smoke.gd`、`native_resource_error_contract_smoke.gd`。其中包含真实 Title/Story 输入、Config/存读档、精灵与动画、VM/Host、音视频路径；8 份原始资源（`system/yosuga.csx`、`data1.noa`、`voice.noa`、`opening.mei`、`system/title.noa`、`system/frame.noa`、`system/option.noa`、`sound.noa`）前后 SHA-256 一致。`cg_catalog_source_smoke.gd` 也通过；其断言已改为保留 Linux 物理归档路径大小写，与 VFS 的大小写敏感 identity 一致。
- 两个额外目录扫描用例未计入通过集：`csx_vm_smoke.gd` 通过 `call_function_sync` 尝试同步跑完整 `sc00_Z000`，300,000 步预算在 `0x14CAE` 超时；相关真实 Story 输入/选择/配置已由异步调度 smoke 独立覆盖。`native_codec_differential_smoke.gd` 依赖可选的 `arc_unpacker` sidecar（`YOSUGA_ARC_UNPACKER` 未设置且 PATH 无 helper），因此本环境无法做外部 ERI/MIO 字节差分；本轮仍通过 in-process codec 与媒体烟测。两项均不宣称通过，也不改变无 CLI runtime fallback 的设计。

## 后续只读审计与回归观察（2026-11-28）

- Bezier/动画调度的独立审计未发现已确认 P0/P1：`Bezier2D::SetLinear` / `SetAcceleration` 走索引 CSX VM 函数；原始 CSX 中的 `WaitUntilSpriteActive` 有索引函数实现，method-mode-5 会先解析该脚本全局函数，因此不能把 Host fallback 的固定返回值当作这些路径的实际行为。CSX 静态字节码调用点仍不等于动态可达。真实资源 `system/yosuga.csx` 的 VM/vector/动画 smoke、合成 sprite activation/release smoke 在审计批次通过；这些仅证明项目自运行时。
- `HostSprite.SetBezierCurve` 将曲线控制点拷贝为 `Vector2`/标量数组，`HostResource.SetVolumeEnvelope` 将点拷贝为 `Vector2` 并以弱引用登记；源 `CsxInstance` 不由这两条路径持有。取消、完成和 shutdown 会清理 envelope 数据与登记。相反，直接 `HostSprite.release()` 虽清除 Image/Texture/动画帧并注销 sprite，但留下 `activation_curves` / `activation_durations` 的 primitive arrays，直到覆盖、flush 或析构；目前没有证据表明这是 RefCounted 泄漏或无界增长，也没有权威 release/reuse 语义证明它是行为缺陷。作为 P2 stale-state/保留数据风险记录；先补有界 release→reuse 测试并确认语义，不做推测性改动。
- A14 官方声明 follow-up 进一步确认 `stdtype.ch` 中 `Write=0x4`、`CreateFlag=0x1`、`Create=0x5`，Seek origin 为 0/1/2，`WriteText` 暴露 Integer 返回类型；Cotopha syscall 将 flags 转发给 `pVM->NewOpenFile`，但该 VM backend 与 Native `WriteText` / `Close` 实现未在当前选定 SDK 源中找到。当前 HostFile 的 `Open` 仅维护逻辑状态、mode 4 被拒绝、mode 5 不创建流，且没有 `Seek` / `WriteText` dispatch；不相关的 `OutputLogText` append helper 不能替代该原生序列。非-Cotopha `SFile` OS 分支不构成 Native 契约。既有 real-Story trace 仅覆盖开场 16 行/105 帧，未执行目标序列；本次后续 trace 未形成新的可审计运行记录。A14 因此仍是 P1 候选，阻塞于 Cotopha backend 或受控官方 runtime differential 与进一步路径可达性证据；不改语义、不宣称 parity。原始资源与外部 SDK 文件均未修改/纳入仓库。
- `audio_host_contract_smoke.gd` 曾在 Godot 4.7/Dummy audio 的固定 350 ms/单点 `playing` 检查上出现 exit 1/0 分歧；PCM range 截断断言通过，未证明生产音频缺陷。现改为 one-shot 等待 `AudioStreamPlayer.finished` 并用 3 秒单调时钟 deadline；loop 先断言播放副本的 LOOP_FORWARD、loop_begin、loop_end 与请求区间一致，再在 3 秒 deadline 内要求播放位置从循环区间上半段发生回退并落入 rewind 邻近窗口，避免把普通前进采样误当成环回。两处异步断言记录失败但不立即退出，随后执行 stop、runtime shutdown、queue_free、一帧等待与 250 ms audio drain，再由 `finish_success()` 返回失败码；隔离 worktree 注入 1 μs deadline 后确认超时仍以 exit 1 完成 teardown，且无 ObjectDB/RID/audio-stream leak warning。5 次连续 targeted runs 与完整 23-test `--extension-free` allowlist 在无原始资源的隔离 worktree 中通过；另在隔离 worktree 上完成 ARM64 codec build、`verify_linux_runtime.sh` 与 native-codec 两项 smoke。该证据关闭 synthetic Dummy-audio harness 的固定时序 P2，不证明硬件 audio-clock 或官方 runtime parity；旧 ObjectDB warning 本身也不足以判定生产泄漏。

## 原生路径回归补充（2026-11-29）

- 在 Godot 4.7 / Linux / Dummy audio、隔离 HOME/XDG 环境中执行 41 条初始矩阵记录：39 项 PASS；主场景启动项 exit 0 且到达 `ScenarioLoop('00_Z000')`，但没有测试 PASS 标记；`native_sprite_error_contract_smoke.gd` 首次失败是 fixture 未表达 MovieSprite 当前打开/归属状态。补 fixture 后同一用例 PASS（真实代码未改）。相关核心实测覆盖 Title/Continue、Story 消息/选择/Config/输入、Host UI/表单、sprite/activation/Bezier、真实 MIO/MEI 与 2520 帧全流、存档恢复、音频合同及 VM/Host 合同；合成 fixture 与真实脚本路径按前文证据分类，不等同官方 Cotopha parity。
- `title_saveload_smoke.gd` 的成功和所有 67 个 `_run()` 失败出口均进入 `_finish()`；停止 AdvPlayer runtime、释放节点、等一帧及 250 ms 音频 drain，再清除本测试目录并退出。独立 Luna review 为 OK with notes。修复后 3 次 verbose 重跑 exit 0、无 ObjectDB/RID；每次仍有 7 个 orphan StringName。修复前 4 次运行有 2 次报告 WAV/PlaybackWAV 对象；这支持 test teardown 缺口解释，但不证明生产实现全局无泄漏。
- 真实主场景以 `--quit-after 240` 复跑，三次 verbose 均进入真实 `00_Z000` 首条对白并切换到 B27A 背景；其中 2/3 在强制进程退出时报告一对 `AudioStreamWAV` / `AudioStreamPlaybackWAV`，1/3 无该 ObjectDB warning。日志显示退出时刚播放 `SE270.mio`；命令没有显式 audio drain。结合代码中 `AdvPlayer._exit_tree()` 的 runtime shutdown 调用路径，这只把相关性指向 forced-exit teardown 时序，根因和对象持有者仍未证明。保留为 P2，不改生产音频语义、不宣称 warning harmless；真实正常 app-close smoke 尚待验证。
- 回归期间为 `native_sprite_error_contract_smoke.gd` 修正 MovieSprite fixture：测试 active 时把 host 的 `movie_opened`、owner 和 active instance ID 设为被测 sprite，避免只置全局 playing flag 就误断言其 `IsMoviePlaying`。`audio_host_contract_smoke.gd` 的固定 350 ms one-shot/loop 检查已替换为 bounded `finished`、精确 loop marker 断言与 backward-wrap 窗口观察，异步失败会先完整 teardown；5 次连续单项复跑及完整 extension-free allowlist 通过（见上节）。
- 游戏目录中匹配 `.noa/.csx/.mei/.eri/.mio` 的 11 份文件，其路径、大小和 SHA-256 前后 manifest 完全一致；完整基准见 [`original-assets-readonly-manifest-2026-11-29.tsv`](original-assets-readonly-manifest-2026-11-29.tsv)。所有 XDG 数据写入 `$RUN_ROOT`，title 测试 `test_saves` 目录最终为空。主场景在 sandbox 用户数据目录创建的 `saves/config.dat` 与 `system.dat` 不在游戏安装目录。原始资源始终只读。
- 维护者可从仓库根复测：为游戏原始副本设置 `GAME_DIR`，创建独立 `RUN_ROOT`，隔离 HOME/XDG，再运行测试并用记录的 manifest 验证资源。Title teardown 和强制退出诊断命令为：

  ```sh
  REPO_ROOT="$PWD"
  GAME_DIR="$REPO_ROOT/缘之空（全cg步兵版）"
  RUN_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/yzk-native-paths.XXXXXX")"
  mkdir -p "$RUN_ROOT/home" "$RUN_ROOT/xdg-data" "$RUN_ROOT/xdg-config" "$RUN_ROOT/xdg-cache" "$RUN_ROOT/xdg-runtime" "$RUN_ROOT/xdg-state"
  chmod 700 "$RUN_ROOT/xdg-runtime"
  export HOME="$RUN_ROOT/home" XDG_DATA_HOME="$RUN_ROOT/xdg-data" XDG_CONFIG_HOME="$RUN_ROOT/xdg-config" XDG_CACHE_HOME="$RUN_ROOT/xdg-cache" XDG_RUNTIME_DIR="$RUN_ROOT/xdg-runtime" XDG_STATE_HOME="$RUN_ROOT/xdg-state" YOSUGA_GAME_DIR="$GAME_DIR" GODOT_SILENCE_ROOT_WARNING=1
  godot --headless --verbose --audio-driver Dummy --path godot_port --script res://tests/title_saveload_smoke.gd -- "$GAME_DIR"
  godot --headless --verbose --audio-driver Dummy --path godot_port --quit-after 240
  (cd "$GAME_DIR" && sha256sum -c <(awk -F '\t' 'NR > 1 { print $3 "  " $1 }' "$REPO_ROOT/godot_port/docs/original-assets-readonly-manifest-2026-11-29.tsv"))
  ```

  本轮 `summary.tsv` 和命令/退出日志保存在本地 `$RUN_ROOT`（当次路径 `/root/.cache/yzk-native-paths.HKl2FT`），不作为仓库测试产物提交；后续复测应生成新 run root 并重新校验 manifest。

## 无原始游戏资源的自动合成回归（2026-11-29）

新增 `.github/workflows/asset-free-runtime.yml`，固定在 Ubuntu 24.04/Linux x86_64 与官方 Godot 4.7 stable 上运行；安装器验证官方 archive SHA-256 `0b1a6c54c2c619c12e169fe9241edda4b81080b519451cec2984bf0d2c6cb73c`。两条 job 使用显式 allowlist，不通配运行所有 smoke：

- 扩展无关合成 job（23）：`audio_host_contract`、`cg_catalog_source`、`host_command_queue`、`host_flush_integration`、`host_sprite_release_lifecycle`、`host_unsupported_api`、`native_alpha_mask_contract`、`native_sprite_error_contract`、`native_sprite_methods`、`portable_format_fixture`、`resource_lifecycle`、`resource_read_limits`、`save_result_contract`、`save_storage_contract`、`sprite_activation`、`sprite_effect`、`sprite_tree_contract`、`thumbnail_bounds`、`tone_filter_native`、`vfs_collision`、`vm_cooperative_sleep`、`vm_safety`、`vm_sync_call`。
- Native-only job在 `$RUNNER_TEMP` 获取固定 `arc_unpacker` / `godot-cpp` commits、构建 Linux x86_64 GDExtension 并导入项目，再运行合成空输入 `native_codec_smoke` 与内存像素 `native_shading_filter_smoke`。扩展安装仍按项目约定写入 ignored `tools/bin/linux/`；源码和 CMake build 不进入 checkout。`codec_build_sources.sh` 现在在设置 `YOSUGA_REFERENCE_ROOT` 时不再额外创建默认持久 reference 目录。

runner 要求 `YOSUGA_GAME_DIR` 为空，拒绝 checkout 中任意 `.noa/.csx/.mei/.eri/.mio` 文件以及任何 symlink；只允许仓库自有 `assets/codepages/cp932.tbl`，并检查 `res://assets/system/yosuga.csx`、`data1.noa` 不存在。`HOME`、XDG、Godot `user://` 与日志隔离至 checkout 外；测试前后对比 Git status 和所有 tracked-file SHA-256。测试只消费生成的 fixture，不验证真实资源/设备输入或官方 runtime parity。可复跑方式见 `godot_port/README.md`。

提交 `dad899f` 的本地 clean-worktree 实测在官方 Godot `4.7.stable.official.5b4e0cb0f` ARM64 上通过 extension-free 23/23；`--native-codec` lane 使用 temp 下固定 public source/build roots，成功构建并验证 AArch64 extension/checksum/entry symbol/CP932，Godot editor import、`native_codec_smoke` 与 `native_shading_filter_smoke` 均通过。合成后缀文件、symlink 和非空 `YOSUGA_GAME_DIR` guard probes 均在运行测试前拒绝；临时 worktree 的 tracked-file 哈希/Git status 由 runner 前后验证不变，覆盖用的默认 `/tmp/reference-sources` 起初不存在且构建后仍不存在。此本地 native lane 是 ARM64，不替代 workflow 目标 Linux x86_64；本 PR 对应的 GitHub Actions 两个 job 尚须实际完成后才能称 CI 通过。

## 接续证据门槛（2026-11-30 更新）

此前的接续顺序中包含本地官方 harness、官方 runtime 作为必需完成门槛及迁移方向；这些指令已由上方当前政策取代。独立 self-implementation dependency review 与本基线均未证明官方 Cotopha parity，也不授权无依据的语义收敛。

1. **保留当前 P0/P1/P2 结论。** A01/A04/A06/A14/A15/A19 分类不因本次文档更新改变；A13 仍为 P2。持续维护差距表和证据等级，不把项目自运行时测试写成官方 parity。A02 的 ObjectDB、StringName、`MEMORY_STATIC` 与 RSS/PSS/native/GPU 诊断继续分别表述，不声称 leak-free。
2. **Oracle 证据（如确为裁定某项声明所必需）仅经 CI 获取。** 先批准授权来源/制品、不可变 provenance/hash、许可与存储/分发边界、runner 约束及确定性场景/输出契约；当前这些输入或 pipeline 缺失是 verification blocker，不是产品依赖。未经批准不得设计成会在本地执行官方组件的流程。
3. **未知保持未知。** 在可信证据可用前，明确报告 blocker/语义未知，不做推测性语义改动，不宣称目标已完成。官方 parity 仍需可信差分证据；项目自运行时和真实资源 smoke 只支持其对应证据等级。
4. **继续履行资源与生命周期边界。** 原始 NOA/CSX/MEI/ERI/MIO 严格只读；每次真实资源测试按适用流程验证哈希/metadata，并将生成数据隔离。正常 app-close、音频 drain 和内存诊断仍按 P2 证据需求跟踪。
5. **总体目标未完成。** 维持既定证据标准与独立审查要求：P0/P1 必须按当前标准关闭或按既有规则处理，P2 需有验证或理由；本次 policy reconciliation 不改变任何分类，也不视为完成门槛。

## 最终工程回归与独立门槛复核（2026-11-30）

本轮验证在 Godot `4.7.stable.official.5b4e0cb0f` / Linux ARM64 完成。因原始游戏目录位于主 checkout 内，asset-free allowlist 在临时 detached worktree 中执行，避免误把含有原始资源的 checkout 当作无资源 CI：extension-free 23/23 通过；从外部 pinned `arc_unpacker` / `godot-cpp` checkouts 构建 AArch64 `libyzk_codec.so`，`verify_linux_runtime.sh` 通过，Godot headless editor import 及 `native_codec_smoke`、`native_shading_filter_smoke` 通过。runner 检查 protected-resource guard、tracked hashes 和 worktree status。

真实资源回归在隔离 HOME/XDG 中，以 `nobody` 执行；游戏和项目副本均不可写，测试未读取可写的原安装路径。`native_title_player_smoke`、`native_story_compositor_smoke`、`native_story_selection_smoke`、`native_story_config_smoke`、`native_adv_screen_sprite_smoke` 与 `mei_fullstream_smoke` 全部通过（MEI 2,520 帧）；`run_story_save_cross_process_smoke.sh` 也通过，两个不同 Godot 子进程完成原版 Story UI 写档与 Title 恢复。全部 11 个原始 NOA/CSX/MEI/ERI/MIO 文件前后内容 manifest SHA-256 为 `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce`，权限、属主、inode 等 metadata 未变；代表哈希仍为 `system/yosuga.csx` `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`、`data1.noa` `d324c49ed4a80108f68aabaf7a202ec31d1b8f64075918f136944e72ec919831`、`opening.mei` `9509dc23f0060f0ac98b67a3d7c3331bc0a0efc95450c8e0f311c51c592bf137`。这些是项目自研 VM/Host 的真实资源回归，不是官方 Cotopha 差分。

可复现时先建立不包含游戏资源的临时 worktree，再运行 `godot_port/tests/run_asset_free_ci_smoke.sh --extension-free`；原生 codec 车道先运行 `build_codec_extension.sh`，再运行 `verify_linux_runtime.sh` 与 `run_asset_free_ci_smoke.sh --native-codec`。三者均应在该临时 worktree 执行；构建源与 CMake build 保持在 checkout 外。真实资源回归从仓库根运行 `GODOT_BIN=godot Y2K_RUN_PARENT=/external-temp Y2K_KEEP_TEST_ARTIFACTS=1 godot_port/tests/run_native_real_resource_smokes.sh "$GAME_DIR"`；`Y2K_RUN_PARENT` 必须在 checkout 与原游戏目录之外。runner 固定执行 `native_title_player_smoke.gd`、`native_story_compositor_smoke.gd`、`native_story_selection_smoke.gd`、`native_story_config_smoke.gd`、`native_adv_screen_sprite_smoke.gd`、`mei_fullstream_smoke.gd`，统一参数为 `--headless --audio-driver Dummy --path "$PROJECT_COPY" --script "res://tests/${name}_smoke.gd" -- "$GAME_COPY"`。它会复制 game/project 到外部 run root、隔离 HOME/XDG/TMP、校验全部受保护资源内容与 metadata 前后不变，并将 staged game 与 project source 设为只读；root 执行时以 `nobody` 运行，只有 staged `.godot` cache 可写，且保留 `.godot/extension_list.cfg` 供 GDExtension 发现。非 root 执行时只能以权限位验证（同一 owner 仍能 chmod），runner 会明示这一较弱保证。无游戏素材的合成 guard 测试为 `godot_port/tests/native_real_resource_runner_guard_smoke.sh`，使用假 Godot 验证拒绝路径、成功/失败 teardown 与隔离参数，不作为游戏语义证据。保存流程另行运行 `godot_port/tests/run_story_save_cross_process_smoke.sh "$GAME_DIR"`。当前主 checkout 含游戏资源，不能直接把它作为 asset-free runner 的工作目录。

2026-11-30 在 Godot `4.7.stable.official.5b4e0cb0f` 上执行最新 real-resource runner，六项均通过；`native_real_resource_runner_guard_smoke.sh` 在 root 与非 root 环境都通过 CLI 缺参、symlink 输入拒绝、game/project symlink 扫描错误 fail-closed、六个 staged 调用参数隔离、成功清理只读 stage，以及进程失败后保留日志/manifest 的断言。实际日志保留于 `/home/yzk-native-real-resource.zoOszS/reports/`（含剧情文本，不提交到仓库）；摘要记录六项 PASS。runner 首尾核对 11 个源资产，content manifest SHA-256 均为 `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce`，metadata TSV 前后均为 `6dba73fc9005a85100c209aeb7591772a160d15adbe950321e541258cbb448c9`。`host_unsupported_api_smoke.gd` 在同一 staged project 上通过。Story save cross-process runner 在修复非 root cleanup 与 symlink 扫描错误路径后又复跑成功：child1 PID 21330 退出后 child2 PID 21707 完成恢复，11 项资源仍保持只读；未设置 keep-artifacts 的复跑会清理 stage。相同 staged tree 上的 A19 inventory 主会话重复输出在 `/home/yzk-native-real-resource.qK34gK/reports/a19-inventory-main.log` / `a19-inventory-main-2.log`，逐字节一致；原始安装目录在运行结束时 content 与 metadata 均未变化。

### 官方源码审计补充与最终状态

较早审查曾指出仍待最新 HEAD 的独立 Luna 审计；该审查已由 task-151 的只读 follow-up supersede，审计 HEAD 为 `4b5acdf370d73f4783ab0401e8ed280e05e7037e`，详见下文 [task-151 独立门槛审计](#task-151-独立门槛审计审计基线-head-1ab8657cc0328db6e2ccc05e2092052de235788f)。task-151 在记录证据中未发现**已确认**的开放 P0，但 A01、A04、A06、A14、A15、A19 仍未关闭或排除，属于风险候选/未知；因此 gate 仍为 **BLOCK**。这不是 P1 关闭、全行为正确或官方 parity 的证明，也不表示总体目标完成。

本轮独立审计补充：Luna 对 A19 做了 HEAD `b9ed525` 的只读复核，原始 `system/yosuga.csx` SHA-256 为 `157be9eb39cdc2d3cb654096340ca686f4ef48ac7fd7a6255673ba5f0c79afb6`。随后主会话在与该哈希一致的只读 staged game/project copy 上连续两次运行 `tools/audit_native_api.gd`，输出完全一致：1,414,381 条指令、780 个函数、471 个 name×encoded-mode 组合、441 个不同调用名、191,851 个 opcode-8 callsite；模式集合为 `{0,2,5}`，分别为 1/226/244 个组合和 2/2,248/189,601 个静态调用点。mode-0 的两个 `@CATCH` 是 throw marker，不是 Host dispatch；静态表没有 mode-1/3/4。可从仓库根复现：`godot --headless --path godot_port --script res://tools/audit_native_api.gd -- "$GAME_DIR"`。最初的 scratch report 把行数写成 328，并将 3 个 `swap` 点标为 mode-2；当前主会话重跑校正为 471 行且 `swap` 为 mode-5，该旧 scratch 表不作为权威结果。完整计数仍只是语法层 name×mode 汇总，不给出各指令的 receiver、mode-2 实际对象分支、mode-5 indexed function vs Host fallback、动态可达性或官方语义。`UpdateWindow`、`Refresh`、`UpdateRect` 仍是已定位的项目处理路径，但无运行时可达性或官方效果证据；因此 A19 仍是 P1 候选，不改行为、不宣称已关闭。

本轮运行证据由隔离 runner 产生，日志包含少量原始剧情输出，故不把日志副本提交到源码库；当前机器的原始文件位置如下，供本次审查核验：asset-free 23 项日志为 `/tmp/yzk-final-regression.I2Tvr8/extension-free-suite.log`，逐项日志和 tracked/status 前后检查在 `/tmp/yzk-final-regression.I2Tvr8/ci/extension-free-23307/`；AArch64 构建、`verify_linux_runtime.sh` 和 native-codec 2 项日志在 `/tmp/yzk-codec-final.KtxWQO/{build.log,verify.log,native-codec-suite.log}` 及 `ci/native-codec-12341/reports/`；6 项真实资源 smoke 的 summary、逐项日志、11 项资源前后 SHA-256 与 metadata TSV 在 `/home/yzk-final-native-evidence.DCuIzT/reports/`；跨进程 Story Save/Restore 的 child logs、资源清单与 metadata TSV 在 `/home/yzk-final-crossprocess-evidence.4Oh4wg/yzk-story-save-cross-process.GQOiHS/`。真实资源两次 runner 的原始资源前后 manifest 和 metadata 文件均逐字节相同；asset manifest list 的 SHA-256 均为 `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce`，6 项 smoke 的 metadata TSV SHA-256 为 `c7685cf76d3e862f52448a86131aecde3a068e072432236a47f48df8654a6e69`，跨进程 run 的 metadata TSV SHA-256 为 `6dba73fc9005a85100c209aeb7591772a160d15adbe950321e541258cbb448c9`（各自 before/after 相等）。

补充只读检查的 EntisGLS 4.07.03 `ECSWindow` wrapper 仅把 `FlushCommandQueue`、`UpdateWindow`、`ProcessUserInput` 委派给接口/显示消息处理，不定义具体后端队列效果、成功绘制或物理输入时序（外部参考 `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Source/glscsobj_window.cpp:2467–2502,2853–2975`）。A14 的 `ECSFile::Seek/WriteText` 另有可见的 seek、Shift-JIS/CRLF 与字节计数实现，但它不是 Native `File` contract，不能将这些语义直接移植为 parity（外部参考 `/root/reference-sources/entisgls-runtime-probe-2026-11-30/EntisGLS4.07.03/EntisGLS3/GLS3/Source/glsctpfile.cpp:437–444,557–623`；Native `File` backend 仍未定位）。A15 源审计显示所检查版本的 `ECSContext::CallFunction` 使用共享 context IP/参数状态，而项目 `call_address_sync` 对选定控制状态做快照/恢复；这是待比对的语义差别候选，不证明生产调用者可见故障，也不是官方 runtime differential。不得基于此推测性修改 A01/A14/A15。

P2 仍按现有差距表保留：A02/A18 的既有 100 次 lifecycle 测试对象计数稳定，但 `MEMORY_STATIC` 增长约 1,037,228 字节且正常 app-close/RSS/native/GPU 归因未完成；A13 是未证实冲突的跨路由互操作风险；其余 A07–A12、A16–A17、A20 的限定 gap 见各行。P2 记录透明不等于已全部消除。最终独立审查结论为 **BLOCK**：若无新的可信官方行为证据，需由用户明确确认哪些候选不属于本目标的核心关闭范围；否则保持目标未完成，不以自研 smoke 通过冒充原版兼容。

### 2026-11-30 lifecycle stress OOM report (unverified)

`story_lifecycle_smoke.gd:6–7,15–17,33–44,58–63` defaults to 3 sessions and accepts up to 100 via `Y2K_STORY_LIFECYCLE_SESSIONS`; its per-session metrics are Object/Resource/Node counts and `MEMORY_STATIC`, not RSS/PSS/native/GPU. A default 3-session run in a read-only staged copy completed with counts 1558/22/1 and `MEMORY_STATIC` 68,363,421 → 68,380,905 bytes (+17,484). A coarse one-second `/proc` sampler observed a 250,412 KiB RSS maximum (252,064 KiB VmHWM) for that short run only; do not extrapolate it to 100 sessions.

A follow-up attempt set the session count to 100 in one Godot process through a temporary wrapper. The user reported that it caused OOM. The command returned no usable test result or exit code; no lifecycle metrics or persistent run log were available at follow-up, and the temporary staging root/process were absent. Treat this as an unverified failed stress attempt—not a pass, not proof of a leak or its cause, and not a replacement for the earlier recorded 100-session run. No further high-count lifecycle run was issued. After the attempt, all 11 protected original-asset SHA-256 values were rechecked against `original-assets-readonly-manifest-2026-11-29.tsv` and matched; this confirms content only, not post-attempt metadata.

**Safety disposition:** do not rerun 100 sessions in one Godot process without explicit approval and hard memory/time bounds. If lifecycle growth is revisited, start with small isolated batches, an enforced memory ceiling and stop threshold, and RSS/PSS/native/GPU sampling; only scale up after bounded earlier batches justify it. This report leaves A02/A18 open and makes no leak/no-leak claim.

## 最终像素 CI 与真实资源 smoke 补充（commit `da529500e395f06207de940a654b4080837ab038`）

以下是该提交上的 CI / 隔离 runner 证据；它们仅证明项目自研 VM/Host 当前测试结果，**不构成官方 EntisGLS/GLS3 parity**，不关闭 A01/A04/A06/A14/A15/A19 或 P2 限制，也不改变上述 **BLOCK** 结论。没有使用官方 Runtime、SDK 或 Harness；原始游戏资源保持只读。

- Standalone rendered-pixel CI run `46329125152`, job `141554635119`, 成功。Godot 4.7 在 Xvfb/Mesa llvmpipe 下启动三个独立进程，每个均记录 `PASS tone shader pixel output` 与对应 `PASS pixel process 1/2/3`。ShadingOff 实测/期望均为 `(0.0157,0.0706,0.1569,0.251)`，alpha 另测为 `0.2509804` / `0.25098039`。ShadingLight 实测 `(0.0039,0.0196,0.0549,0.1255)`，期望 `(0.0027,0.0189,0.057,0.126)`，在 fixture tolerance 内；这只确认当前项目自运行时测试输出，不代表 Light parity 或修复。成功像素日志中未发现 CanvasItem/ObjectDB/resource shutdown-leak 行；该有限日志观察不等于全局 leak-free。早先 opaque-polygon 残留导致的 CI 像素失败仍作为历史失败保留：其测试夹具现通过隔离前一 opaque polygon 修正，不能当作生产 shader 缺陷或官方差异。
- Asset-free runtime push run `46329120747` 成功：synthetic job `141554621291` 的 `run_asset_free_ci_smoke.sh --extension-free` 为 23 tests PASS；native codec fixture job `141554621643` 也通过。另有 PR 事件 run `46329125048` 的 synthetic `141554635024` 与 native codec `141554634882` 均成功，PR rendered-pixel run 为上述 `46329125152`。CI jobs 使用 Godot 4.7；这些 synthetic/native-codec fixtures 不消费原始游戏资源，也不构成真实资源或官方 runtime 证据。
- 最新 real-resource runner 从仓库根可复现：

  ```sh
  GODOT_BIN=/usr/local/bin/godot Y2K_KEEP_TEST_ARTIFACTS=1 godot_port/tests/run_native_real_resource_smokes.sh './缘之空（全cg步兵版）'
  ```

  本次 Godot 4.7 运行使用 `nobody` unprivileged child，在隔离目录中对 staged game/project 只读执行，7/7 native title、story compositor、story selection、story config、AdvScreen sprite、MEI fullstream、Bustup tests 全部 PASS；MEI full stream 完整解码。产物保留于 `/home/yzk-native-real-resource.XYXBJP`。runner 验证 11 个受保护原始文件未变，asset manifest SHA-256 为 `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce`，asset metadata 前后未变。早前的 2026-11-30 六项通过结果是旧 runner allowlist 的历史记录（当时未包含 Bustup）；上述七项才是当前 allowlist 与本次结果。
- 同提交的 synthetic asset-free push lane 包含 23 项测试，通过结果仅表示该回归集合在 CI 自运行时下通过。真实资源 smoke 和像素 CI 均非官方运行时差分；保留原有 P1 风险 A01/A04/A06/A14/A15/A19 及 P2 限制，最终 gate 不得标记完成。

## task-150 历史审计 / HEAD `9293c94`（2026-11-30）

独立 Luna 只读审计及复核现已完成，审查基线为 task-150 文档提交 `9293c94c96e5cf6679b9be977556a830d3759369`。审计未发现记录中有**已确认的开放 P0**；这只表示当前证据没有确认的 P0，不证明所有行为正确或达到官方兼容。结论仍为 **BLOCK**：核心 P1 关闭规则要求以证据关闭，或由用户明确排除；目前 A01、A04、A06、A14、A15、A19 六项仍未关闭，也没有用户排除记录。它们是未解决风险候选/未知项，不应一概称为已确认的官方契约缺陷：A01 的官方 flush 与物理输入时序未知；A04 的官方存档语义未差分；A06 的自然场景/转场 renderer ownership 与官方 parity 未证；A14 的 Native File 契约与目标序列运行时可达性未证；A15 的同步调用共享状态契约及调用者可见缺陷未证；A19 的完整 Host API dispatch crosswalk 与官方行为未闭合。

P2 生命周期/内存风险继续开放。100 次 Story lifecycle 测试中对象/资源/节点计数稳定、被测 Host/VM 引用清理，但 `MEMORY_STATIC` 增长约 `1,037,228` 字节；它不是 RSS/native/GPU 归因，既不证明泄漏，也不支持 leak-free 结论。正常 app-close、部分强制退出音频告警、orphan StringName 及其他未覆盖的资源替换/释放路径仍按差距表追踪。像素 CI、asset-free 合成测试及 7/7 隔离真实资源 smoke 均是项目自运行时证据，不是官方 differential，不能关闭上述 P1 或 P2 风险。

本次审计没有在本地运行官方 EntisGLS Runtime、SDK 或 Harness；官方 Oracle 获取、执行及差分工作仍须通过 CI 完成。保持原始游戏资产只读，并在获得权威证据或用户明确排除前保留 **BLOCK** 状态。

## task-151 独立门槛审计（审计基线 HEAD `1ab8657cc0328db6e2ccc05e2092052de235788f`）

本节记录 task-151 的独立只读 Luna 审计。审计基线是 task-152 文档更新后的 HEAD `1ab8657cc0328db6e2ccc05e2092052de235788f`；本节是在该基线上补记，不能理解为已在本节后续提交或更新 HEAD 上重新审计。task-152 只修正文档状态，因此未改变被审查的运行时代码。task-151 的结论是 **BLOCK**，不是审计通过或兼容性认证。crew 工作产物为本地非跟踪文件，不是 PR 可复现证据；此处维护的 baseline 与列明的 CI run/job 标识承载可持久查验的证据。

### 门槛与 P0/P1 分类

在当前目标下，核心 P1 必须由证据关闭，或由用户明确排除；未排除的风险候选/未知项虽不等同于已证明的官方契约缺陷，仍使保守门槛保持 **BLOCK**，不得据此推断 PASS。审计所见没有**已确认的开放 P0**；此结论仅限已审证据，不证明整体正确性或官方 parity。

- **A01 — 候选，未关闭：** 项目队列的 no-op/返回行为与合成集成测试只确立项目自定义策略。官方 `FlushCommandQueue` 的效果、FIFO/事件生命周期及物理输入时序仍未知。
- **A04 — 候选，未关闭：** 已测试项目 Story UI 存档及冷进程恢复；官方存档格式/契约，以及完整 sprite/audio 状态 parity 未知。
- **A06 — 候选，未关闭：** 已测试选定场景下的项目 renderer ownership；自然场景及跨模式转场和官方视觉 parity 尚未建立。
- **A14 — 候选实现缺口，非已证官方缺陷：** 原始 CSX 的静态路径为 `MessageFrame::output`（`0x2DD83`）→ `OutputLogText`（调用点 `0x2E29F`，函数 `0xAC83`）→ `File.Open(4，失败回退 5)` → `Seek(0,2)` → `WriteText` → `Close`。有界项目 trace 未观察到该序列，静态调用点也不证明目标运行时可达。当前项目 `HostFile.open` 接受模式 0/1/2/5 并记录逻辑状态（`godot_port/scripts/csx_host.gd:2749-2780`）；VM dispatch 没有 `Seek`/`WriteText` 路由（`godot_port/scripts/csx_vm.gd:2438-2469`）。Native `File` 的后端与语义、目标动态可达性仍未证明。可见的 SDK `ECSFile::Seek/WriteText` 实现不是 Native `File` 契约证据，不能直接移植其语义。
- **A15 — 候选/未知，未关闭：** 项目对选定同步调用状态做快照/恢复，选定合成测试通过；官方调用者可见契约及实际缺陷均未证明。
- **A19 — 完整性/行为未知，未关闭：** 现有 inventory 尚未对 receiver provenance、完整 dispatch 路径、动态可达性与官方效果作完整分类。静态计数或 handled-zero 路由不构成闭合证据。

### N01、测试覆盖与证据边界

渲染像素 CI run `46329125152` / job `141554635119` 在三个 Mesa 进程通过，但仅测量项目自运行时输出。Asset-free run `46329120747` 的 job `141554621291`（23 项合成测试）及 `141554621643`（native codec fixtures）通过。隔离、非特权 staged real-resource suite 7/7 通过，前后核对 11 个源资产及 metadata 未变；覆盖 title、Story compositor/selection/config、AdvScreen sprite、MEI fullstream 与 Bustup。另有独立跨进程 Story save/Title restore 证据。注入输入不等于物理设备覆盖。以上均为项目自运行时证据，不是官方 differential，也不证明官方 parity 或关闭前述 P1。

### P2 生命周期、限制及下一步

100 次 Story lifecycle 循环中 Object/Resource/Node 计数稳定，且测试覆盖的 Host/VM 引用已清理；同时 `MEMORY_STATIC` 增长约 `1,037,228` 字节。没有 RSS/PSS/native/GPU 归因，因此既不能据此证明泄漏，也不能宣称 leak-free。正常 app-close、强制退出时音频告警/orphan StringNames，以及未测试的资源 replacement、unload、cancel 和 stale completion 路径仍是风险。

安全的后续证据应包括：经授权的官方 Oracle/harness 获取与执行只在 CI 进行，并对 A01/A04/A14/A15/A19 做确定性差分、对 A06 覆盖自然 renderer 场景；针对 A14/A19 建立 callsite-to-dispatch 与动态可达性 crosswalk；对 A04 比较完整 save state；若再研究 lifecycle growth，先在隔离进程中用小批量、硬内存/时间上限和提前停止阈值采集 RSS/PSS/native/GPU/app-close 证据；只有先前批次在预算内稳定且无持续增长时，才经用户批准逐级提高轮数。不要无界地在单个 Godot 进程中重跑 100/500/1000 sessions。遵守 EntisGLS 许可边界，原始游戏资产始终只读；在未知语义上不作推测性修改。

### task-151 只读 follow-up（审查 HEAD `4b5acdf`，2026-11-30）

task-151 的只读 follow-up 基于 HEAD `4b5acdf370d73f4783ab0401e8ed280e05e7037e`（task-152 `1ab8657cc0328db6e2ccc05e2092052de235788f` 的后代），且发生在本次文档更正之前。`git diff 1ab8657..4b5acdf` 仅包含文档变更；follow-up 未发现 source、test 或 asset 变更，并确认上述 P0/P1/P2 分类及项目自运行时证据边界。它指出过时的状态文字和非跟踪 crew artifact 引用属于文档卫生问题。该 follow-up 是文档复核，不是新的官方 runtime 证据；未在本地运行官方 Runtime/SDK/Harness，原始资产未改变。本记录所述审查 HEAD、task-151 审计基线 `1ab8657` 与当前更正提交应分别看待；本次更正不扩大审计范围。

### 工程回归门槛复核（2026-11-30，审查基线 HEAD `7bd582a`）

复核时 checkout 为 `compat/native-runtime-audit`，HEAD `7bd582aab68ca34b4e66afc765250197cc4639b5` 与 `origin/compat/native-runtime-audit` 一致，工作树干净。PR #1 在该 HEAD 的 GitHub 检查中，synthetic fixtures（23 项）与 Linux x86_64 native-codec fixtures、Mesa rendered-pixel 两个 workflow run 均通过（runs `46362772682`、`46362780437`、`46362772669`、`46362780439`）；CodeRabbit 状态为 skipped。该 CI 只证明项目自运行时/codec/像素回归，不是官方运行时差分。该 checkout 当时含原始游戏资源，因此复核未直接运行 asset-free suite；使用 GitHub CI 结果，不绕过资源隔离 guard。

本地 Linux ARM64 `godot_port/tools/verify_linux_runtime.sh` 通过，核对了 `libyzk_codec.so` manifest、ELF 架构与导出入口以及 CP932 表（22,560 字节）；`git diff --check` 通过。只读复核 `original-assets-readonly-manifest-2026-11-29.tsv` 时，11 个受保护原始文件的大小和 SHA-256 全部匹配；该次核对仅读取内容，没有检查 metadata，也没有运行游戏。当前复核未重跑真实资源套件或生命周期压力测试；真实资源行为仍以此前隔离、只读 runner 证据为准。此前用户报告的 100-session OOM 仍按无日志、无退出码的未验证失败记录，本轮没有重跑压力测试。

Luna 对当前 HEAD 的独立只读最终复核没有从已检查证据中确认新的开放 P0，但 A01、A04、A06、A14、A15、A19 仍是未关闭的核心 P1 风险候选/未知项，并非六个均已证明的官方契约缺陷。A02/A18 的 MEMORY_STATIC 增长、正常 app-close 与未覆盖的生命周期路径仍属已记录的 P2 缺口；审查未运行 Godot、官方 runtime/SDK 或压力测试。故该工程回归门槛仍为 **BLOCK**：CI 通过与资产哈希匹配不关闭这些候选，也不满足“核心 P0/P1 清零”的完成条件。不得据此标记本 goal 完成；继续保持原行为，等待可审查的新证据或经授权、仅在 CI 执行的 Oracle 差分。

### A14 bounded real-resource follow-up (2026-11-30)

After the task-151 gate review, two single-process real-resource smokes ran with temporary tracing in a staged, read-only game/project copy: `native_story_config_smoke.gd` and `native_story_selection_smoke.gd`. Both printed `PASS` and the parent shell captured exit status 0. The traces entered `MessageFrame::output` (once in config; 100 times in the selected-story path) but did not enter `OutputLogText` or dispatch `File.Open(4)`, `Seek`, `WriteText`, or `Close`. Observed mode-5 opens belonged to `SaveSystemData` / `SaveConfigData` (and `OnGameClear` in the selection run).

The source and staged copies both matched all 11 entries in the original-asset manifest after the runs; Godot received only the staged path, which was non-writable by `nobody`. The raw logs, which include game dialogue output, are not committed. This is additional bounded project-self-runtime reachability evidence—not official-runtime evidence, not proof of unreachability on other paths, and not an A14 closure. No semantics changed; the conservative gate remains **BLOCK** with A14 and the other previously listed P1 risk candidates unresolved. Full method, trace, isolation, and reproduction details are in [`a14-runtime-reachability-followup-2026-11-30.md`](a14-runtime-reachability-followup-2026-11-30.md).

### CI-only Oracle metadata readiness (2026-11-30)

The manual [`oracle-readiness-preflight.yml`](../../.github/workflows/oracle-readiness-preflight.yml) in this PR branch is metadata-shape validation only: it reads non-secret GitHub `vars`, has no Oracle/runtime/SDK/harness or game-asset access, and does not establish license approval or runner readiness. The default branch `main` does not contain this workflow (`gh workflow list --all` lists only the asset-free and tone-pixel workflows); dispatching it against `compat/native-runtime-audit` returned HTTP 404, so no GitHub Actions preflight run was made. The PR was not merged. A names-only repository-variable query returned no configured variable names; the repository-environment query returned no environments. The repository-level self-hosted runner inventory returned `total_count: 0`; this does not claim anything about GitHub-hosted runners, but no dedicated self-hosted runner is currently registered to this repository. The repository owner is a GitHub User, so organization-level variables are not applicable. Running `oracle_metadata_preflight.sh` in a clean environment exited 1 with `NOT_READY`; all nine required non-secret metadata names are missing: `ORACLE_AUTHORIZATION_REF`, `ORACLE_ARTIFACT_REF`, `ORACLE_ARTIFACT_VERSION`, `ORACLE_ARTIFACT_SHA256`, `ORACLE_ARTIFACT_PROVENANCE_REF`, `ORACLE_RUNNER_POLICY`, `ORACLE_HARNESS_REVISION`, `ORACLE_SCENARIO_MANIFEST_SHA256`, and `ORACLE_OUTPUT_POLICY_REF`. No secret values were read, no variables were set, and no official artifact or runtime was accessed. Before any Oracle run, the repository owner must provide approved authorization/provenance and immutable artifact metadata, configure the required isolated ephemeral Windows runner and protected-environment policy, and supply a reviewed harness/scenario/output policy; execution remains CI-only. This readiness snapshot is operational state, not compatibility evidence.
