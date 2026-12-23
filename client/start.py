"""启动入口。出错时弹窗显示原因，否则 pythonw 会一声不响地退出。"""
import ctypes
import traceback

try:
    import main

    main.run()
except Exception:
    ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), "中日聊天室启动失败", 0x10)
