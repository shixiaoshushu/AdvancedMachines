# coding=utf-8
from ..cli import CF, LEVEL_ID


def RegisterSetting(namespace, name):
    """在 UiInitFinished 后注册模组通用设置。"""
    return CF.CreateNeteaseWindow(LEVEL_ID).RegisterSettingInst(namespace, name)
