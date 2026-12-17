# 招募测试者

[English](testers.md) · [日本語](testers.ja.md) · **中文**\
本页是[英文页面](testers.md)截至 2026 年 12 月 16 日的译文。两者不一致时，以英文页面为准。

manuscript-guard 读取一份科学稿件，并指出其中哪些数字、用词和参考文献相互不一致。它目前是 alpha 版。它的警告已在一组真实论文上接受评判（[警告出错的频率](false-alarms.md)），而这组论文不含结果文件，因此对于论文数字与其结果之间的比对，它无法说明任何情况。这一部分接触过的真实论文还很少。

如果您有自己的论文，在上面运行一次会很有帮助。

## 怎么做

大约需要十五分钟。

1. **审核您的论文。** 在浏览器中，无需安装任何软件：[审核页面](https://basilechretien.github.io/manuscript-guard/audit/)。论文在页面中读取，不会上传。把结果文件放在“More options”下：JSON、CSV、TSV、YAML 或文本。论文可以是 Word、PDF、Markdown，或打包为 .zip 的 LaTeX 项目。在装有 [uv](https://docs.astral.sh/uv/) 的终端中（LaTeX 论文用其 .tex 文件）：

   ```bash
   uvx manuscript-guard audit paper.docx --against results/
   ```

   在终端中，PDF 需要 `pdftotext`（[安装](install.md)），检查 .docx 中的文字需要 [pandoc](https://pandoc.org/installing.html)。审核页面两者都已具备。
2. **选择一条错误的发现**，或者选择论文中报告未能发现的一个缺陷。未被发现的缺陷更有价值。
3. **[报告它](https://github.com/BasileChretien/manuscript-guard/issues/new?template=gate-got-it-wrong.md)**，附上能说明问题的最短文本和您运行的版本。如果这是您所在领域的惯例，请说明是哪个领域。不需要提供补丁。

## 您的论文仍归您所有

Issue 是公开的。不要发布任何稿件、任何参与者的数据，也不要发布您需要保密的论文中的任何内容，例如您正在审稿的论文。如果取材于您自己的论文，请改动句子中的用词和数字，再确认该缺陷依然存在：这样的报告同样有用。`uvx manuscript-guard report-issue --about audit --flagged --snippet "…"` 会单独运行一段摘录，并说明它给出的结果（[工具出错时](failures.md)）。

## 谁最能帮上忙

- 手头有一篇即将投稿的论文、并且其结果保存在文件中的人。
- 所在领域在[用于调整规则的那组论文](false-alarms.md#the-papers)中论文很少的人，例如化学、计算机科学、护理学或农学。
- 在使用 `import` 的项目中用 Word 编辑的合著者。目前测试过的编辑都是由脚本完成的。
- 从未用过它、并能说明自己在哪一步停下来的人。

## 预期情况

它每周都在变化，某条发现可能在下一个版本中就消失了，所以请说明您运行的版本。它由一人维护，回答或修复都不承诺日期。
