#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import shutil
import ipaddress
import urllib.request
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

# ==============================================================================
# 1. 上游与下游数据源配置
# ==============================================================================
V2FLY_DATA_DIR = "upstream/domain-list-community/data"

# 源头级主力 IP 与去广告源
CHINA_IP_V4_URL = "https://raw.githubusercontent.com/gaoyifan/china-operator-ip/ip-lists/china.txt"
CHINA_IP_V6_URL = "https://raw.githubusercontent.com/gaoyifan/china-operator-ip/ip-lists/china6.txt"
# AdGuard 官方过滤器（Adblock 格式）：按组取域名规则（小而精路线）
# Hijacking = 安全/恶意/诈骗拦截：Online Malicious(208) + Scam(256) + uBO Badware(257)；
# Privacy = 经典低误杀追踪：Peter Lowe(204)（已剔除仅做参数/Cookie/局部修饰的 17/258）；
# EasyPrivacy 独立成组(118)；
# Advertising 精选 = EasyList China(104) + AdGuard Chinese(224)（已移除 5 万+ 的 EasyList 101）。
ADGUARD_FILTER_BASE = "https://filters.adtidy.org/extension/chromium/filters/{}.txt"
ADGUARD_FILTERS = {
    "Hijacking": [208, 256, 257],
    "Privacy": [204],
    "EasyPrivacy": [118],
    "Advertising": [104, 224],
}
# 独立完整版过滤规则集（输出至各客户端根目录，不参与 17 组向下减法，按需订阅）：
# - HijackingFull = 精简 Hijacking + Phishing(255) + Dandelion Anti-Malware(259)
# - PrivacyFull = 精简 Privacy + AdGuard Tracking Protection(3) + RU Counters(212)
# - AdvertisingFull = 精简 Advertising + EasyList(101)
ADGUARD_FULL_EXTRAS = {
    "HijackingFull": ("Hijacking", [255, 259]),
    "PrivacyFull": ("Privacy", [3, 212]),
    "AdvertisingFull": ("Advertising", [101]),
}

# 辅助兜底源（补充特定服务 IP 段、国内劫持/App 隐私追踪与大盘兜底）
AUX_META_GEOIP = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/{}.list"
AUX_META_GEOSITE = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/{}.list"
AUX_LOYALSOLDIER = "https://raw.githubusercontent.com/Loyalsoldier/clash-rules/release/{}.txt"
AUX_BLACKMATRIX7_HIJACKING = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Hijacking/Hijacking.list"
AWAVENUE_URL = "https://raw.githubusercontent.com/TG-Twilight/AWAvenue-Ads-Rule/main/Filters/AWAvenue-Ads-Rule-Clash.yaml"

# 下游仓库细化规则融合字典（同名自动并集融合；新名自动创建独立 APP 规则集）
DOWNSTREAM_EXTENSIONS = {
    "OpenAI": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/openai.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/OpenAi.list",
    ],
    "Claude": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/anthropic.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Claude.list",
    ],
    "Gemini": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/google-gemini.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Gemini.list",
    ],
    "Copilot": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/copilot.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Copilot.list",
    ],
    "Steam": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/steam.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Steam.list",
    ],
    "YouTube": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/youtube.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/YouTube.list",
    ],
    "Netflix": [
        "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/netflix.list",
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Netflix.list",
    ],
    "Emby": [
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/Emby.list",
    ],
    "GameDownloadCN": [
        "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Providers/Ruleset/GameDownloadCN.list",
    ],
    "AI_All_Downstream": [
        "https://raw.githubusercontent.com/DustinWin/ruleset_geodata/mihomo-ruleset/ai.yaml",
    ],
}

# 标准大驼峰命名规范表（仿 blackmatrix7 规范目录名）
PRETTY_NAMES = {
    "openai": "OpenAI",
    "anthropic": "Claude",
    "xai": "Grok",
    "google-gemini": "Gemini",
    "google": "Google",
    "microsoft": "Microsoft",
    "bing": "Bing",
    "github": "GitHub",
    "apple": "Apple",
    "icloud": "iCloud",
    "apple-tvplus": "AppleTVPlus",
    "apple-news": "AppleNews",
    "twitter": "Twitter",
    "telegram": "Telegram",
    "discord": "Discord",
    "youtube": "YouTube",
    "netflix": "Netflix",
    "disney": "Disney",
    "spotify": "Spotify",
    "tiktok": "TikTok",
    "bahamut": "Bahamut",
    "biliintl": "BiliIntl",
    "tvb": "TVB",
    "bilibili": "Bilibili",
    "tencent": "Tencent",
    "alibaba": "Alibaba",
    "bytedance": "ByteDance",
    "cloudflare": "Cloudflare",
    "steam": "Steam",
    "docker": "Docker",
    "private": "Private",
    "cn": "ChinaDomain",
    "geolocation-!cn": "GeolocationNotCN",
    "category-ads-all": "CategoryAdsAll",
}

# 路由级核心 BGP ASN 注入（解决大型平台动态切换 IP 导致静态列表滞后的问题）
CORE_ASNS = {
    "Telegram": ["62041", "62014", "59930", "44907", "211157"],
    "Cloudflare": ["13335", "209242"],
    "Twitter": ["13414"],
    "Netflix": ["2906"],
    "Google": ["15169", "396982"],
}

