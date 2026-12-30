# coding=utf-8
from .define import HyperLink, Image, ItemRender, NewLine, Option, Style, Text


def parse_to_group(text):
    # type: (str) -> list[tuple[bool, str]]
    cached_param = ""
    groups = []  # type: list[tuple[bool, str]]
    ignore_flag = False
    text = text.replace("\n\n", "\n \n")
    for char in text:
        if ignore_flag:
            cached_param += char
            ignore_flag = False
        elif char == "\\":
            ignore_flag = True
            continue
        elif char == "\n":
            groups.append((False, cached_param))
            cached_param = ""
            groups.append((True, "br"))
            continue
        elif char == "<":
            groups.append((False, cached_param))
            cached_param = ""
        elif char == ">":
            groups.append((True, cached_param))
            cached_param = ""
        else:
            cached_param += char
    if cached_param.strip():
        groups.append((False, cached_param))
    return groups


def parse_tags(
    groups,  # type: list[tuple[bool, str]]
):
    res = []  # type: list[Option | NewLine | Text | Image | ItemRender | HyperLink | Style]
    for group in groups:
        is_tag, content = group
        if not is_tag:
            res.append(Text(content))
            continue
        tag_name, params = parse_tag(content)
        if tag_name == Text.name:
            # scale = params.get("scale")
            # if scale is not None:
            #     scale = float(scale)
            color = params.get("color")
            if color is not None:
                res.append(Style(color=color))
            res.append(Text(params["t"]))
            if color is not None:
                res.append(Style(color="R"))
        elif tag_name == Option.name:
            res.append(Option(params))
        elif tag_name == Style.name:
            scale = params.get("scale")
            if scale is not None:
                scale = float(scale)
            res.append(Style(params.get("color"), scale))
            continue
        elif tag_name == NewLine.name:
            res.append(NewLine())
        elif tag_name == Image.name:
            size_x = params.get("size_x")
            size_y = params.get("size_y")
            rgb = params.get("rgba")
            alpha = params.get("alpha")
            if size_x is not None:
                size_x = float(size_x)
            if size_y is not None:
                size_y = float(size_y)
            if rgb is not None:
                if rgb.startswith("#"):
                    rgb = rgb[1:]
                rgb = int(rgb, base=16)
            if alpha is not None:
                alpha = float(alpha)
            res.append(Image(params["path"], size_x, size_y, rgb, alpha))
        elif tag_name == ItemRender.name:
            scale = params.get("scale")
            if scale is not None:
                scale = float(scale)
            res.append(ItemRender(params["id"], int(params.get("aux", "0")), scale))
        elif tag_name == HyperLink.name:
            res.append(HyperLink(params["text"], params["id"]))
        else:
            print("[ERROR] Unknown tag: " + tag_name)
    return res


def _parse_params(param_str):
    # type: (str) -> dict[str, str]
    """解析 key=value 参数串（平台白名单不含 re，这里手写扫描）。

    支持 key="带 空格"、key='带 空格'、key=裸值；与原先正则行为一致，
    不匹配的片段跳过。
    """
    params = {}  # type: dict[str, str]
    i = 0
    n = len(param_str)

    def is_word(ch):
        return ch.isalnum() or ch == "_"

    while i < n:
        if not is_word(param_str[i]):
            i += 1
            continue
        start = i
        while i < n and is_word(param_str[i]):
            i += 1
        key = param_str[start:i]
        while i < n and param_str[i].isspace():
            i += 1
        if i >= n or param_str[i] != "=":
            continue
        i += 1
        while i < n and param_str[i].isspace():
            i += 1
        if i < n and param_str[i] in ('"', "'"):
            quote = param_str[i]
            end = param_str.find(quote, i + 1)
            if end != -1:
                params[key] = param_str[i + 1 : end]
                i = end + 1
                continue
        # 没写引号（或引号没闭合）：按 \S+ 读，必须至少有一个字符
        vstart = i
        while i < n and not param_str[i].isspace():
            i += 1
        if i > vstart:
            params[key] = param_str[vstart:i]
    return params


def parse_tag(tag_str):
    # type: (str) -> tuple[str, dict[str, str]]
    parts = tag_str.split(None, 1)
    tag_name = parts[0]
    if len(parts) < 2:
        return tag_name, {}
    return tag_name, _parse_params(parts[1])
