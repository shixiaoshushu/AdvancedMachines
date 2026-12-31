

class FakeGenericMeta(type):
    def __getitem__(cls, *args):
        return cls


class FakeGeneric(object):
    __metaclass__ = FakeGenericMeta


class FakeTypeVar(object):
    def __init__(self, *args, **kwargs):
        pass


# 打包审核的静态检查（pylint E0611）需要在这两个模块上直接看到 Generic / TypeVar：
# 上游是在 `if 0>1: import typing` 的死代码里赋值的，但 import 白名单禁止 import typing，
# 这里改为直接绑到假实现上；运行时行为与上游 `setattr(_void/_fake, ...)` 完全一致。
Generic = FakeGeneric
TypeVar = FakeTypeVar
