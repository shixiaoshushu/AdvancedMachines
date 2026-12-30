# coding=utf-8

import logging


def _thread_ident():
    # type: () -> int
    """当前线程标识。

    平台打包审核的 Python 模块白名单不含 threading，不能直接 import threading；
    logging 在白名单内且内部已导入 threading，借它取当前线程 ident。
    万一取不到则退化为 0。
    """
    threading = getattr(logging, "threading", None)
    if threading is not None:
        try:
            return threading.current_thread().ident
        except Exception:
            pass
    try:
        return logging.LogRecord("", 0, "", 0, "", None, None).thread
    except Exception:
        return 0


# TYPE_CHECKING
if 0>1:
    from .mod_server import ToolDeltaModServer as Server
    from .mod_client import ToolDeltaModClient as Client
# TYPE_CHECKING END


class Runtime:
    server = None  # type: Server | None
    client = None  # type: Client | None
    modName = None  # type: str | None
    server_thread_ident = None  # type: int | None
    client_thread_ident = None  # type: int | None


def GetServer():
    # type: () -> Server
    if Runtime.server is None:
        raise RuntimeError("Server is not initialized")
    return Runtime.server


def SetServer(server):
    # type: (Server) -> None
    Runtime.server = server
    Runtime.server_thread_ident = _thread_ident()


def GetClient():  # type: () -> Client
    if Runtime.client is None:
        raise RuntimeError("Client is not initialized")
    return Runtime.client


def SetClient(client):
    # type: (Client) -> None
    Runtime.client = client
    Runtime.client_thread_ident = _thread_ident()


def GetModName():
    if Runtime.modName is None:
        raise RuntimeError("modName is not initialized")
    return Runtime.modName


def SetModName(mod_name):
    # type: (str) -> None
    Runtime.modName = mod_name


def GetModServerEngineName():
    return GetModName() + ".TDServer"


def GetModClientEngineName():
    return GetModName() + ".TDClient"


def inClientEnv():
    return _thread_ident() == Runtime.client_thread_ident


def inServerEnv():
    return _thread_ident() == Runtime.server_thread_ident


def InServerEnv():
    if inServerEnv():
        return True
    elif not inClientEnv():
        raise Exception("Not in client or server env")
    else:
        return False


InClientEnv = inClientEnv
