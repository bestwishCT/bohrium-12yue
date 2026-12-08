# lines.json 输入格式与生成方式

坐标系：页面左上角为原点，y 向下增大；单位与提取工具一致（通常为 pt 或 px），同一文档内必须统一。

```json
{
  "case_id": "来自 /input/case.json",
  "source_file": "实际 PDF 文件名",
  "extractor": "实际使用的工具名与版本",
  "degraded": false,
  "pages": [
    {"page": 1, "width": 612.0, "height": 792.0,
     "lines": [
       {"text": "一行原文，逐字保留，不做拼接或改写",
        "x0": 72.0, "y0": 96.0, "x1": 300.0, "y1": 108.0}
     ]}
  ]
}
```

## 生成步骤（运行时）

1. 读取 `/input/task.md`、`/input/case.json` 与 `environment/resources.yaml`，确认 `pdf-text-tool` 的实际安装路径、参数与输出格式（以 resources.yaml 声明为准，不要凭记忆假设命令行）。
2. 用该工具对真实 PDF 逐页提取**带边界框的行级文本**，转换为上述格式写入 `/app/work/lines.json`。行文本必须逐字来自工具输出；不得手工补写、翻译或"修复"原文。
3. 工具无法给出边界框时：设 `degraded: true`，按工具输出的自然顺序手工组织 `blocks.json`（`bbox` 置 null，`page` 仍须真实），并在结果中声明"无坐标、顺序未机器验证"。此时 `order` 子命令会拒绝运行，最终交付只能是 `partial`。
4. 无文字层（扫描件）：先用 `pdf-render-tool` 渲染页面图像，再用 `ocr-tool` 识别；OCR 输出同样要带行框。OCR 失败或置信度过低的区域写入 `structure.unreadable`，不得猜测补齐。
5. 加密/损坏 PDF：记录真实错误信息，状态 `failed` 或 `partial`，不伪造内容。

## 校验规则（order 子命令强制）

- 页码为正整数且不重复；宽高为正数。
- 每行 bbox 数值合法、非退化、不越出页面（容差 0.5）。
- 行文本非空。任何一项不满足即拒绝，先修输入而不是绕过。
