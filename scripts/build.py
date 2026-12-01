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
AWAVENUE_URL = "https://raw.githubusercontent.com/TG-Twilight/AWAvenue-Ads-Rule/main/Filters/AWAvenue-Ads-Rule-Clash.yaml"

# 辅助兜底源（补充特定服务 IP 段与大盘兜底）
AUX_META_GEOIP = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/{}.list"
AUX_LOYALSOLDIER = "https://raw.githubusercontent.com/Loyalsoldier/clash-rules/release/{}.txt"

# 下游仓库细化规则融合字典（同名自动并集融合；新名自动创建独立 Atomic 规则集）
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

# 14 个核心聚合大集合（按严格优先级 1 -> 14 排列，向下减法互斥去重）
AGGREGATED_GROUPS = [
    ("Lan", ["Private"]),
    ("Hijacking", ["Hijacking"]),
    ("Advertising", ["Advertising"]),
    ("OpenAI", ["OpenAI"]),
    ("Claude", ["Claude"]),
    ("Grok", ["Grok"]),
    ("Google", ["Google", "Gemini"]),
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
    "Advertising": 1000,
    "Global": 5000,
    "China": 5000,
    "Google": 50,
    "Microsoft": 50,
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


def load_custom_file(filepath):
    if not os.path.exists(filepath):
        return set()
    with open(filepath, "r", encoding="utf-8") as f:
        return parse_aux_lines(f.read())


def optimize_rules(rules):
    """
    双重压缩优化引擎：
    1. 域名后缀 Trie 树剪枝：存在 DOMAIN-SUFFIX,example.com 时，自动移除所有 *.example.com 子项
    2. CIDR 路由网段聚合：使用 ipaddress.collapse_addresses 合并相邻和重叠的 IPv4/IPv6 网段
    """
    suffixes = {val for r_type, val in rules if r_type == "DOMAIN-SUFFIX"}
    v4_nets, v6_nets = [], []
    optimized = set()

    for r_type, val in rules:
        if r_type in ("DOMAIN", "DOMAIN-SUFFIX"):
            parts = val.split(".")
            start_idx = 1 if r_type == "DOMAIN-SUFFIX" else 0
            is_redundant = any(".".join(parts[i:]) in suffixes for i in range(start_idx, len(parts) - 1))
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
def write_client_files(category, name, rules, build_time, out_base="dist"):
    """
    输出 5 端独立规则集：
    - Clash: .yaml + 分离的 _Domain.domain.txt / _IP.ip.txt（供 mihomo 编译双模 .mrs）
    - Loon & Shadowrocket: 各自独立目录的 .list（仿 blackmatrix7 目录层级）
    - QuantumultX: 转换为 HOST-SUFFIX / IP6-CIDR 语法的 .list
    - Singbox: version 2 .json（供 sing-box 编译 .srs）
    """
    sorted_rules = sorted(rules, key=lambda x: (x[0], x[1]))
    if not sorted_rules:
        sorted_rules = [("DOMAIN", "invalid.example.com")]

    clash_lines = ["payload:"]
    clash_domains, clash_ips = [], []
    surge_lines = []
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
            if r_type == "DOMAIN":
                clash_domains.append(val)
                sb_domain.append(val)
            elif r_type == "DOMAIN-SUFFIX":
                clash_domains.append(f"+.{val}")
                sb_suffix.append(val)
            elif r_type == "DOMAIN-KEYWORD":
                sb_keyword.append(val)

    def get_path(client, filename):
        if category == "Atomic":
            d = os.path.join(out_base, client, "Atomic", name)
        else:
            d = os.path.join(out_base, client, "Aggregated")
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

    # 2. Loon & Shadowrocket（独立目录，纯两段式规则）
    header = (
        f"# NAME: {name}\n"
        f"# TYPE: {category}\n"
        f"# UPDATED: {build_time}\n"
        f"# TOTAL: {len(surge_lines)}\n"
    )
    for client in ("Loon", "Shadowrocket"):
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
    print(">>> [Step 2] Fetching source IPs, AWAvenue ads, and auxiliary GeoIP...")
    aux_tasks = [
        ("ChinaIP", True, CHINA_IP_V4_URL),
        ("ChinaIP", True, CHINA_IP_V6_URL),
        ("Advertising", False, AWAVENUE_URL),
        ("Hijacking", False, AUX_LOYALSOLDIER.format("reject")),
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
    # 将 v2fly 的 CategoryAdsAll 合并入 Advertising 主力广告集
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

    print(f">>> [Step 4] Optimizing & exporting {len(atomic_rules)} Atomic rulesets...")
    for pname in sorted(atomic_rules.keys()):
        custom_atomic = load_custom_file(f"custom/Atomic/{pname}.list")
        atomic_rules[pname] = optimize_rules(atomic_rules[pname] | custom_atomic)
        write_client_files("Atomic", pname, atomic_rules[pname], build_time)
    print(">>> [Step 5] Building 14 Aggregated priority policy rulesets...")
    allow_list = load_custom_file("custom/Allow.list")
    custom_agg = {name: load_custom_file(f"custom/Aggregated/{name}.list") for name, _ in AGGREGATED_GROUPS}
    # 最高保护集合（Lan 与自定义 China 直连规则拥有绝对豁免权）
    protected_direct = atomic_rules.get("Private", set()) | custom_agg["Lan"] | custom_agg["China"]
    accumulated_higher_rules = set()
    stats_md = [
        "# 自动化全端高精分流规则库（v2fly 源头驱动 + 下游细化融合）",
        "",
        f"> **最后自动构建时间**：`{build_time}`  ",
        f"> **主力源头**：`v2fly/domain-list-community` + `gaoyifan/china-operator-ip` + `AWAvenue-Ads-Rule`  ",
        f"> **下游融合**：`MetaCubeX` + `Loyalsoldier` + `ACL4SSR` + `DustinWin`  ",
        f"> **精细原子规则集总数**：**{len(atomic_rules)}** 个（位于各客户端 `Atomic/` 目录下）",
        "",
        "## 核心聚合规则集统计（`Aggregated/` - 14 组严格互斥、零冲突）",
        "",
        "| 匹配优先级 | 策略组名称 | 规则总条数 | 域名条数 | IP / ASN 条数 |",
        "| :---: | :--- | :---: | :---: | :---: |",
    ]
    for idx, (group_name, members) in enumerate(AGGREGATED_GROUPS, 1):
        merged = set()
        for m in members:
            merged |= atomic_rules.get(m, set())
        merged |= custom_agg[group_name]
        if group_name == "Apple":
            # v2fly 的 apple 文件 include:apple-tvplus / apple-news 两个外区媒体文件，
            # 必须从 Apple 组剥离，否则 TV+/News 走直连、轮不到 GlobalMedia。
            # 注意：此为集合级精确剥离；Apple 组若含 DOMAIN-SUFFIX,apple.com 这类
            # 宽泛后缀，运行时仍会按后缀覆盖 TV+/News 子域名（后缀覆盖问题需
            # carve-out 感知剪枝另行处理，不在本行范围内）。
            merged -= (atomic_rules.get("AppleTVPlus", set()) | atomic_rules.get("AppleNews", set()))
        if group_name == "Advertising":
            merged -= allow_list
        if group_name not in ("Lan", "China"):
            merged -= protected_direct
        merged -= accumulated_higher_rules
        merged = optimize_rules(merged)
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
    with open("dist/README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(stats_md) + "\n")
    print(">>> [SUCCESS] All rulesets built successfully!")


if __name__ == "__main__":
    main()
