# 测试失败数据

入口：**缺陷分析助手 → 测试失败数据**，路径为 `/production/defect-search/test-failures`。

## 唯一入口：MongoDB 失败记录

启动、默认每 60 秒的定时刷新、页面“同步失败记录”均只查询测试数据库中 `pipette_` 开头的集合，不扫描日志目录。

- `failure` 是有效的非占位字符串即纳入，即使 `total_result=PASS`。
- `failure` 缺失或为空字符串时兼容旧字段 `failures`；空白、`NA`、`N/A`、`none`、`null`、`-` 等跳过。
- 每条 MongoDB 文档独立展示，身份由集合与文档 ID 决定，不按 SN 合并。沿用上海时间 2026-11-02 起的显示范围，默认查看未确认记录。
- 成功同步后，已删除或失败详情已清空的记录退出当前列表；本地日志不能使其重新出现。
- MongoDB 不可用时提示错误并保留上次成功同步的记录，不回退为日志驱动。仿真模式暂停同步与写回。

旧日志索引不再进入生产列表或自动返修写回队列；原始日志、历史证据与确认保留，不自动继承到 MongoDB 报告。

## 日志仅用于关联分析

只有点击“生成分析”或“重新分析”时，才在当前设备目录内查找归档。候选范围为根目录下名称等于 SN 或以 `SN_` 开头的目录及其子目录，不遍历其他设备目录。目录名只筛选候选，报告内容还必须满足 **完整 SN + 测试模式 + 运行编号**。

支持 Assembly QC / Current/Speed 运行归档。缺少运行编号不按 SN 或最近时间替代。匹配的主报告及右参考快照保留独立来源，只作为原 MongoDB 报告的分析材料，不产生列表行或独立返修确认。

有 `schema_version=1` JSON 时，核对附件并创建只读快照，运行已有规则或模型辅助分析。只有 LOG 时标记结构化证据不足，不生成完整运行分析。没有匹配 JSON 时，有链接则读取 Google 测试页并核对身份、提取明确的 `FAIL`、`FAILED`、`NG` 行；否则使用 MongoDB 失败详情给出检查及复测提示。合并上传缺少某一模式的 JSON 时，该模式仍需工作表或数据库证据。

打开列表、详情和轮询状态不发现日志。已关联文件变化会使旧分析失效；重新生成会重新关联当前归档，包括补传和删除的附件。MongoDB 失败详情变化后旧关联清除，下次生成重新核对。日志变化不改变原测试判定或人工确认绑定的失败版本。

## 配置

```dotenv
# 只在显式分析时读取；缺失不影响失败记录同步。
PRODUCTION_PLATFORM_TEST_FAILURE_DIR=/opt/pipette_assembly_qc_log
# 兼容旧配置名，现表示 MongoDB 失败记录同步间隔。
PRODUCTION_PLATFORM_TEST_FAILURE_SCAN_SECONDS=60
```

支持 `<SN>_<UTC时间>/<报告名>.json` 或 `<SN>/<UTC时间>/<报告名>.json` 布局，以及同名 `.log`、可选 `.encoder.csv`。这是 FastAPI 所在机器的本地路径，跨服务器时需挂载。配置写入 `apps/backend/.env` 后重启后端，`.env.example` 仅为模板。

SQLite 索引和确认历史位于 `PRODUCTION_PLATFORM_DATA_DIR/defect-search/test-failures.sqlite3`，默认在 `apps/backend/data/defect-search/`；备份需包含此数据库，在线备份使用 SQLite backup API。

## 按 SN 和运行编号匹配测试报告链接


列表文件夹列和报告详情提供“测试报告链接”。以当前证据包的 `sn + report_run_id` 为精确匹配键，只去掉首尾空格，不用序列号单字段、最近日期、文件夹时间或 trace `run_id` 代替。不同文件夹的本地报告、分析与返修确认仍分别保存；同文件夹主报告和右参考快照具有相同匹配键时，链接仅显示一次。

