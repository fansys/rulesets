# Rulesets — 多端高精自动化分流规则库

基于 GitHub Actions 每日自动同步、清洗、合并、剪枝并编译多端分流规则集。
源头优先 + 下游细化融合 + 双轨并行输出 + 零历史膨胀发布。

> 目标是全面超越已归档的 `blackmatrix7/ios_rule_script`:
> 直接解析 `v2fly/domain-list-community` 全量源文件,下游再补
> MetaCubeX / Loyalsoldier / ACL4SSR / DustinWin 的细分规则。

## 仓库结构

```text
.
├── .github/workflows/sync.yml   # 每日定时 + 触发工作流
├── custom/                      # 个人规则 (最高优先级与豁免权)
│   ├── Allow.list               # 全局广告白名单 (从 Advertising 中剔除)
│   ├── Aggregated/              # 针对 14 个聚合大集合的补充 (China / Global / Lan)
│   └── Atomic/                  # 针对单个原子规则的补充 (如 OpenAI.list)
├── scripts/build.py             # 解析、融合、剪枝、熔断与多端导出引擎 (纯标准库)
└── README.md
```

`main` 分支只存放构建脚本与 `custom/` 个人规则,构建产物不进 `main`。

## 每日自动更新机制

工作流 `.github/workflows/sync.yml`:

- 定时:每天 UTC 20:00 (北京时间次日 04:00) 运行
- 触发:push 到 `main` 且改了 `custom/**` 或 `scripts/**` 时运行
- 手动:`workflow_dispatch` 可随时手动触发

流程:浅克隆 v2fly 上游 → Python 3.11 跑 `scripts/build.py` 生成全部文本与 JSON
→ mihomo 编译 Clash `.mrs`、sing-box 编译 `.srs` → 进入 `dist/` 初始化独立仓库,
单次强制推送覆盖 **`release` 分支** (`git push --force origin release`)
→ 并行清掉 jsDelivr 上聚合层文件与 README 的缓存。

`release` 分支每次只有一次提交,永久保持仓库体积精简,无历史膨胀。
订阅地址一律走 `release` 分支,不要用 `main`。

## 双轨输出

- `APP/` (原子精细层):全量自动生成 1554 个独立单应用/单服务规则集,
  位于各客户端 `APP/` 子目录下,如 `Loon/APP/Google/Google.list`。
  其中 AI 工具单独放在与 `APP/` 同级的 `AI/` 目录下,如 `Loon/AI/OpenAI/OpenAI.list`;
  另有整合的 `AI` 规则在 `AI/` 根目录,如 `Loon/AI/AI.list`,
  订阅一份即覆盖全部 AI 工具（OpenAI、Claude、Gemini、DeepSeek 等 29 个，
  按 v2fly category-ai-* 分类划定）；OpenAI、Claude、Grok 三个 AI
  聚合组也在 `AI/` 根目录，如 `Loon/AI/OpenAI.list`。
- 聚合策略层:按严格优先级向下减法互斥去重,生成 14 个
  开箱即用的核心策略大集合,除 OpenAI、Claude、Grok 三个 AI 组在
  `AI/` 目录外,其余 11 组直接放在各客户端根目录下,
  如 `Loon/China.list`,完全互斥、零冲突

14 个聚合组优先级 (1 → 14,高优先级已出现的规则会从所有低优先级组剔除):

| 优先级 | 策略组 | 成员 |
| --- | --- | --- |
| 1 | Lan | Private (RFC 私有网段),最高保护,绝不被覆盖 |
| 2 | Hijacking | 运营商劫持与恶意域名拦截 |
| 3 | Advertising | AWAvenue + v2fly/category-ads-all,减去 Allow.list 与保护盾 |
| 4 | OpenAI | 保持纯净 |
| 5 | Claude | 保持纯净 |
| 6 | Grok | 保持纯净 |
| 7 | Google | Google、Gemini、Google GeoIP/ASN |
| 8 | Microsoft | Microsoft、Bing |
| 9 | Twitter | Twitter 域名、GeoIP 与 ASN |
| 10 | Apple | Apple、iCloud,已剥离 AppleTVPlus 与 AppleNews |
| 11 | HKMTMedia | Bahamut、BiliIntl、TVB |
| 12 | GlobalMedia | YouTube、Netflix、Disney、Spotify、TikTok、AppleTVPlus、AppleNews |
| 13 | Global | GeolocationNotCN、GitHub、Telegram、Cloudflare、Discord、Steam、Docker |
| 14 | China | ChinaDomain、Bilibili、Tencent、Alibaba、ByteDance、ChinaIP |

