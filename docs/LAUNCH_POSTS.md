# Launch & Community Distribution Kit

Ready-to-post announcements grounded strictly in reproducible examples from this repository, plus directory submission targets.

---

## 1. X / Twitter Thread (English)

**Tweet 1 (Hook + screenshot `docs/assets/benchmark-doctor-judge.png`)**
> Your leaderboard flipped after switching LLM judges. Did the new judge actually disagree—or did 2 prompts silently regenerate and 3 tasks time out?
>
> We built **EvalSkill (v6.0, MIT)**—a set of deterministic Python diagnostics & Agent Skills for Claude Code / Codex / Cursor that catches eval illusions in 1 command. 🧵👇

**Tweet 2 (The judge-drift trap)**
> Naive averages on 12 tasks:
> • Before (Judge-v1): Alpha 8.08 vs Beta 6.50 (+1.58)
> • After (Judge-v2): Alpha 6.89 vs Beta 7.50 (ID-matched gap flips to −0.22!)
>
> `evalskill doctor judge grades.csv` checks answer SHA-256 hashes and missing grades:
> On hash-matched fixed answers, Alpha **still leads +1.43**. The flip came from 2 changed outputs + 3 missing Alpha grades—and it exports the exact 7 records to regrade.

**Tweet 3 (Unequal repeats + SWE-bench error_ids + screenshot `docs/assets/repeat-comparison.png`)**
> Two more traps we see constantly in AI evals:
> 1. Comparing `pass@k` vs `pass^k` across unequal runs: the exact same log gives Agent-Volatile **+27.5 pp on `pass@3`** while Agent-Reliable crushes **`pass^3` by +43 to +52 pp**.
> 2. Turning SWE-bench `error_ids` / timeouts into `0`s: EvalSkill keeps them `ungraded` and computes exact completion bounds.

**Tweet 4 (Zero-data budget planner + install CTA)**
> Bonus: before spending money on a pilot eval, run:
> `evalskill plan budget-only --design nested --target-tasks 100 --target-depth 5 --budget 60 --setup 0 --unit 1`
> It tells you immediately when a breadth-first allocation dominates *every* variance decomposition—so you can skip the pilot.
>
> Try it in 10 seconds:
> `npx skills add ToadPresident/EvalSkill --skill benchmark-doctor`
> or `uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo`
>
> Repo (MIT): https://github.com/ToadPresident/EvalSkill

---

## 2. Hacker News / Reddit (`r/MachineLearning`, `r/LocalLLaMA`)

**Title:** `Show HN: EvalSkill – Deterministic diagnostics & coding-agent skills to catch LLM benchmark illusions`

**Body:**
> Hi all—after repeatedly seeing LLM evaluation leaderboards flip due to subtle logging/scoring artifacts rather than real model changes, I refactored **EvalSkill (v6.0, MIT)** into three focused coding-agent skills (`benchmark-doctor`, `eval-budget-planner`, `m2m-validity-audit`) plus a zero-config Python CLI.
>
> What it catches deterministically (no LLM guessing, byte-verified replay):
> 1. **Judge-change illusions:** Separates matching item IDs from matching SHA-256 answer hashes, bounds missing grades, and outputs the exact `follow_up.json` IDs and threshold needed to resolve an uncertain ranking.
> 2. **Unequal repeat counts (`pass@k` vs `pass^k`):** Computes exact without-replacement subset averages (`any`, `all`) and ordered prefixes (`first_all`) at common depths, with paired task-cluster bootstrap intervals.
> 3. **Missing/errored grades turned into zeros:** Directly ingests plain CSV/JSONL, **SWE-bench** evaluation reports (keeping `error_ids` ungraded), **Inspect AI** logs, and **lm-evaluation-harness** samples.
> 4. **Wasted evaluation budgets:** Runs a zero-data cost-dominance check first to tell you when you can skip a pilot altogether, or fits a finite-panel G/D-study with leave-one-out sensitivity and full pilot-cost accounting.
> 5. **Deep benchmark validity audits:** Regularized 1PL/2PL IRT ceiling checks, G-theory judge variance, 8 deterministic trace traps (`T1`–`T8`), and Measurement to Meaning (M2M) reporting.
>
> Try the built-in demo with no setup:
> ```sh
> uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite
> ```
> Or install inside Claude Code / Codex / Cursor / OpenCode:
> ```sh
> npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
> ```
> Repo & 5 runnable examples: https://github.com/ToadPresident/EvalSkill
>
> Feedback welcome—especially on which evaluation log formats you'd like adapters for next!

