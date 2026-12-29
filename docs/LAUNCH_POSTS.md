# Launch & Community Distribution Kit (v6.1 — Real Public Benchmark Catches)

Ready-to-post announcements grounded 100% in reproducible findings from official public benchmarks (`SWE-bench/experiments` and `nnadgi01/corebench-analysis`).

---

## 1. X / Twitter Thread (English)

**Tweet 1 (Hook + attach `docs/assets/swebench-lite-84-audit.png`)**
> We audited all **84 official SWE-bench Lite submissions** with our deterministic eval linter (**EvalSkill v6.2, MIT**).
>
> • **16/84 (19%)** have missing container logs (`no_logs > 0`, up to 42 tasks / +14.0 pp)
> • **7/66 (10.6%)** adjacent leaderboard ranks are unresolved once you stop scoring missing logs as 0
> • Try the zero-upload browser Playground: https://toadpresident.github.io/EvalSkill/ 🧵👇

**Tweet 2 (Live SWE-bench Lite catch + attach `docs/assets/xray-swebench-lite.png`)**
> Real catch #1 — Official SWE-bench Lite (`20250310_codefuse-cgm` vs `20250226_sweagent_claude-3-7`):
>
> Naive leaderboard: 44.00% vs 48.00% (**-4.00 pp**)
> Why? 29 tasks had `no_logs` and got silently scored as 0.
>
> Run 1 command directly on the upstream GitHub URLs:
> `evalskill check "codefuse-cgm=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250310_codefuse-cgm/results/results.json" "sweagent-claude3.7=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250226_sweagent_claude-3-7-sonnet-20250219/results/results.json" --total-tasks 300`
>
> Exact bounds: **[-4.00, +5.67] pp** + exact 29 instance IDs in `follow_up.json`.

**Tweet 3 (Live CORE-Bench catch + attach `docs/assets/xray-corebench-repeats.png`)**
> Real catch #2 — Official CORE-Bench reliability logs (`codex|gpt-5` vs `codex|gpt-5.3-codex`, 39 tasks × 5 runs):
>
> • On `pass@5` (at least 1 of 5): **gpt-5 wins 100.0% vs 97.4%** (+2.56 pp)
> • On `pass^5` (all 5 of 5): **gpt-5.3-codex wins 89.7% vs 76.9%** (+12.82 pp)
> • Treating 195 rows as independent shrinks the 95% CI by **33%**!

**Tweet 4 (Install, GitHub Action & Playground CTA)**
> Works natively on **Promptfoo JSON**, **Inspect AI `.eval`**, **SWE-bench**, **lm-eval**, and CSV/JSONL—with a 6-line **GitHub Action** that posts sticky PR X-Ray comments and blocks merges on fake wins.
>
> • Try in browser (zero upload): https://toadpresident.github.io/EvalSkill/
> • Claude Code / Codex / Cursor skill: `npx skills add ToadPresident/EvalSkill --skill benchmark-doctor`
> • GitHub (MIT): https://github.com/ToadPresident/EvalSkill

---

## 2. Hacker News / Reddit (`r/MachineLearning`, `r/LocalLLaMA`)

**Title:** `Show HN: EvalSkill – A deterministic linter & X-Ray for LLM benchmarks (caught real flips on SWE-bench Lite & CORE-Bench)`

**Body:**
> Hi HN — I built **EvalSkill (v6.1, MIT)**, a deterministic Python linter (`evalskill check`) and coding-agent skill set for catching silent evaluation bugs before you publish a leaderboard, model card, or paper table.
>
> Two real catches you can reproduce directly against upstream public GitHub logs in one command:
>
> 1. **Official SWE-bench Lite (`codefuse-cgm` vs `sweagent_claude-3-7`, 300 tasks):** Scoring 29 `no_logs` tasks as 0 gives a `-4.00 pp` gap (`44.00%` vs `48.00%`). Keeping them ungraded yields exact Manski completion bounds of `[-4.00, +5.67] pp` (crossing 0 — winner unresolved) and exports the exact 29 instance IDs to `follow_up.json`.
> 2. **Official CORE-Bench reliability runs (`codex|gpt-5` vs `codex|gpt-5.3-codex`, 39 tasks × 5 runs):** `gpt-5` wins `pass@5` (`100.0%` vs `97.4%`, `+2.56 pp`), while `gpt-5.3-codex` wins `pass^5` (`89.7%` vs `76.9%`, `+12.82 pp`). Naive row-level resampling also shrinks the 95% CI by 33% relative to task-clustered bootstrap (`[-7.69, +1.54]` vs `[-9.74, +4.10]` pp).
>
> What `evalskill check` lints deterministically (zero LLM guessing, optional `--fail-on critical` CI gate, single-file offline SVG HTML dashboard):
> - `E001`: Missing/error/`no_logs` grades silently scored as 0
> - `E002`: Judge-switch regrading mixed with regenerated answers (SHA-256 hash drift)
> - `E003`: Timely submission vs passing workspace state reversals under step caps
> - `W001`/`W002`: `pass@k` vs `pass^k` flips & unequal repeat depths
> - `W003`: Pseudoreplication CI shrinkage (row-level vs task-cluster bootstrap)
> - `W004`/`W006`: Frontier ceiling saturation & conflicting score columns
> - Plus `evalskill plan budget-only` (tells you with zero data when breadth dominates and you can skip running a pilot!)
>
> Try it locally with `uvx` or install as an Agent Skill:
> ```sh
> uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite
> npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
> ```
> Repo: https://github.com/ToadPresident/EvalSkill