最高保护盾 `protected_direct` = Private + `custom/Aggregated/Lan.list` +
`custom/Aggregated/China.list`,在生成第 3~13 组时被强制减去。
自建的 Cloudflare 站点写进 `custom/Aggregated/China.list` 后,
会自动从 Global 和 Advertising 中豁免。

熔断:构建结束检查核心集合数量 (Advertising ≥ 1000、Global ≥ 5000、
China ≥ 5000,另有 Google / Microsoft ≥ 50),低于阈值直接非零退出,阻止覆盖线上 `release` 分支。
单源下载失败只警告跳过,不中断主流程。

## 7 端订阅 URL

基础地址 (任选其一):

- 原站:`https://raw.githubusercontent.com/fanzbus/rulesets/release/`
- jsDelivr CDN:`https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/`

`<Client>` 为 AdGuard / Clash / Loon / Shadowrocket / Surge / QuantumultX / Singbox 之一,
`<Name>` 为聚合组名 (如 `China`) 或原子名 (如 `Google`,注意大小写与源文件名一致)。

| 客户端 | 聚合组订阅示例 | 原子订阅示例 |
| --- | --- | --- |
| AdGuard | `AdGuard/China.txt` | `AdGuard/APP/Google/Google.txt` |
| Clash | `Clash/China.yaml` | `Clash/APP/Google/Google.yaml` |
| Clash (二进制) | `Clash/China_Domain.mrs`、`China_IP.mrs` | `Clash/APP/Google/Google_Domain.mrs` |
| Loon | `Loon/China.list` | `Loon/APP/Google/Google.list` |
| Shadowrocket | `Shadowrocket/China.list` | `Shadowrocket/APP/Google/Google.list` |
| Surge | `Surge/China.list` | `Surge/APP/Google/Google.list` |
| QuantumultX | `QuantumultX/China.list` | `QuantumultX/APP/Google/Google.list` |
| Singbox | `Singbox/China.json`、`China.srs` | `Singbox/APP/Google/Google.json` |

完整示例 (jsDelivr):

```text
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Clash/China.yaml
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Clash/China_Domain.mrs
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Loon/Global.list
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Singbox/China.srs
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/AdGuard/China.txt
```

Clash 的 `.yaml` 为标准 `payload:` 列表 (IP 规则带 `,no-resolve`);
分离式的 `*_Domain.mrs` 和 `*_IP.mrs` 解决单文件编译丢失 IP 段的问题,
建议优先订阅 `.mrs`。
Singbox 为 `version: 2` 的 `.json` 及编译后的 `.srs`。
AdGuard 为 adblock 语法 (`||域名^`),IP 类规则无法表达已略过,只有域名规则。
Surge 与 Loon 同格式。

AI 整合规则（各端同理，订阅一份覆盖全部 AI 工具）:

```text
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Loon/AI/AI.list
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Clash/AI/AI.yaml
```

OpenAI、Claude、Grok 三个 AI 聚合组也在 `AI/` 根目录（各端同理）:

```text
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Loon/AI/OpenAI.list
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Loon/AI/Claude.list
https://cdn.jsdelivr.net/gh/fanzbus/rulesets@release/Loon/AI/Grok.list
```

## 本地试跑

```bash
# 需先克隆上游 (CI 里由工作流自动做):
git clone --depth=1 https://github.com/v2fly/domain-list-community.git upstream/domain-list-community
python scripts/build.py
# 产物在 dist/,审计报告见 dist/README.md
```

注意:`scripts/build.py` 没有命令行参数,运行时会真实拉取全部下游源并执行
熔断校验 (Advertising ≥ 1000、Global ≥ 5000、China ≥ 5000,另有 Google / Microsoft ≥ 50),
网络不通或上游异常时会直接报错退出,不会覆盖线上 `release` 分支。

## 自定义规则

- 广告白名单:`custom/Allow.list`
- 聚合组补充:`custom/Aggregated/<Name>.list` (如 `China.list`、`Lan.list`)
- 单个原子补充:`custom/Atomic/<Name>.list` (如 `OpenAI.list`)

改完 push 到 `main` 即自动触发一次构建并更新 `release` 分支。

## 数据源与致谢

- [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)
- [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)
- [TG-Twilight/AWAvenue-Ads-Rule](https://github.com/TG-Twilight/AWAvenue-Ads-Rule)
- [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat)
- [Loyalsoldier/clash-rules](https://github.com/Loyalsoldier/clash-rules)
- [ACL4SSR/ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)
- [DustinWin/ruleset_geodata](https://github.com/DustinWin/ruleset_geodata)
- [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script) (已归档,架构参考)
