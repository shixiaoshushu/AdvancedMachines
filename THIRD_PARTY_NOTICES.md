# 第三方代码声明

## ToolDelta（`behavior_pack/advmachines_scripts/tooldelta/`）

本工程为了做《蔚蓝科技》附属，把前置工程里的 ToolDelta 库**复制**了一份作为本地依赖。
原工程中该目录是 git submodule：

```
[submodule "behavior_pack/skybluetech_scripts/tooldelta"]
	path = behavior_pack/skybluetech_scripts/tooldelta
	url  = https://github.com/SuperScript-PRC/ToolDeltaMod
	branch = skybluetech
```

- 作者：SuperScript（Doyen-Studio），版权声明见 `tooldelta/__init__.py` 文件头
- 许可：MIT（随 `内容参考/SkyblueTech-Mod-dev/LICENSE`，Copyright (C) 2025 SuperScript@Doyen-Studio）
- 本地改动（仅移除包名硬编码，便于换脚本包名）：
  - `tooldelta/extensions/dropdown.py`：`skybluetech_scripts.tooldelta.*` → 相对导入
  - `tooldelta/extensions/mod_settings.py`：同上
  - 其余文件与上游一致

MIT 许可要求保留版权与许可声明；本文件与 `tooldelta/__init__.py` 的文件头即为该声明。
如需同步上游更新，请整体替换 `tooldelta/` 目录后重做上述两处改动。

## 参考工程

`内容参考/SkyblueTech-Mod-dev` 仅作为**只读参考**，不属于本工程产物，也未复制其代码或美术资源进本工程（除上述 TD 库）。
其 README 明确：未经仓库主允许不得用于商业用途、二改发布与搬运。若要从参考工程拷贝任何业务代码，需先确认授权。