---

## 3. 中文社区帖（知乎 / V2EX / 小红书 / 公众号）

**标题：** 我给 AI 评测写了个“ESLint”（EvalSkill v6.1）：一行命令扫了 SWE-bench Lite 和 CORE-Bench 官方公开日志，抓出 3 个极隐蔽的榜单陷阱

**正文：**
写代码有 ESLint / Ruff，但发大模型榜单和论文表格前，大家几乎都是在“裸奔”算平均分。

我开源了一个确定性 AI 评测体检器 + Coding Agent Skill（**EvalSkill v6.1，MIT 协议**），一行命令 `evalskill check` 直接给你的评测日志拍 X 光片，输出红/黄/绿终端体检卡和带矢量 SVG 图表的离线 HTML 报告。

分享两个**直接对着官方公开 GitHub 日志跑出来的真实抓包**（100% 一行可复现）：

1. **官方 SWE-bench Lite（300 题）：29 道 `no_logs` 题把“胜负未定”算成了“-4.00 pp 惨败”**
   - 对比官方公开的 `20250310_codefuse-cgm` vs `20250226_sweagent_claude-3-7-sonnet`：
   - 榜单直接把没日志的题算 0 分，表面结果是 `44.00% vs 48.00%`（差 -4 个百分点）；
   - `evalskill check` 保留这 29 道未评题，直接算出精确完成区间是 **`[-4.00, +5.67] pp`**（横跨 0 线，胜负根本没定），并直接吐出精确的 29 个 instance ID 清单。

2. **官方 CORE-Bench 前沿可靠性多轮日志（39 题 × 5 次）：同一批数据，指标一换冠军反转 + CI 虚窄 33%**
   - 对比官方的 `codex|gpt-5` 和 `codex|gpt-5.3-codex`：
   - 看 **`pass@5`**（5 次里对 1 次）：`gpt-5` 拿了 **100.0%** 赢过 `gpt-5.3-codex` 的 **97.4%**（+2.56 pp）；
   - 看 **`pass^5`**（5 次全对）：`gpt-5.3-codex` **89.7%** 反杀 `gpt-5` 的 **76.9%**（领先 12.82 pp）！
   - 更隐蔽的是：**如果把 195 条重复记录当成独立样本算 95% 置信区间，区间宽度比按 39 个任务聚类虚窄了整整 33%**！同时该 split 里 7 个前沿配置已有 3 个超过 95% 触及天花板。

支持 Plain CSV / JSONL / **SWE-bench**（含官方 `results.json`）/ **Inspect AI** / **lm-eval**，还能 `--fail-on critical` 挂进 CI 当发榜门禁。

10 秒体验（直接配图 `hero-terminal-xray.png` + `xray-swebench-lite.png`）：
```sh
# Python 一行免装体验
uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite

# 或装进 Claude Code / Codex / Cursor / OpenCode
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
```
GitHub：https://github.com/ToadPresident/EvalSkill

---

## 4. Directory Submission Checklist

- [ ] Run `npx skills add ToadPresident/EvalSkill --skill benchmark-doctor` (telemetry enabled) for `skills.sh` indexing.
- [ ] Submit PR to `awesome-agent-skills` / `awesome-claude-skills` / `awesome-llm-eval`.
- [ ] Optional: `uv build && uv publish` to PyPI so users can run `uvx evalskill check ...` directly.