# 17 个核心聚合大集合（按严格优先级 1 -> 17 排列，向下减法互斥去重）。
# OpenAI / Claude / Grok 三个 AI 聚合组已恢复（在客户端根目录）；
# Gemini 新独立成组（排在 Grok 之后、Google 之前），不再并入 Google 组。
# Privacy / EasyPrivacy 为 AdGuard 追踪组（新建）：排在 Hijacking 之后、
# Advertising 之前；两者只保留 Hijacking 未覆盖的部分（优先级减法自动实现）。
AGGREGATED_GROUPS = [
    ("Lan", ["Private"]),
    ("Hijacking", ["Hijacking"]),
    ("Privacy", ["Privacy"]),
    ("EasyPrivacy", ["EasyPrivacy"]),
    ("Advertising", ["Advertising"]),
    ("OpenAI", ["OpenAI"]),
    ("Claude", ["Claude"]),
    ("Grok", ["Grok"]),
    ("Gemini", ["Gemini"]),
    ("Google", ["Google"]),
    ("Microsoft", ["Microsoft", "Bing"]),
    ("Twitter", ["Twitter"]),
    ("Apple", ["Apple", "iCloud"]),
    ("HKMTMedia", ["Bahamut", "BiliIntl", "TVB"]),
    ("GlobalMedia", ["YouTube", "Netflix", "Disney", "Spotify", "TikTok", "AppleTVPlus", "AppleNews"]),
    ("Global", ["GeolocationNotCN", "GitHub", "Telegram", "Cloudflare", "Discord", "Steam", "Docker"]),
    ("China", ["ChinaDomain", "Bilibili", "Tencent", "Alibaba", "ByteDance", "ChinaIP"]),
]

# 熔断校验阈值（低于此数量判定为上游拉取异常，直接终止并拒绝覆盖线上 release 分支）
MIN_THRESHOLDS = {
    "Hijacking": 1000,
    "Advertising": 1000,
    "Privacy": 1000,
    "EasyPrivacy": 5000,
    "Global": 5000,
    "China": 5000,
    "Google": 50,
    "Microsoft": 50,
}

# AI 工具原子规则集：按 v2fly category-ai-* 分类划定（category-ai-cn /
# category-ai-!cn 的成员，映射到原子名后）+ Gemini / Aixcoder（不在上述
# 分类里、但明确是 AI 工具）。这些原子输出到各客户端 AI/ 目录（与 APP/
# 同级），并在 AI/ 根目录生成整合的 AI 规则（全部 AI 工具的并集，订阅一份
# 即覆盖全部 AI 工具）。
AI_TOOLS = {
    "Aixcoder", "Askdiandian", "CategoryAiCn", "CategoryAiRu",
    "Cerebras", "Claude", "Comfy", "Cursor", "Deepseek", "Doubao",
    "Elevenlabs", "Envato", "Gemini", "GithubCopilot", "GoogleDeepmind",
    "Grok", "Groq", "Huggingface", "JetbrainsAi", "Liveperson", "Manus",
    "MetaAi", "OpenAI", "Perplexity", "Poe", "Trae", "Windsurf",
    "XiaomiAi", "Youmind",
}


# ==============================================================================
# 2. v2fly 原生源文件递归解析器
# ==============================================================================
class V2FlyParser:
    """原生递归解析 v2fly/domain-list-community 源文件（支持 include: 与 @attr 属性标签）"""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.cache = {}

    @staticmethod
    def _attr_to_filter(attr):
        """单个 @attr token 转为 (must, ban)：@X 要求含 X；@-X 要求不含 X。

        v2fly 生成器（domain-list-community/main.go parseInclusion）语义：
        include 行 `@attr1 @-attr2` = 只要含 @attr1 且不含 @attr2 的规则。
        注意 @!cn 是字面属性名 "!cn"（如 espressif.com @!cn），不是"排除 @cn"。
        """
        attr = attr.lower()
        if attr.startswith("-"):
            return frozenset(), frozenset({attr[1:]})
        return frozenset({attr}), frozenset()

    @staticmethod
    def _match_attrs(attrs, musts, bans):
        """v2fly 生成器 isMatchAttrFilters 语义：无属性的规则仅在 musts 为空时保留；
        有属性的规则须含全部 must 且不含任何 ban。"""
        if not attrs:
            return not musts
        return musts <= attrs and not (bans & attrs)

    def resolve(self, spec, visited=None):
        if visited is None:
            visited = set()
        if "@" in spec:
            filename, req_attr = spec.split("@", 1)
            musts, bans = self._attr_to_filter(req_attr)
        else:
            filename, musts, bans = spec, frozenset(), frozenset()
        return self._resolve(filename, musts, bans, visited)

    def _resolve(self, filename, musts, bans, visited=None):
        if visited is None:
            visited = set()
        key = (filename, musts, bans)
        if key in self.cache:
            return self.cache[key]
        if key in visited:
            return set()
        visited.add(key)

        filepath = os.path.join(self.data_dir, filename)
        if not os.path.exists(filepath):
            return set()

        results = set()
        with open(filepath, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.split("#", 1)[0].strip()
                if not line:
                    continue

                tokens = line.split()
                rule_expr = tokens[0]
                attrs = {t[1:].lower() for t in tokens[1:] if t.startswith("@")}

                # 递归展开 include: 指令。include 行自身的 @attr / @-attr 与
                # 调用方过滤条件按 AND 累积（v2fly 生成器逐层过滤语义）；多 attr
                # 不再只取 sorted(attrs)[0]，全部生效。
                if rule_expr.startswith("include:"):
                    inc_target = rule_expr[len("include:"):]
                    inc_musts, inc_bans = set(musts), set(bans)
                    if "@" in inc_target:
                        # 附着式 include:file@attr（v2fly 数据里实际不存在，兼容处理）
                        inc_target, inc_attr = inc_target.split("@", 1)
                        m, b = self._attr_to_filter(inc_attr)
                        inc_musts |= m
                        inc_bans |= b
                    for t in tokens[1:]:
                        if t.startswith("@"):
                            m, b = self._attr_to_filter(t[1:])
                            inc_musts |= m
                            inc_bans |= b
                    results.update(
                        self._resolve(inc_target, frozenset(inc_musts), frozenset(inc_bans), visited.copy())
                    )
                    continue

                # 按累积的 must/ban 过滤当前规则（@-!cn 这类 ban 以前会被
                # 当成 must "-!cn"，导致整文件返回空集，如 geolocation-cn
                # 里 21 个 @-!cn include 全部失效）
                if not self._match_attrs(attrs, musts, bans):
                    continue

                if rule_expr.startswith("full:"):
                    results.add(("DOMAIN", rule_expr[5:].lower()))
                elif rule_expr.startswith("keyword:"):
                    results.add(("DOMAIN-KEYWORD", rule_expr[8:].lower()))
                elif rule_expr.startswith("domain:"):
                    results.add(("DOMAIN-SUFFIX", rule_expr[7:].lower()))
                elif rule_expr.startswith("regexp:"):
                    # 跳过正则表达式以确保 5 大客户端 100% 语法兼容
                    continue
                else:
                    results.add(("DOMAIN-SUFFIX", rule_expr.lower()))

        self.cache[key] = results
        return results


# ==============================================================================
# 3. 通用解析、压缩优化与工具函数
# ==============================================================================
def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Ruleset-Builder)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def to_pretty_name(slug):
    if slug in PRETTY_NAMES:
        return PRETTY_NAMES[slug]
    if "!" in slug or "@" in slug:
        return None
    return "".join(word.capitalize() for word in re.split(r"[-_]", slug))


