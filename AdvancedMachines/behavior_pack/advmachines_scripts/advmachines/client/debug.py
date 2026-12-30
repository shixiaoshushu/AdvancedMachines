# coding=utf-8
"""客户端调试模块：接住服务端的 PingS2C 并打日志。"""
from advmachines_scripts.advmachines.common.events import PingS2C
from advmachines_scripts.advmachines.common.log import log_info


@PingS2C.Listen()
def on_ping(event):
    log_info("S2C ping received: %s", event.payload)
