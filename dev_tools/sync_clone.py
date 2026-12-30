# coding=utf-8
"""把 AdvancedMachines 同步到 AdvancedMachines-Clone。

克隆版用于多平台发布：除了两个 manifest.json 里的 4 个 UUID，其他文件
必须与源逐字节一致。同步时保留克隆版已有的 UUID，不会被源 UUID 覆盖。

用法：
    python dev_tools/sync_clone.py           # 执行同步（首次会自动创建克隆）
    python dev_tools/sync_clone.py --check   # 只检查，不改动任何文件

注意：必须从主开发目录运行；在克隆版里运行会被拒绝。
"""
import io
import os
import re
import shutil
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新）
if not os.path.isfile(os.path.join(SOURCE, "behavior_pack", "manifest.json")):
    _alt = os.path.join(SOURCE, "AdvancedMachines")
    if os.path.isfile(os.path.join(_alt, "behavior_pack", "manifest.json")):
        SOURCE = _alt
CLONE = os.path.join(os.path.dirname(SOURCE), "AdvancedMachines-Clone")

MANIFESTS = (
    "behavior_pack/manifest.json",
    "resource_pack/manifest.json",
)
SKIP_DIRS = {".git", "__pycache__"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
UUID_RE = re.compile(r'("uuid"\s*:\s*")([0-9a-fA-F-]{36})(")')


def _iter_files(root):
    """产出 root 下所有需要同步的相对路径（用 / 分隔）。"""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name in SKIP_FILES or name.endswith(".pyc"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), root)
            found.append(rel.replace("\\", "/"))
    return sorted(found)


def _path(root, rel):
    return os.path.join(root, rel.replace("/", os.sep))


def _read_uuids(root):
    """按 manifest 顺序读出克隆版现有的 4 个 UUID。"""
    result = {}
    for rel in MANIFESTS:
        path = _path(root, rel)
        if not os.path.isfile(path):
            continue
        with io.open(path, encoding="utf-8") as fh:
            found = UUID_RE.findall(fh.read())
        result[rel] = [m[1] for m in found]
    return result


def _new_uuid():
    return str(uuid.uuid4())


def _clone_uuids_for(source_rel, existing):
    """取出这份 manifest 要用的 UUID；不足或重复时重新生成。"""
    with io.open(_path(SOURCE, source_rel), encoding="utf-8") as fh:
        count = len(UUID_RE.findall(fh.read()))
    got = list(existing.get(source_rel, []))
    got = [x for x in got if re.fullmatch(r"[0-9a-fA-F-]{36}", str(x))]
    while len(got) < count:
        got.append(_new_uuid())
    got = got[:count]
    if len(set(got)) != len(got):
        got = [_new_uuid() for _ in range(count)]
    return got


def _expect_bytes(rel, source_uuids):
    """目标文件应有的字节内容。"""
    with open(_path(SOURCE, rel), "rb") as fh:
        raw = fh.read()
    if rel not in MANIFESTS:
        return raw
    text = raw.decode("utf-8")
    ids = iter(source_uuids[rel])

    def replace(match):
        return match.group(1) + next(ids, match.group(2)) + match.group(3)

    return UUID_RE.sub(replace, text).encode("utf-8")


def check():
    """返回 (差异数量, 说明列表)。不改动文件。"""
    problems = []
    source_files = _iter_files(SOURCE)
    clone_files = _iter_files(CLONE) if os.path.isdir(CLONE) else []

    for rel in sorted(set(clone_files) - set(source_files)):
        problems.append("克隆版多出文件: %s" % rel)

    source_uuids = {}
    for rel in MANIFESTS:
        source_uuids[rel] = _clone_uuids_for(rel, _read_uuids(CLONE))

    for rel in source_files:
        dst = _path(CLONE, rel)
        if not os.path.isfile(dst):
            problems.append("克隆版缺少文件: %s" % rel)
            continue
        expected = _expect_bytes(rel, source_uuids)
        with open(dst, "rb") as fh:
            actual = fh.read()
        if actual != expected:
            problems.append("内容不一致: %s" % rel)

    all_ids = [x for group in source_uuids.values() for x in group]
    if len(set(all_ids)) != len(all_ids):
        problems.append("克隆版 UUID 有重复")

    with io.open(_path(SOURCE, "behavior_pack/manifest.json"), encoding="utf-8") as fh:
        original = [m[1] for m in UUID_RE.findall(fh.read())]
    if set(all_ids) & set(original):
        problems.append("克隆版 UUID 与源版本相同")
    return len(problems), problems


def sync():
    os.makedirs(CLONE, exist_ok=True)
    source_files = _iter_files(SOURCE)
    source_uuids = {}
    for rel in MANIFESTS:
        source_uuids[rel] = _clone_uuids_for(rel, _read_uuids(CLONE))

    for rel in source_files:
        dst = _path(CLONE, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as fh:
            fh.write(_expect_bytes(rel, source_uuids))

    for rel in _iter_files(CLONE):
        if rel not in source_files:
            os.remove(_path(CLONE, rel))

    return check()


def main():
    if os.path.basename(SOURCE) != "AdvancedMachines":
        print("必须在主开发目录 AdvancedMachines 下运行本脚本")
        return 2
    if "--check" in sys.argv:
        count, problems = check()
    else:
        count, problems = sync()
    for line in problems[:40]:
        print(line)
    if count > 40:
        print("...还有 %d 处差异" % (count - 40))
    if count == 0:
        print("OK: 克隆版与源一致（仅 UUID 不同）")
        print("   克隆目录: %s" % CLONE)
        return 0
    print("发现 %d 处差异" % count)
    return 1


if __name__ == "__main__":
    sys.exit(main())
