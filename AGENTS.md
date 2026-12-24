# AGENTS.md

## 项目概述

`writing-notes`（GitHub：`LoveDaisy/writing-notes`）是 Wonderloom 网站的共享内容仓库，用于存放零散单篇文章与小型系列的正文、最终定稿配图及文章专属的画图/验算脚本。

本仓位于 `~/Codes/Writing-Lab/writing-notes/`，通过软链 `Projects/writing-notes` 接入主 Obsidian vault。写作规范与仓库分工以 `~/Virtual-Jiajie/Jiajie-Knowledge/WRITING-WORKFLOW.md` 为准。

## 目录规范

```text
.
├── README.md                  # 总索引（零散单篇 + 小系列）
├── AGENTS.md
├── .gitattributes             # 栅格图片走 Git LFS（SVG 保持纯文本）
├── articles/
│   └── <routeId>/             # 一文一目录，目录名固定为 Wonderloom 路由 ID
│       ├── <中文标题>.md       # 正文不用 index.md/draft.md，避免 Obsidian 重名歧义
│       ├── img/               # 仅存放正文引用的最终配图
│       └── code/              # 可选：仅存放为本文画图/验算的小脚本
└── series/
    └── <seriesId>/            # 2–3 篇小系列；成长为大系列后可整目录拆出独立仓
        └── NN-<slug>/
            ├── <中文标题>.md
            ├── img/
            └── code/          # 可选
```

## 正文与 Frontmatter 约定

- 每篇正式正文必须带 YAML frontmatter：
  - `type: directors-cut`
  - `status: outline | draft | published`（仅 `published` 会被 Wonderloom 同步上线）
  - `routeId`: 稳定站内路由 ID（如 `camera-colour`、`color-space-basics`）
  - `seriesId`、`chapter`: 仅小系列成员填写；零散单篇不写
  - `summary`: 站内摘要与页头简介
  - `firstPublished`: 历史旧文保留原发年月（`YYYY-MM`）；本站首发新作不写
  - `revised`: 本站修订日期（`YYYY-MM-DD`）
  - `url`: 历史旧文保留原首发 URL；新作不写
- 正文第一行 H1（`# 标题`）作为文章标题。
- 正文配图使用标准 Markdown 相对路径图片语法（如 `![替代文字](img/foo.png)`），确保 Obsidian、GitHub 与 Wonderloom 均原生可读。带出处/许可或详细说明的图注紧接在图片下一行（同一段落，无空行）以斜体书写：`*图注正文，含 [出处](https://...) 链接。*`。
- 第三方图片须随图保留完整署名与许可说明，不得裁掉科学图坐标轴/图例，不得把内部审计水印烤进成图。
- 不提交未授权第三方图片、原始大数据集、草稿临时产物或 `scratchpad/`。
- 重命名/移动已入 Obsidian 索引的 `.md` 文件请优先走 Obsidian CLI（详见 `obsidian-route` skill）。
