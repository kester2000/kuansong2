# 宽松 2.0

宽松使用两个入口参与漫漫长夜。本地实验启动固定版本的 LGTBot 裁判，每个 AI 座位运行一个独立 C++ 进程。实战入口连接 SnowLuma，按同一个局面契约向本账号的策略发出决策请求。完整规划、决策编号及变更记录见 [开发文档](docs/development.md)。

## Linux 构建

使用 Python 3.11 或以上版本、支持 C++23 的编译器（裁判游戏使用 C++23）、CMake、Ninja、Git、binutils、Protobuf 开发库和 protoc、gflags、SQLite、libpng、Qt WebEngine Widgets 开发库及 bubblewrap。Qt 离屏渲染须在运行账户下可用。实战驱动额外依赖 Python websockets。

```sh
git submodule update --init lgtbot
bash tools/build-linux.sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

构建脚本校验 `lgtbot.commit`，应用 `patches/lgtbot-linux.patch` 并构建裁判、子进程、Qt 渲染器、区块识别器和座位策略。已有本机上游源码时可设置 `LGTBOT_LOCAL_SOURCE`，从本机读取依赖的固定提交。在线拉取子模块需要能够访问上游仓库。

## 本地对局与复盘

```sh
python3 -m bench.cli --player build/linux-players/long_night/greedy_walk --player build/linux-players/long_night/random_walk --seed 42 -n 4 --jobs 2 --rotate
python3 -m tools.acceptance
TEST_PLAYER=build/linux-players/long_night/stop_baseline .venv/bin/python -m unittest discover -s tests -v
python3 -m bench.profile --width 1 2 4 8 16
```

实验结果写入 `results/<批次>/<局号>-<尝试号>/`。其中 `result.json` 保存得分、排名、故障、种子、构建标识和耗时。`events.jsonl` 保存裁判消息与回执，`trace-座位.jsonl` 保存该座位的逐步视图、动作、候选和预期。单局报告可用 `python3 -m review.report 对局目录 --output 报告路径` 导出，包含候选动作、评分、预期、实际观察和转折点。已有轨迹可用 `python3 -m review.replay 轨迹路径 策略程序路径` 重放。修改协议后运行 `python3 tools/generate_contracts.py` 更新 Python 和 C++ 类型。

多策略两两对战可用 `python3 -m bench.round_robin`。默认每组对手使用同样的 25 个种子，每个种子交换席位各跑一局。赛程从本地裁判公开开局图的原始编号提取区块池，保留原图和逐步轨迹。其余图片使用占位图，适用于只读文字和区块编号的参赛策略。

```sh
python3 -m bench.round_robin \
  build/linux-players/long_night/{kuansong_11_23,kuansong_old,greedy_walk,random_walk,stop_baseline} \
  --jobs 8 --output results/long-night-league
```

日期版策略构建目标为 `kuansong_2026_11_24_v12`。可用同一个入口参加不同人数的默认规则房。以下命令在每个种子下轮换全部三个座位，共运行 60 局。增减参赛程序即可调整人数。

```sh
python3 -m bench.rotation \
  build/linux-players/long_night/{kuansong_2026_11_24_v12,kuansong_11_23,kuansong_old} \
  --seed 510000 --seeds 20 --jobs 6 --output results/three-seat-comparison