默认内置两个只读来源：[1ch 测试报告总表](https://docs.google.com/spreadsheets/d/1eHeq3W0Mr-X6nC0MkNZuuS3DLW097Xtwl2pTkIEpSOU/edit#gid=955163313)和[8ch 测试报告总表](https://docs.google.com/spreadsheets/d/16GY8f7p788fbwxxIEH_Azn1RB-NWl3N7cRZzz-6SA_E/edit#gid=955163313)。根据报告型号及 SN 前缀选择对应来源：`P50S / P1000S` 查 1ch，`P50M / P1000M` 查 8ch，兼容协议型号别名和 `P1KS / P1KM` 序列号前缀。型号未知且 SN 也不能识别、或两者通道冲突时同时查两表；通道仅决定查询范围，匹配仍必须满足完整的 SN 与运行编号。

默认遍历所选总表的所有工作表，按每页表头定位 SN 与 QC Link / CSV Link / Link，兼容现存被标成 Description 的链接列以及普通 URL、超链接、HYPERLINK 公式；没有报告列的统计页不参与匹配。总表目前没有独立运行编号列，因此先找 SN 相同的候选，再读取候选报告的元数据：新格式 `META_DATA_START` 下的 `test_device_id / test_run_id`，旧格式 `METADATA` 下的 `pipette / date`。只有完整读取且两个身份字段一致才匹配；有 gid 时原则上仅核验该页。

部分历史链接仍带默认 `gid=0`，但报告中的 Assembly QC 页已经使用其他 gid。仅当明确指定的 `gid=0` 不存在且工作簿恰好有一个规范化名称为 `Assembly QC` 的数据页时，允许改为核验该页；仍需完整核验 SN 和运行编号，并将“查看测试报告”指向实际页的 gid。存在真实 gid 0、指定其他无效 gid、没有或存在多个 Assembly QC 页时，均不会按此规则跳到其他页。该兼容处理不改写外部总表，且不能凭工作表名称直接认定匹配。

唯一匹配显示“查看测试报告”和“总表位置”；相同目标链接去重，多份不同报告都精确命中时显示多候选，交给人员核对。缺少身份、没有匹配、Google 不可用分别提示；任一候选读取失败时不会宣称“唯一匹配”或“未找到”。查询两表时，任一来源读取失败也不会宣称唯一匹配或未找到；已知通道只受对应来源的读取状态影响，例如 1ch 权限失败不会阻断 8ch 报告匹配。总表指向非 Google 报告的链接不会打开。匹配结果不会写回总表或修改原始失败报告，也不改变证据版本、分析缓存或返修确认。

两个通道的 Google 访问分别在独立后台队列执行，前端仅在组件可见时查询与轮询。总表索引、已核验报告身份和匹配结果默认缓存 300 秒，持久化到 `DATA_DIR/defect-search/test-failure-report-links.sqlite3`；缓存按通道、总表及工作表配置隔离，独立于失败索引，每组来源的身份和结果各最多 1024 项，保留最近 4 组来源配置。失败短暂退避，旧结果明确标为过期。编辑人员可“重新匹配”强制读取最新数据；查看人员可刷新状态，过期数据自动重查。修改表结构或上传新报告后可使用重新匹配，无需重新扫描原始失败文件。

后端复用工程 Google 账号与代理，不依赖浏览器的 Google 登录，也不会弹出 OAuth 授权页。配置 `PRODUCTION_PLATFORM_GOOGLE_TOKEN_PATH` 指向现有 OAuth token，或 `PRODUCTION_PLATFORM_GOOGLE_SERVICE_ACCOUNT_PATH` 指向有权读取总表和候选报告的服务账号；服务账号需获授这些文档的读取权限。配置示例在 `apps/backend/.env.example`：

```dotenv
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_LINKS_ENABLED=true
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_SHEET_ID=16GY8f7p788fbwxxIEH_Azn1RB-NWl3N7cRZzz-6SA_E
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_SHEET_GIDS=
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_1CH_SHEET_ID=1eHeq3W0Mr-X6nC0MkNZuuS3DLW097Xtwl2pTkIEpSOU
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_1CH_SHEET_GIDS=
PRODUCTION_PLATFORM_TEST_FAILURE_REPORT_LINK_REFRESH_SECONDS=300
```

原有 `REPORT_SHEET_ID / REPORT_SHEET_GIDS` 继续配置 8ch 来源；新增 `REPORT_1CH_SHEET_ID / REPORT_1CH_SHEET_GIDS` 仅配置 1ch 来源，双方设置不会相互覆盖。各自的 `SHEET_GIDS` 留空搜索对应总表全部页；指定时填逗号分隔 gid。未设置这些配置时自动使用上述两个内置总表，不需另建 Google 登录凭据；服务器已有账号需能读取相应总表和候选报告。新设置在重启后端后生效。

## 返修确认与查询

确认绑定原 MongoDB 报告及失败版本，保存登录提交人、所选确认人、时间和历史。列表显示最近两条，详情查看完整历史。日志不独立确认，也不自动继承历史日志确认。

后台按原集合、文档 ID 及失败版本同步 `repair_confirmation`、`repair_confirmed_by`；字段变化时更新 `repair_confirmation_updated_at` 和 `sync_updated_at`，原测试 `update_time` 不变，重复同步不改时间。失败时按原有队列退避重试。确认不代表复测通过，不修改测试判定。

支持 SN、型号、完整失败文本、测试模式、上海日期范围和确认状态筛选，分类在分页前统计。详情可选择失败项检索历史缺陷知识库，型号作为独立条件，不自动推断 G3/MINI。草稿仍按登录用户和报告身份保存在浏览器会话。沿用登录、CSRF、编辑权限与并发版本校验。

## API

前缀：`/api/defect-search/test-failures`，保留原路径兼容客户端。

| 接口 | 作用 |
| --- | --- |
| `GET /devices` | MongoDB 失败记录分页、筛选、分类统计 |
| `GET /reports/{id}` | 失败记录详情 |
| `GET /scan` | 最近 MongoDB 同步状态 |
| `POST /scan` | 后台同步 MongoDB，不扫描日志 |
| `GET /reports/{id}/analysis` | 读取已有状态，不发现日志 |
| `POST /reports/{id}/analysis` | 关联该设备同轮归档并生成分析 |
| `GET/POST /reports/{id}/report-link` | 查询或重新匹配测试报告链接 |
| `GET/POST /devices/{id}/confirmations` | 查询确认历史或保存确认 |
| `POST /reports/{id}/confirmation-writeback` | 重试向原 MongoDB 文档同步确认 |

`devices`、`report_folder` 等字段名兼容保留，生产列表每项现为一条 MongoDB 测试记录，不再表示一个日志文件夹。