def parse_aux_lines(text, is_ip_list=False):
    """将各类第三方 .list / .yaml / .txt 格式标准化为 (RULE_TYPE, VALUE) 元组集合"""
    rules = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "payload:", "//", ";")):
            continue

        # 剥离 Clash yaml 前缀 '- ' 与单双引号
        line = re.sub(r"^-\s*['\"]?", "", line)
        line = re.sub(r"['\"]?\s*$", "", line)
        if not line:
            continue

        # 纯 CIDR IP 列表（如 geoip/*.list 或 china.txt）
        if is_ip_list and "," not in line:
            if ":" in line:
                rules.add(("IP-CIDR6", line))
            elif "/" in line:
                rules.add(("IP-CIDR", line))
            continue

        # Loyalsoldier '+.example.com' 简写
        if line.startswith("+."):
            rules.add(("DOMAIN-SUFFIX", line[2:].lower()))
            continue

        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2:
            r_type = parts[0].upper()
            # 兼容 Quantumult X 的 HOST 前缀
            if r_type.startswith("HOST"):
                r_type = r_type.replace("HOST", "DOMAIN", 1)
            if r_type == "IP6-CIDR":
                r_type = "IP-CIDR6"

            r_val = parts[1].lower() if r_type.startswith("DOMAIN") else parts[1]
            if r_type in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6", "IP-ASN"):
                rules.add((r_type, r_val))
        elif "." in line and "/" not in line:
            rules.add(("DOMAIN-SUFFIX", line.lower()))

    return rules


def parse_adblock_lines(text):
    """将 AdGuard 过滤器（Adblock 格式）转为 (RULE_TYPE, VALUE) 元组集合。
    仅接受无条件整域拦截/放行（无 $ 修饰符，或全部修饰符均属于整域级
    all/document/doc/important）；带 $removeparam/$cookie/$third-party/
    $domain=/$script/$popup 等页面或参数级修饰符的规则一律跳过，避免将
    局部/参数改写规则误转为全局域名拦截（如 ||www.baidu.com^$removeparam=...）。
    路径规则、正则、化妆规则略过；IP 字面量转 IP-CIDR/32。"""
    allowed_global_opts = {"all", "document", "doc", "important"}
    block, exc = set(), set()
    ipv4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

    def is_global_rule(opts_str):
        if not opts_str:
            return True
        opts = {o.strip().lower() for o in opts_str.split(",") if o.strip()}
        return bool(opts) and opts <= allowed_global_opts

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("!", "[", "#")):
            continue
        if line.startswith("@@"):
            m = re.match(r"^@@\|\|([A-Za-z0-9._-]+)\^(?:\$(.+))?$", line)
            if m and is_global_rule(m.group(2)):
                exc.add(m.group(1).lower())
            continue
        m = re.match(r"^\|\|([A-Za-z0-9._-]+)\^(?:\$(.+))?$", line)
        if m and is_global_rule(m.group(2)):
            block.add(m.group(1).lower())
    rules = set()
    for d in block:
        if ipv4.match(d):
            rules.add(("IP-CIDR", f"{d}/32"))
            continue
        # 跳过裸顶级域（如 ||bid^ / ||loan^），避免误封整条 TLD
        if "." not in d:
            continue
        # 例外：去掉等于例外域名或是其子域的拦截域名
        if d in exc or (parent_suffixes(d) - {d}) & exc:
            continue
        rules.add(("DOMAIN-SUFFIX", d))
    return rules


