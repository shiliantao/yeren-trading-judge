# 野人龙头和趋势战法 Skill 安装说明（供 AI Agent 读取执行）

> 本文件面向 Codex 等 AI Agent：当用户让你“安装这个技能”时，按以下步骤执行。
> 人类用户请直接阅读 [README.md](README.md)。

## 技能信息

- 名称：`yeren-trading-judge`。
- 仓库：`https://github.com/shiliantao/yeren-trading-judge`。
- 结构：仓库根目录即技能目录，入口为根目录的 `SKILL.md`。
- 参考规则：`references/` 下 6 个 Markdown 文件。
- 可选工具：`scripts/analyze_trend.py`，用于本地日线 CSV 计算。
- 核心规则不需要网络请求或密钥；只有运行 CSV 脚本时需要 Python、pandas 和 numpy。
- 技能不会自动下单，也不应连接第三方自动交易工具。

## 安装前检查

1. 如果目标目录已经存在同名技能，先备份用户自行修改的文件，不要直接覆盖。
2. 确认目标平台支持 Agent Skill 的 `SKILL.md` frontmatter。
3. 安装后检查 `references/patterns.md`、`references/source-map.md` 和 `scripts/analyze_trend.py` 是否存在，避免沿用旧版不完整目录。

## Codex 用户级安装

```bash
git clone https://github.com/shiliantao/yeren-trading-judge.git ~/.agents/skills/yeren-trading-judge
```

Windows PowerShell：

```powershell
git clone https://github.com/shiliantao/yeren-trading-judge.git "$env:USERPROFILE\.agents\skills\yeren-trading-judge"
```

## Codex 仓库级安装

```bash
mkdir -p .agents/skills
git clone https://github.com/shiliantao/yeren-trading-judge.git .agents/skills/yeren-trading-judge
```

## 已存在旧版时

如果旧版来自同一 Git 仓库且没有个人修改：

```bash
cd yeren-trading-judge
git pull
```

如果不是 Git 克隆目录，先备份个人修改，再重新克隆到空目录。不要在没有备份的情况下执行强制清理。

## Kimi Work

可以导入仓库根目录的 `yeren-trading-judge.skill`，或者把仓库目录复制到当前环境使用的 Skills 目录。实际目录以当前 Kimi Work 的技能发现路径为准。

## 可选：CSV 脚本依赖

```bash
python -m pip install pandas numpy
python scripts/analyze_trend.py path/to/daily.csv -o trend.json
```

输入至少包含 `date/open/high/low/close/volume`，支持常见中文表头。推荐至少 100 行、最好 130 行以上的一致复权日线。

## 安装后验证

1. 确认目标目录的 `SKILL.md` 存在，且 `name` 为 `yeren-trading-judge`。
2. 确认 6 个 `references/*.md` 文件齐全。
3. 重启 Agent 或重新加载 Skills。
4. 显式测试：

```text
$yeren-trading-judge 用这套体系分析当前市场的情绪周期，并列出还缺哪些数据。
```

5. 再做一项数据边界测试：只提供一只股票的日线，要求分析龙头地位。正确行为应是说明“单只日线不足以证明龙头地位”，而不是直接封龙头。

## 卸载

删除对应技能目录即可。卸载前确认目录中没有需要保留的个人修改、行情 CSV 或分析结果。
