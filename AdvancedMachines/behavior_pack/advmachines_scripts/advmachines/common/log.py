# coding=utf-8
"""统一日志出口。

用法：
    from advmachines_scripts.advmachines.common.log import log_info, log_debug, log_error

日志会带上 LOG_PREFIX，在“脚本测试日志”窗口按前缀过滤即可。
Python 2 语法，logger 的格式化参数走 % 占位，不要用 f-string。
"""
from mod_log import logger

from advmachines_scripts.advmachines.common.const import LOG_PREFIX, DEBUG


def log_info(fmt, *args):
    logger.info(LOG_PREFIX + " " + fmt, *args)


def log_warn(fmt, *args):
    logger.warning(LOG_PREFIX + " " + fmt, *args)


def log_error(fmt, *args):
    logger.error(LOG_PREFIX + " " + fmt, *args)


def log_debug(fmt, *args):
    if DEBUG:
        logger.info(LOG_PREFIX + "[debug] " + fmt, *args)