def load_custom_file(filepath):
    if not os.path.exists(filepath):
        return set()
    with open(filepath, "r", encoding="utf-8") as f:
        return parse_aux_lines(f.read())


def parent_suffixes(domain):
    """域名（含自身）的全部父后缀链，如 tv.apple.com -> {tv.apple.com, apple.com, com}"""
    parts = domain.split(".")
    return {".".join(parts[i:]) for i in range(len(parts))}


def covered_by_suffixes(val, suffixes):
    """域名/后缀 val 是否被 suffixes 中任一后缀覆盖（含自身相等）"""
    return bool(parent_suffixes(val) & suffixes)


def optimize_rules(rules, protected_parents=None):
    """
    双重压缩优化引擎：
    1. 域名后缀 Trie 树剪枝：存在 DOMAIN-SUFFIX,example.com 时，自动移除所有 *.example.com 子项
    2. CIDR 路由网段聚合：使用 ipaddress.collapse_addresses 合并相邻和重叠的 IPv4/IPv6 网段
    3. 通用 carve-out：protected_parents 是低优先级组域名规则的父后缀集合；
       若本组某后缀覆盖了低优先级组的规则（该后缀出现在 protected_parents 里），
       拆掉该后缀、保留其下明细规则，否则运行时低优先级组的显式规则会被本组
       宽泛后缀先截获（如 Apple 组的 apple.com 截获 GlobalMedia 的 tv.apple.com）。
       carve-out 只针对后缀覆盖，不改变精确规则的归属（精确重复仍由高优先级
       组持有，见 Step 5 的 accumulated 减法）。
    """
    suffixes = {val for r_type, val in rules if r_type == "DOMAIN-SUFFIX"}
    blocked = (suffixes & protected_parents) if protected_parents else set()
    kept_suffixes = suffixes - blocked
    v4_nets, v6_nets = [], []
    optimized = set()

    for r_type, val in rules:
        if r_type in ("DOMAIN", "DOMAIN-SUFFIX"):
            if r_type == "DOMAIN-SUFFIX" and val in blocked:
                continue
            parts = val.split(".")
            start_idx = 1 if r_type == "DOMAIN-SUFFIX" else 0
            is_redundant = any(".".join(parts[i:]) in kept_suffixes for i in range(start_idx, len(parts) - 1))
            if not is_redundant:
                optimized.add((r_type, val))
        elif r_type == "IP-CIDR":
            try:
                v4_nets.append(ipaddress.IPv4Network(val, strict=False))
            except ValueError:
                pass
        elif r_type == "IP-CIDR6":
            try:
                v6_nets.append(ipaddress.IPv6Network(val, strict=False))
            except ValueError:
                pass
        else:
            optimized.add((r_type, val))

    for net in ipaddress.collapse_addresses(v4_nets):
        optimized.add(("IP-CIDR", str(net)))
    for net in ipaddress.collapse_addresses(v6_nets):
        optimized.add(("IP-CIDR6", str(net)))

    return optimized