python3 -m bench.standings results/three-seat-comparison
```

跨人数评估根据裁判结算的原始游戏分计算 LGTBot 零和分。全桌同分时各席得零分，默认倍率为 1。通宵赛保留每场的裁判排名、程序摘要和回放。选版要求同一组种子的所有对手组合和换座均已结算，再将双人、三人、四人桌的平均零和分等权平均。

### 自迭代赛

每轮先提交 Git 检查点，再使用上一轮按 80%／10%／10% 加权排名的前四名。从最近一次参赛排在后半区的历史版本中抽两位不同的对手。另由 Astra 6.2 Max 结合真实对局复盘或群内打法讨论设计两版，各自编译成独立 C++ 程序。用 `python -m bench.adaptive_round <轮次目录> --previous <上一轮报告> --number <轮号> --candidates <新程序1> <新程序2>` 生成锁定种子、阵容和程序摘要的赛程。首轮使用最近八版本报告。

在 Linux 中执行 `python3 -m bench.adaptive_round <轮次目录> --run`。每个版本在同一批次轮遍所有座位，按人数计的出场比例为 80%／10%／10%。赛程默认 4,400 局，满 50 分钟后才结算。若 58 分钟仍在跑，使用已落盘且满足同一比例的最大整批样本生成报告。将报告和参赛配置提交 Git，再将轮次报告、冠军程序和摘要交给 Sol，由其定向发到测试群并在生产空闲时上线。

当前流程先提交 Git 检查点，检查线上服务日志和实战台账，修复可复现的问题并再次提交。使用 `python -m bench.lane_round <轮次目录> --number <轮号> --candidates <新程序1> <新程序2>` 锁定阵容。同一组八个策略参加所有人数的赛程。按上一轮 80%／10%／10% 加权分选前四名，从历史后半区抽两名，再加入 Astra 6.2 Max 根据实战、群内讨论或已有实现提炼的两个候选。

在 Linux 给同一轮次加 `--run` 开赛。每轮练习预算为 55 分钟，双人 44 分钟，三人和四人各 5 分 30 秒。各人数独立统计完成换座的对局，并按本人数的零和分选冠军。保存赛程、报告和候选到 Git，再由 Sol 把报告发到测试群。生产空闲时，验证并发布按人数切换冠军的组合策略。轮流进行线上诊断和训练，持续到北京时间指定截止时间。

线上隔离服务启动路由程序。路由在首条决策的公开观察中识别裁判公布的人数，并启动对应赛道的 C++ 程序，整局沿用该进程。发布前在隔离服务内检查双人、三人和四人局的响应。

复盘已结束的真人局时，先对齐玩家发言、发言前可见的墙形和声响、紧随其后的操作，再用赛后图核对路线与结算。为一个动作写下可以被推翻的解释，例如“他认为这一回合绕墙能赶到目标格”。用另外几盘中遇到相似局面的玩家操作检验这个解释。重放程序只接收该座位当时的观察。历史局面可以证实候选会在哪一步改走，实际改走后的输赢另用裁判对照实验测量。

晋级复验使用 `python3 -m bench.field_challenge <候选程序> <该人数线上程序> <结果目录> --rivals <对手程序…> --size <人数> --seed <新种子起点> --count <地图数> --jobs <并行数>`。开赛锁定候选、对手、裁判和种子，一半地图让两个版本同桌，另一半让两者分别坐到同一组对手的相同座位。每张图轮遍所有座位。按地图、分对阵类型重采样，以平均零和分增量的单侧 99.5% 下界大于零、两类对阵的平均增量均不为负作为该次通过条件。每次复验使用未参与选版的地图并记录全部尝试。该界限描述单次比较。发布只替换通过复验的人数赛道，保留程序摘要、逐局计分和生产回执。

双人实战出现过双方都走过再主动停步后继续下一回合的情况。用 `python3 -m bench.field_stop_fixture` 从已编译参考裁判生成独立对照实例，再为同一双人候选另选一批地图，给复验命令加上 `--referee build/field-stop-referee/kuansong_cli`。使用 `python3 -m bench.field_release build <当前路由报告> <新发布目录> <原裁判通过的验证目录> --duel-check <对照裁判通过的验证目录>` 构建路由。用 `python3 -m bench.archive_field <本次实验目录> <归档目录>` 逐局重算并保存原始比分。[实战假设和验证记录](bench/evolution_history/2026-11-27-field-report.md)

在已有实战配置的主机上，`python3 -m review.public_duels 开始日期 截止日期 --pages 440 --include-participant` 按北京时间读取已参赛群的公开裁判历史。截止日期当天不计入样本。标准输出是匿名行动、官方轨迹和分页覆盖情况。省略 `--include-participant` 可只导出宽松未参赛的双人局。`python3 -m review.peer_balanced 公开记录.json 评估.json --cutoff 分界日期` 按模式、日期和对手进行验证，得到方向权重及预测分。`python3 -m bench.verify_turn_weights 评估.json --longitudinal` 可核对长期模型的 45 个编译概率。

从发言推测意图时，记录当时已经给该席的线索，以及另一个可能解释同一动作的意图。先用赛后图和裁判轨迹复原行动，再在其他对局检验两种解释。比如 `python3 -m review.wall_memory 行动.json 棋盘标注.json 方向先验.json 输出.json` 能比较收到四面墙况后，对手下一回合避开阻挡的次数和原先方向模型的预测。复验结束后，`python3 -m review.paired_decision 复验目录 输出.json --all-changed-seats` 重跑同图、同对手、同座位下改变零和分的全部组合，核对原始分并找出第一次动作分歧。下一轮候选要同时能解释转胜和转败的路径，另留新地图检验它是否真有增益。

三人以上的同桌对照在每次轮座后交换候选与现网版，固定其他席位，再打一次。同张图的两条结果合并后才计入收益，使双方都经历相同的猎物、追猎者与行动位次。对以前只保存单向轮座的完整赛程，可用 `python3 -m bench.field_seat_order 原复验目录 --jobs 3` 补打缺少的局，输出在其 `paired-order` 子目录。多人发布以这份双向验证报告为准。

若为某一候选另行预先锁定了独立确认，可用 `python3 -m bench.field_confirmation 首次复验目录 独立确认目录 合并结果.json` 核对两批地图互不重叠、裁判和换座方式一致，并分别给出独立与合并统计。发布时把独立确认目录作为本次复验，增加 `--confirmation-first 首次复验目录`，即可把两批逐局核验的结果一起写进发布报告。

## QQ 实战

群内发送 `#宽松 帮助` 查看指令。常用操作为 `#宽松 加入`、`#宽松 退出` 和 `#宽松 战绩`。管理员、指令别名、单机限制与回复设置见[开发文档](docs/development.md#10-群指令兼容)。

