# coding=utf-8
"""绑定方法引用。

平台打包审核的 Python 模块白名单不含 weakref，这里不再用 weakref.ref，
改为在闭包里持有实例的强引用。本兼容层目前未被调用，语义变化仅体现在
"实例永不自动失效"；若后续要恢复弱引用语义，需要在调用方显式解绑。
"""


def _is_py3():
    try:
        range(0)
        return True
    except NameError:
        return False


if _is_py3():
    _bound_attr = "__self__"
else:
    _bound_attr = "im_self"


def ref_method(method):
    meth_name = method.__name__
    orig_instance = getattr(method, _bound_attr, None)
    if orig_instance is None:
        raise ValueError("method is not bound to an instance")

    def caller():
        return getattr(orig_instance, meth_name)

    return caller


__all__ = ["ref_method"]