# ==============================================================================
# 4. 五大客户端格式导出器
# ==============================================================================
def write_client_files(category, name, rules, build_time, out_base="dist", subdir="", flat=False):
    """
    输出 7 端独立规则集：
    - Clash: .yaml + 分离的 _Domain.domain.txt / _IP.ip.txt（供 mihomo 编译双模 .mrs）
    - Loon & Shadowrocket & Surge: 各自独立目录的 .list（Surge 与 Loon 同格式）
    - QuantumultX: 转换为 HOST-SUFFIX / IP6-CIDR 语法的 .list
    - Singbox: version 2 .json（供 sing-box 编译 .srs）
    - AdGuard: adblock 语法 .txt（||域名^）；IP 类规则无法表达，略过
    路径结构：聚合组直接放在各客户端根目录下；原子规则放在各客户端 APP/
    子目录下（按来源名分子目录）；AI 工具在与 APP/ 同级的 AI/ 目录下；
    flat=True 时文件直接落在 <category>/ 根目录（如整合的 AI 规则在
    AI/ 根目录），不建 <Name> 子目录。
    """
    sorted_rules = sorted(rules, key=lambda x: (x[0], x[1]))
    if not sorted_rules:
        sorted_rules = [("DOMAIN", "invalid.example.com")]

    clash_lines = ["payload:"]
    clash_domains, clash_ips = [], []
    surge_lines = []
    adguard_lines = []
    qx_lines = []
    sb_domain, sb_suffix, sb_keyword, sb_ip, sb_asn = [], [], [], [], []

    for r_type, val in sorted_rules:
        if r_type in ("IP-CIDR", "IP-CIDR6"):
            clash_lines.append(f"  - '{r_type},{val},no-resolve'")
            clash_ips.append(val)
            surge_lines.append(f"{r_type},{val},no-resolve")
            qx_lines.append(f"{'IP6-CIDR' if r_type == 'IP-CIDR6' else 'IP-CIDR'},{val}")
            sb_ip.append(val)
        elif r_type == "IP-ASN":
            clash_lines.append(f"  - 'IP-ASN,{val},no-resolve'")
            surge_lines.append(f"IP-ASN,{val},no-resolve")
            # QX 支持 IP-ASN（blackmatrix7 文档：IP-ASN,AS15169,Policy），不删除；
            # 仅按 QX 文档格式补 AS 前缀（裸数字在 QX 侧未确认是否可识别）
            asn_val = val if val.upper().startswith("AS") else f"AS{val}"
            qx_lines.append(f"IP-ASN,{asn_val}")
            try:
                sb_asn.append(int(val))
            except ValueError:
                pass
        else:
            clash_lines.append(f"  - '{r_type},{val}'")
            surge_lines.append(f"{r_type},{val}")
            qx_lines.append(f"{r_type.replace('DOMAIN', 'HOST')},{val}")
            # AdGuard 只支持域名类规则（adblock 语法）：DOMAIN 与
            # DOMAIN-SUFFIX 都写成 ||域名^（后者含子域名，前者会被放宽到
            # 子域名，属可接受的近似）；DOMAIN-KEYWORD 无等价写法、IP 类
            # 规则无法表达，均略过。
            if r_type in ("DOMAIN", "DOMAIN-SUFFIX"):
                adguard_lines.append(f"||{val}^")
            if r_type == "DOMAIN":
                clash_domains.append(val)
                sb_domain.append(val)
            elif r_type == "DOMAIN-SUFFIX":
                clash_domains.append(f"+.{val}")
                sb_suffix.append(val)
            elif r_type == "DOMAIN-KEYWORD":
                sb_keyword.append(val)

    def get_path(client, filename):
        if category in ("APP", "AI"):
            # 原子层：APP/<Name>/ 或 AI/<Name>/；flat=True 时文件直接
            # 落在 <category>/ 根目录（如整合的 AI 规则在 AI/ 根目录）
            base = os.path.join(out_base, client, category, subdir)
            d = base if flat else os.path.join(base, name)
        else:
            # 聚合组直接放在客户端根目录下，不再套 Aggregated/ 一层
            d = os.path.join(out_base, client)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, filename)

    # 1. Clash (.yaml + 双模 .mrs 编译源文件)
    with open(get_path("Clash", f"{name}.yaml"), "w", encoding="utf-8") as f:
        f.write("\n".join(clash_lines) + "\n")
    if clash_domains:
        with open(get_path("Clash", f"{name}_Domain.domain.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(clash_domains) + "\n")
    if clash_ips:
        with open(get_path("Clash", f"{name}_IP.ip.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(clash_ips) + "\n")

    # 2. Loon & Shadowrocket & Surge（独立目录，纯两段式规则）
    header = (
        f"# NAME: {name}\n"
        f"# TYPE: {category}\n"
        f"# UPDATED: {build_time}\n"
        f"# TOTAL: {len(surge_lines)}\n"
    )
    for client in ("Loon", "Shadowrocket", "Surge"):
        with open(get_path(client, f"{name}.list"), "w", encoding="utf-8") as f:
            f.write(header + "\n".join(surge_lines) + "\n")

    # 3. Quantumult X
    qx_header = (
        f"# NAME: {name}\n"
        f"# TYPE: {category}\n"
        f"# UPDATED: {build_time}\n"
        f"# TOTAL: {len(qx_lines)}\n"
    )
    with open(get_path("QuantumultX", f"{name}.list"), "w", encoding="utf-8") as f:
        f.write(qx_header + "\n".join(qx_lines if qx_lines else ["HOST,invalid.example.com"]) + "\n")

    # 4. Sing-box v2 JSON
    sb_rule_obj = {}
    if sb_domain:
        sb_rule_obj["domain"] = sb_domain
    if sb_suffix:
        sb_rule_obj["domain_suffix"] = sb_suffix
    if sb_keyword:
        sb_rule_obj["domain_keyword"] = sb_keyword
    if sb_ip:
        sb_rule_obj["ip_cidr"] = sb_ip
    # 注意:sing-box Headless Rule 没有 ip_asn 字段 (sing-box 1.14.6 实测
    # rule-set compile 报 unknown field "ip_asn"),ASN 只保留在 Clash
    # yaml / Loon / Shadowrocket / QuantumultX 的 IP-ASN 规则里,不写进
    # Singbox JSON,否则 .srs 编译步会失败.
    if not sb_rule_obj:
        sb_rule_obj["domain"] = ["invalid.example.com"]

    with open(get_path("Singbox", f"{name}.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 2, "rules": [sb_rule_obj]}, f, indent=2)

    # 5. AdGuard（adblock 语法 .txt，注释用 !）
    # 注意：DOMAIN 与 DOMAIN-SUFFIX 在 AdGuard 里都会写成 ||域名^，同一域名
    # 若两种类型都有会产生重复行，先去重再写，TOTAL 以去重后为准。
    adguard_lines = list(dict.fromkeys(adguard_lines))
    ag_header = (
        f"! NAME: {name}\n"
        f"! TYPE: {category}\n"
        f"! UPDATED: {build_time}\n"
        f"! TOTAL: {len(adguard_lines)}\n"
    )
    with open(get_path("AdGuard", f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(ag_header + "\n".join(adguard_lines if adguard_lines else ["||invalid.example.com^"]) + "\n")



# ==============================================================================
# 5. 主构建流水线
# ==============================================================================
def main():
    build_time = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if os.path.exists("dist"):
        shutil.rmtree("dist")
    if not os.path.exists(V2FLY_DATA_DIR):
        raise FileNotFoundError(
            f"未找到上游目录 {V2FLY_DATA_DIR}，请先运行: "
            "git clone --depth=1 https://github.com/v2fly/domain-list-community.git upstream/domain-list-community"
        )
    print(">>> [Step 1] Parsing v2fly/domain-list-community upstream...")
    parser = V2FlyParser(V2FLY_DATA_DIR)
    atomic_rules = {}
    for filename in os.listdir(V2FLY_DATA_DIR):
        if os.path.isfile(os.path.join(V2FLY_DATA_DIR, filename)):
            pname = to_pretty_name(filename)
            if pname:
                atomic_rules[pname] = parser.resolve(filename)
    # 注入标准 RFC 私有局域网 IP 段
    atomic_rules.setdefault("Private", set()).update({
        ("IP-CIDR", "10.0.0.0/8"),
        ("IP-CIDR", "172.16.0.0/12"),
        ("IP-CIDR", "192.168.0.0/16"),
        ("IP-CIDR", "127.0.0.0/8"),
        ("IP-CIDR", "169.254.0.0/16"),
        ("IP-CIDR6", "fc00::/7"),
        ("IP-CIDR6", "fe80::/10"),
    })
    print(">>> [Step 2] Fetching source IPs, Hijacking, Privacy, and auxiliary GeoIP...")
    aux_tasks = [
        ("ChinaIP", True, CHINA_IP_V4_URL),
        ("ChinaIP", True, CHINA_IP_V6_URL),
        ("Hijacking", False, AUX_BLACKMATRIX7_HIJACKING),
        ("Privacy", False, AWAVENUE_URL),
        ("Privacy", False, AUX_META_GEOSITE.format("win-spy")),
        ("ChinaDomain", False, AUX_LOYALSOLDIER.format("direct")),
        ("GeolocationNotCN", False, AUX_LOYALSOLDIER.format("proxy")),
        ("Telegram", True, AUX_META_GEOIP.format("telegram")),
        ("Google", True, AUX_META_GEOIP.format("google")),
        ("Netflix", True, AUX_META_GEOIP.format("netflix")),
        ("Twitter", True, AUX_META_GEOIP.format("twitter")),
        ("Cloudflare", True, AUX_META_GEOIP.format("cloudflare")),
    ]
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [(pname, is_ip, url, pool.submit(fetch_url, url)) for pname, is_ip, url in aux_tasks]
        for pname, is_ip, url, fut in futures:
            try:
                atomic_rules.setdefault(pname, set()).update(parse_aux_lines(fut.result(), is_ip_list=is_ip))
            except Exception as e:
                print(f"[Warn] Aux source fetch failed ({url}): {e}")
    # AdGuard 官方过滤器（Adblock 格式）：精简四组 + 独立完整版额外过滤器
    print(">>> [Step 2b] Fetching AdGuard filters (Adblock format)...")
    adguard_tasks = []
    full_extra_rules = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for pname, fids in ADGUARD_FILTERS.items():
            for fid in fids:
                url = ADGUARD_FILTER_BASE.format(fid)
                adguard_tasks.append((False, pname, fid, pool.submit(fetch_url, url)))
        for full_name, (_, fids) in ADGUARD_FULL_EXTRAS.items():
            for fid in fids:
                url = ADGUARD_FILTER_BASE.format(fid)
                adguard_tasks.append((True, full_name, fid, pool.submit(fetch_url, url)))
        for is_full, target_name, fid, fut in adguard_tasks:
            try:
                parsed = parse_adblock_lines(fut.result())
                dest = full_extra_rules if is_full else atomic_rules
                dest.setdefault(target_name, set()).update(parsed)
                print(f"  [AdGuard] filter {fid} -> {target_name}: {len(parsed)} rules")
            except Exception as e:
                print(f"[Warn] AdGuard filter fetch failed ({fid}): {e}")
    # 将 v2fly 对应原子集并入聚合主力组：
    # CategoryHttpdnsCn -> Hijacking；CategoryTelemetry -> Privacy；CategoryAdsAll -> Advertising
    atomic_rules.setdefault("Hijacking", set()).update(atomic_rules.get("CategoryHttpdnsCn", set()))
    atomic_rules.setdefault("Privacy", set()).update(atomic_rules.get("CategoryTelemetry", set()))
    atomic_rules.setdefault("Advertising", set()).update(atomic_rules.get("CategoryAdsAll", set()))
    print(">>> [Step 3] Merging downstream fine-grained rulesets...")
    downstream_tasks = []
    with ThreadPoolExecutor(max_workers=16) as pool:
        for target_name, urls in DOWNSTREAM_EXTENSIONS.items():
            for url in urls:
                is_ip = "/geoip/" in url
                downstream_tasks.append((target_name, is_ip, url, pool.submit(fetch_url, url)))
        for target_name, is_ip, url, fut in downstream_tasks:
            try:
                parsed = parse_aux_lines(fut.result(), is_ip_list=is_ip)
                atomic_rules.setdefault(target_name, set()).update(parsed)
            except Exception as e:
                print(f"[Warn] Downstream extension failed ({url}): {e}")
    # 注入核心 BGP ASN
    for pname, asns in CORE_ASNS.items():
        atomic_rules.setdefault(pname, set())
        for asn in asns:
            atomic_rules[pname].add(("IP-ASN", asn))

    print(f">>> [Step 4] Optimizing & exporting {len(atomic_rules)} APP rulesets...")
    atomic_raw = {}
    for pname in sorted(atomic_rules.keys()):
        custom_atomic = load_custom_file(f"custom/Atomic/{pname}.list")
        raw = atomic_rules[pname] | custom_atomic
        atomic_raw[pname] = raw
        atomic_rules[pname] = optimize_rules(raw)
        # AI 工具单独放与 APP/ 同级的 AI/ 目录；其余原子仍在 APP/ 下
        if pname in AI_TOOLS:
            write_client_files("AI", pname, atomic_rules[pname], build_time)
        else:
            write_client_files("APP", pname, atomic_rules[pname], build_time)
    # 整合 AI 规则：全部 AI 工具原子规则的并集，再做一次剪枝去重，
    # 放在 AI/ 根目录（订阅一份即覆盖全部 AI 工具）。flat=True 使文件
    # 直接落在 AI/ 根目录，不建 AI/AI/ 子目录。
    ai_merged = set()
    for pname in sorted(AI_TOOLS):
        ai_merged |= atomic_rules.get(pname, set())
    ai_merged = optimize_rules(ai_merged)
    write_client_files("AI", "AI", ai_merged, build_time, flat=True)
    print(f"  [AI] AI merged -> Total: {len(ai_merged)} (from {len(AI_TOOLS & set(atomic_rules))} AI tools)")
    print(">>> [Step 5] Building 17 Aggregated priority policy rulesets...")
    allow_list = load_custom_file("custom/Allow.list")
    custom_agg = {name: load_custom_file(f"custom/Aggregated/{name}.list") for name, _ in AGGREGATED_GROUPS}
    # 最高保护集合（Lan 与自定义 China 直连规则拥有绝对豁免权）
    protected_direct = atomic_raw.get("Private", set()) | custom_agg["Lan"] | custom_agg["China"]
    # 各组原始域名规则（未剪枝）：供 carve-out 保护集使用。用原始集合算，
    # 超集是安全的（多拆无害，漏拆才有害），但须在循环里排除已被当前组
    # 及更高组持有或覆盖的部分（见 claimed_exact / higher_raw_suffixes）。
    group_raw_domains = {}
    for gname, members in AGGREGATED_GROUPS:
        rules = set()
        for m in members:
            for r_type, val in atomic_raw.get(m, set()):
                if r_type in ("DOMAIN", "DOMAIN-SUFFIX"):
                    rules.add((r_type, val))
        for r_type, val in custom_agg[gname]:
            if r_type in ("DOMAIN", "DOMAIN-SUFFIX"):
                rules.add((r_type, val))
        group_raw_domains[gname] = rules
    accumulated_higher_rules = set()
    stats_md = [
        "# 自动化全端高精分流规则库（v2fly 源头驱动 + 下游细化融合）",
        "",
        f"> **最后自动构建时间**：`{build_time}`  ",
        f"> **主力源头**：`v2fly/domain-list-community` + `gaoyifan/china-operator-ip` + `AdGuard 官方过滤器`  ",
        f"> **下游融合**：`MetaCubeX` + `Loyalsoldier` + `ACL4SSR` + `DustinWin`  ",
        f"> **精细原子规则集总数**：**{len(atomic_rules)}** 个（其中 {len(atomic_rules) - len(AI_TOOLS & set(atomic_rules))} 个在各客户端 `APP/` 目录下，{len(AI_TOOLS & set(atomic_rules))} 个 AI 工具在与 `APP/` 同级的 `AI/` 目录下；另有整合的 `AI` 规则（{len(ai_merged)} 条）在 `AI/` 根目录）",
        "",
        "## 核心聚合规则集统计（17 组严格互斥、零冲突）",
        "",
        "| 匹配优先级 | 策略组名称 | 规则总条数 | 域名条数 | IP / ASN 条数 |",
        "| :---: | :--- | :---: | :---: | :---: |",
    ]
    # 排在当前组之前（含当前组）的各组原始规则精确集合，及严格更高组的
    # 原始后缀集合：用于 carve-out 保护集的排除。低优先级组的某条规则，
    # 若已被当前组或更高组精确持有、或被更高组原始后缀覆盖，则它实际不会
    # 落到低优先级组，不应据此拆当前组的后缀——否则如 Microsoft 的 644 个
    # 后缀会被 Global 原始集里的同名规则（category-companies 全量 include
    # 了 microsoft 文件）全部误拆。
    # carve-out 保护对象：仅媒体组（HKMTMedia / GlobalMedia）的显式规则受保护，
    # 不被厂商组宽泛后缀截获（如 TV+ 不被 Apple 的 apple.com 截获）。
    # 广告组永不参与 carve-out（拦截须最大化）；其他组（Google/Microsoft 等）
    # 的后缀不拆——它们的触发规则多为 Global/China 原始集里的偶然收录
    #（如 time.google.com、mcr.microsoft.com），拆后缀会丢掉整片未列名子域名。
    CARVEOUT_MEDIA_GROUPS = ("HKMTMedia", "GlobalMedia")
    claimed_exact = set()
    higher_raw_suffixes = set()
    for idx, (group_name, members) in enumerate(AGGREGATED_GROUPS, 1):
        group_raw = set()
        for m in members:
            group_raw |= atomic_raw.get(m, set())
        group_raw |= custom_agg[group_name]
        if group_name == "Apple":
            # v2fly 的 apple 文件 include:apple-tvplus / apple-news 两个外区媒体文件，
            # 必须从 Apple 组剥离，否则 TV+/News 走直连、轮不到 GlobalMedia。
            # 注意：这里在原始（未剪枝）集合上减，TV+ 的 8 条精确规则此时仍是
            # 成员，减法有效；剪枝后做同样减法是 no-op。剥离后的 group_raw 同
            # 时进 claimed_exact，这样 TV+ 规则才不会被误判为“Apple 已精确
            # 持有”而从保护集里排除——配合下面的通用 carve-out（拆掉覆盖
            # TV+ 的 apple.com 等后缀），TV+ 才能真正落到 GlobalMedia。
            group_raw -= (atomic_raw.get("AppleTVPlus", set()) | atomic_raw.get("AppleNews", set()))
        claimed_exact |= group_raw
        # 通用 carve-out 保护集（仅媒体组规则受保护，广告组不参与）：
        # 低优先级媒体组的原始域名规则中，排除已被当前组及更高组精确持有、
        # 或被更高组原始后缀覆盖的部分；剩余规则的父后缀集合即本组后缀的禁区。
        later_parents = set()
        if group_name != "Advertising":
            for later_name, _ in AGGREGATED_GROUPS[idx:]:
                if later_name not in CARVEOUT_MEDIA_GROUPS:
                    continue
                for r_type, val in group_raw_domains[later_name]:
                    if (r_type, val) in claimed_exact:
                        continue
                    if covered_by_suffixes(val, higher_raw_suffixes):
                        continue
                    later_parents |= parent_suffixes(val)
        merged = set(group_raw)
        if group_name == "Advertising":
            merged -= allow_list
        if group_name not in ("Lan", "China"):
            merged -= protected_direct
        merged -= accumulated_higher_rules
        # 覆盖感知减法：丢弃已被高优先级组后缀覆盖的规则（运行时反正先命中
        # 高优先级组，留着是死规则）；只针对域名规则，IP/ASN 不动。
        higher_suffixes = {val for r_type, val in accumulated_higher_rules if r_type == "DOMAIN-SUFFIX"}
        if higher_suffixes:
            merged = {
                (r_type, val)
                for r_type, val in merged
                if r_type not in ("DOMAIN", "DOMAIN-SUFFIX") or not covered_by_suffixes(val, higher_suffixes)
            }
        merged = optimize_rules(merged, protected_parents=later_parents)
        higher_raw_suffixes |= {val for r_type, val in group_raw if r_type == "DOMAIN-SUFFIX"}
        accumulated_higher_rules |= merged
        if group_name in MIN_THRESHOLDS and len(merged) < MIN_THRESHOLDS[group_name]:
            raise RuntimeError(
                f"[CRITICAL] 熔断触发：{group_name} 最终规则数仅为 {len(merged)}，低于安全阈值 {MIN_THRESHOLDS[group_name]}！"
            )
        write_client_files("Aggregated", group_name, merged, build_time)
        domain_cnt = sum(1 for r in merged if r[0].startswith("DOMAIN"))
        ip_asn_cnt = len(merged) - domain_cnt
        print(f"  [{idx:02d}] {group_name:<12} -> Total: {len(merged):<6} (Domain: {domain_cnt}, IP/ASN: {ip_asn_cnt})")
        stats_md.append(f"| {idx} | **{group_name}** | {len(merged)} | {domain_cnt} | {ip_asn_cnt} |")

    print(">>> [Step 5b] Building standalone Full rulesets at client root...")
    stats_md.extend([
        "",
        "## 独立完整版规则集（客户端根目录，不参与 17 组互斥减法）",
        "",
        "| 规则集名称 | 基础组 | 规则总条数 | 域名条数 | IP / ASN 条数 |",
        "| :--- | :--- | :---: | :---: | :---: |",
    ])
    for full_name, (base_name, _) in ADGUARD_FULL_EXTRAS.items():
        merged = set(atomic_raw.get(base_name, set())) | custom_agg.get(base_name, set()) | full_extra_rules.get(full_name, set())
        if base_name == "Advertising":
            merged -= allow_list
        merged -= protected_direct
        merged = optimize_rules(merged)
        if base_name in MIN_THRESHOLDS and len(merged) < MIN_THRESHOLDS[base_name]:
            raise RuntimeError(
                f"[CRITICAL] 熔断触发：{full_name} 最终规则数仅为 {len(merged)}，低于安全阈值 {MIN_THRESHOLDS[base_name]}！"
            )
        write_client_files("Full", full_name, merged, build_time)
        domain_cnt = sum(1 for r in merged if r[0].startswith("DOMAIN"))
        ip_asn_cnt = len(merged) - domain_cnt
        print(f"  [Full] {full_name:<15} -> Total: {len(merged):<6} (Domain: {domain_cnt}, IP/ASN: {ip_asn_cnt})")
        stats_md.append(f"| **{full_name}** | {base_name} | {len(merged)} | {domain_cnt} | {ip_asn_cnt} |")

    with open("dist/README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(stats_md) + "\n")
    print(">>> [SUCCESS] All rulesets built successfully!")


if __name__ == "__main__":
    main()