实战使用 OneBot v11 WebSocket 协议连接 SnowLuma。配置可用 `group` 指定一个群，也可用 `groups` 指定多个群，空列表表示账号所在的全部群。多群待命共用一个账号的对局占用。

新建 `private/config/`，将 `config.example.toml` 复制到 `private/config/field.toml`，填写本账号、目标群、裁判账号、WebSocket 地址和令牌。默认由账号自行入座；启用 `auto_join` 后，框架会对可信裁判的漫漫长夜报名公告发送一次加入指令。当前房间以源码默认房规为适配基线。SnowLuma 能返回图片内容时会归档原图。如其返回本地图片文件，将 `image_root` 指向驱动共享给宽松的图片目录。

```sh
.venv/bin/python -m field.cli --config private/config/field.toml
```

收发台账位于 `private/data/recordings/<账号>/matches.sqlite3`。重复事件按通道和消息 ID 去重。重启时以已保存的决策视图静默恢复策略，并用群聊和私聊历史对齐接收边界。缺少连续历史、发送回执不明或策略输出不一致时暂停该局并告警。局内原始证据和媒体保留在 `private/`。用 `python3 -m review.field 台账路径 --publish recordings --verify-player 策略路径` 校验并发布脱敏摘要。

## 只读看板与常驻服务

设置 `KUANSONG_REVIEW_PASSWORD`，然后运行 `python3 -m review.web.server`。看板默认监听 `127.0.0.1:8100`，登录名为 `review`。远程访问通过 HTTPS 反向代理或 SSH 转发。看板读取 `results/` 和脱敏的 `recordings/`。实战和看板的 systemd 单元位于 `deploy/`，默认安装路径为 `/opt/kuansong`，使用独立服务账户。真实配置、口令和部署记录放在 `private/`。