---

## 3. 中文社区帖（知乎 / V2EX / 小红书 / 微信公众号）

**标题：** 开源了个给 AI 评测“捉虫”的工具和 Agent Skill（EvalSkill v6.0）：一行命令拆穿换 Judge 排名翻转、pass@k 假象与超时算 0 分陷阱

**正文：**
做 LLM / Coding Agent 评测时，经常遇到明明模型没怎么变、榜单排名却突然翻转的情况。仔细一查，很多时候根本不是模型变强了，而是几个极隐蔽的评测陷阱：
1. **换了个 LLM-as-a-Judge 榜单翻盘**：表面上模型 A 从 8.08 掉到 6.89、B 从 6.50 涨到 7.50，但一比对回答的 SHA-256 哈希，其实同答重评的题 A 依然稳赢 +1.43，翻盘完全是因为 2 道题被悄悄重生成了、还有 3 道题超时没评上。
2. **SWE-bench / Agent 日志里把 `error_ids` 或超时直接算成 0 分**：把基础设施波动混成了模型能力差距。
3. **不等次数的重复采样对比**：A 跑 3 遍、B 跑 5 遍，同一份日志看 `pass@3` 是 B 赢 27.5 个百分点，看 `pass^3`（全部通过）反而是 A 赢 43–52 个百分点。
4. **预算有限时瞎做先导实验**：很多零 setup 成本的评测场景下，纯成本约束就能数学证明“尽量多做题、每题跑 1 次”弱支配所有方案，花钱跑 pilot 纯属浪费。

所以我把 **EvalSkill（MIT 协议）** 重构成了一套开箱即用的 **Python CLI + 3 个独立 Coding Agent Skills**（支持 Claude Code / Codex / Cursor / Gemini CLI / OpenCode）：
- `benchmark-doctor`：排查换 judge、版本漂移、步数上限截断、缺失分与 `pass@k`/`pass^k` 对比，直接吃普通 CSV / JSONL / **SWE-bench** / **Inspect AI** / **lm-eval** 日志，生成带精确复查题号清单的 Markdown + HTML 报告；
- `eval-budget-planner`：先零数据检查要不要跑先导实验，再基于有限总体 G/D-study 规划题量与重跑次数；
- `m2m-validity-audit`：面向论文/深度研究者的 M2M 五维度效度审计 + 1PL/2PL IRT 饱和诊断 + G-theory + 8 类 trace 陷阱检查。

30 秒直接体验（无需装 Node）：
```sh
uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite
```
或者直接装进 Claude Code / Codex / Cursor：
```sh
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
```
项目地址（附 5 个一键复现示例）：https://github.com/ToadPresident/EvalSkill

---

## 4. Directory & Awesome-List Submission Checklist

- [ ] **skills.sh**: Run `npx skills add ToadPresident/EvalSkill --skill benchmark-doctor` from a public telemetry-enabled environment (or follow `vercel-labs/skills` indexing docs) so `benchmark-doctor`, `eval-budget-planner`, and `m2m-validity-audit` appear in `skills.sh`.
- [ ] **Awesome Agent Skills / Claude Code Skills lists**: Submit a PR adding `benchmark-doctor` under *Testing / Evaluation / AI Research*.
- [ ] **Awesome LLM Evaluation lists**: Submit `EvalSkill` under *Statistical Diagnostics & Meta-Evaluation*.
- [ ] **PyPI (optional next step)**: Run `uv build && uv publish` so users can install with `pip install evalskill` / `uvx evalskill demo` without the `git+https://...` URL.
